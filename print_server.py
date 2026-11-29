#!/usr/bin/env python3
"""Labelwerk-Druckhelfer.

Stellt Labelwerk unter http://localhost:8765 bereit und schickt Labels als
TSPL über eine CUPS-Warteschlange an einen Etikettendrucker (getestet mit dem
Phomemo PM-241-BT über USB). Nur Python-Standardbibliothek.

Einmalig eine Raw-Warteschlange anlegen (Geräte-URI mit `lpinfo -v` finden):

    lpadmin -p PM241_raw -E -v 'usb:///PM-241-BT?serial=...' -m raw

Starten:

    python3 print_server.py            # Standard: Warteschlange PM241_raw
    python3 print_server.py --printer ANDERE_QUEUE --port 8765
"""
import argparse
import base64
import json
import re
import os
import ssl
import subprocess
import urllib.request
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent
LOCAL_HOSTS = {"localhost", "127.0.0.1", "[::1]"}
MAX_DOTS_W = 1000   # ca. 125 mm bei 203 dpi
MAX_DOTS_H = 4000   # ca. 500 mm
MAX_LABELS = 500
INVERT_TABLE = bytes(255 - i for i in range(256))

ARGS = None


def list_printers():
    try:
        out = subprocess.run(["lpstat", "-e"], capture_output=True, text=True, timeout=10).stdout
    except Exception:
        return []
    return [line.strip() for line in out.splitlines() if line.strip()]


def build_tspl(labels, copies, density, gap_mm, invert):
    job = bytearray()
    for lab in labels:
        w, h, wb = int(lab["width"]), int(lab["height"]), int(lab["bytesPerRow"])
        if not (8 <= w <= MAX_DOTS_W and 8 <= h <= MAX_DOTS_H) or wb != (w + 7) // 8:
            raise ValueError("Ungültige Labelgröße")
        data = base64.b64decode(lab["bitmap"], validate=True)
        if len(data) != wb * h:
            raise ValueError("Bitmap passt nicht zur Labelgröße")
        if invert:
            data = data.translate(INVERT_TABLE)
        job += (
            f"SIZE {w / 8:.2f} mm,{h / 8:.2f} mm\r\n"
            f"GAP {gap_mm:.1f} mm,0 mm\r\n"
            f"DENSITY {density}\r\n"
            "REFERENCE 0,0\r\n"
            "CLS\r\n"
            f"BITMAP 0,0,{wb},{h},0,"
        ).encode("ascii")
        job += data
        job += f"\r\nPRINT 1,{copies}\r\n".encode("ascii")
    return bytes(job)


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *a, **kw):
        super().__init__(*a, directory=str(ROOT), **kw)

    def log_message(self, fmt, *args):
        if args and "/api/" in str(args[0]):
            super().log_message(fmt, *args)

    # Schutz: nur lokale Hosts, eigener Header (erzwingt CORS-Preflight, den wir nicht erlauben)
    def _host_ok(self):
        host = self.headers.get("Host") or ""
        name = host.split("]")[0] + "]" if host.startswith("[") else host.split(":")[0]
        return name in LOCAL_HOSTS

    def _api_ok(self):
        if not self._host_ok() or self.headers.get("X-Labelwerk") != "1":
            return False
        origin = self.headers.get("Origin")
        if origin:
            m = re.match(r"^https?://([^/:]+|\[[^\]]+\])(:\d+)?$", origin)
            if not m or m.group(1) not in LOCAL_HOSTS:
                return False
        return True

    def _json(self, code, obj):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if not self._host_ok():
            self.send_error(403)
            return
        if self.path.startswith("/api/status"):
            if not self._api_ok():
                return self._json(403, {"error": "Nicht erlaubt"})
            printers = list_printers()
            default = ARGS.printer if ARGS.printer in printers else (printers[0] if printers else "")
            return self._json(200, {"ok": True, "printers": printers, "default": default,
                                    "inventory": ARGS.inventory or "", "logger": ARGS.logger or ""})
        if self.path.startswith("/api/inventory/locations"):
            if not self._api_ok():
                return self._json(403, {"error": "Nicht erlaubt"})
            return self._inventory_locations()
        if self.path.startswith("/api/logger/filaments"):
            if not self._api_ok():
                return self._json(403, {"error": "Nicht erlaubt"})
            return self._logger_filaments()
        if self.path in ("/", "/index.html") or self.path.startswith("/?"):
            self.path = "/index.html"
            return super().do_GET()
        self.send_error(404)

    def _proxy_list(self, url, label, cert="", insecure=False):
        """Holt eine JSON-Liste von einem anderen Dienst (vermeidet CORS und Zertifikatsfragen im Browser)."""
        ctx = ssl.create_default_context()
        if cert:
            ctx = ssl.create_default_context(cafile=cert)
            ctx.check_hostname = False  # selbst signierte Zertifikate tragen oft nicht den .local-Namen
        elif insecure:
            ctx = ssl._create_unverified_context()
        try:
            with urllib.request.urlopen(url, context=ctx, timeout=10) as r:
                data = json.loads(r.read().decode("utf-8"))
            if not isinstance(data, list):
                raise ValueError("Antwort ist keine Liste")
        except ssl.SSLError as e:
            return self._json(502, {"error": f"Zertifikat von {label} wird nicht akzeptiert ({e.reason}). "
                                             "Starte mit --inventory-cert cert.pem oder --inventory-insecure."})
        except Exception as e:
            return self._json(502, {"error": f"{label} nicht erreichbar: {e}"})
        return self._json(200, data)

    def _inventory_locations(self):
        if not ARGS.inventory:
            return self._json(404, {"error": "Keine Lagerverwaltung eingestellt (--inventory URL)"})
        return self._proxy_list(ARGS.inventory.rstrip("/") + "/api/locations", "Lagerverwaltung",
                                ARGS.inventory_cert, ARGS.inventory_insecure)

    def _logger_filaments(self):
        if not ARGS.logger:
            return self._json(404, {"error": "Kein Makerspace-Logger eingestellt (--logger URL)"})
        return self._proxy_list(ARGS.logger.rstrip("/") + "/api/v1/filaments", "Makerspace-Logger")

    def do_POST(self):
        if self.path != "/api/print":
            return self._json(404, {"error": "Unbekannt"})
        if not self._api_ok():
            return self._json(403, {"error": "Nicht erlaubt"})
        try:
            length = int(self.headers.get("Content-Length") or 0)
            if length <= 0 or length > 80 * 1024 * 1024:
                raise ValueError("Anfrage zu groß oder leer")
            req = json.loads(self.rfile.read(length))
            printers = list_printers()
            printer = req.get("printer") or ARGS.printer
            if printer not in printers:
                raise ValueError(f"Drucker „{printer}“ ist in CUPS nicht vorhanden")
            labels = req.get("labels") or []
            if not (1 <= len(labels) <= MAX_LABELS):
                raise ValueError("Keine oder zu viele Labels")
            copies = max(1, min(100, int(req.get("copies", 1))))
            density = max(1, min(15, int(req.get("density", 8))))
            gap = max(0.0, min(10.0, float(req.get("gapMM", 2))))
            job = build_tspl(labels, copies, density, gap, not ARGS.no_invert)
        except (ValueError, KeyError, TypeError, json.JSONDecodeError) as e:
            return self._json(400, {"error": str(e) or "Ungültige Anfrage"})
        if ARGS.dry_run:
            out = ROOT / "last_job.tspl"
            out.write_bytes(job)
            return self._json(200, {"ok": True, "job": f"Testlauf: {out.name}", "labels": len(labels), "copies": copies})
        try:
            r = subprocess.run(["lp", "-d", printer, "-o", "raw", "-t", "Labelwerk"],
                               input=job, capture_output=True, timeout=30)
        except Exception as e:
            return self._json(500, {"error": f"lp konnte nicht gestartet werden: {e}"})
        if r.returncode != 0:
            return self._json(500, {"error": (r.stderr or r.stdout).decode(errors="replace").strip() or "Druckfehler"})
        m = re.search(r"(\S+-\d+)", r.stdout.decode(errors="replace"))
        return self._json(200, {"ok": True, "job": m.group(1) if m else "", "labels": len(labels), "copies": copies})


def main():
    global ARGS
    p = argparse.ArgumentParser(description="Labelwerk-Druckhelfer (TSPL über CUPS)")
    p.add_argument("--port", type=int, default=8765)
    p.add_argument("--printer", default="PM241_raw", help="CUPS-Warteschlange (Standard: PM241_raw)")
    # Der PM-241-BT erwartet im TSPL-BITMAP 0 = Schwarz, 1 = Weiß. Labelwerk sendet 1 = Schwarz,
    # deshalb wird standardmäßig invertiert.
    p.add_argument("--no-invert", action="store_true", help="Nicht invertieren (für Drucker, bei denen 1 = Schwarz ist)")
    p.add_argument("--inventory", default=os.getenv("LABELWERK_INVENTORY", ""),
                   help="Adresse der Lagerverwaltung, z. B. https://raspi500.local:5000 (oder LABELWERK_INVENTORY)")
    p.add_argument("--inventory-cert", default=os.getenv("LABELWERK_INVENTORY_CERT", ""),
                   help="Zertifikat (cert.pem) der Lagerverwaltung, dem vertraut werden soll")
    p.add_argument("--inventory-insecure", action="store_true",
                   help="Zertifikat der Lagerverwaltung nicht prüfen (nur im eigenen Netz)")
    p.add_argument("--logger", default=os.getenv("LABELWERK_LOGGER", ""),
                   help="Adresse des Makerspace-Loggers, z. B. http://raspi500.local:8080 (oder LABELWERK_LOGGER)")
    p.add_argument("--dry-run", action="store_true", help="Nicht drucken, TSPL-Auftrag nach last_job.tspl schreiben")
    ARGS = p.parse_args()
    srv = ThreadingHTTPServer(("127.0.0.1", ARGS.port), Handler)
    print(f"Labelwerk läuft auf http://localhost:{ARGS.port}  (Drucker: {ARGS.printer}, Strg-C beendet)")
    if ARGS.inventory:
        print(f"Lagerverwaltung: {ARGS.inventory}")
    if ARGS.logger:
        print(f"Makerspace-Logger: {ARGS.logger}")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
