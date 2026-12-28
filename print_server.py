#!/usr/bin/env python3
"""Labelwerk-Druckhelfer.

Stellt Labelwerk unter http://localhost:8765 bereit und schickt Labels als
TSPL über eine CUPS-Warteschlange an einen Etikettendrucker (getestet mit dem
Phomemo PM-241-BT über USB). Zusätzlich druckt er auf einen gekoppelten
Fichero D11s (AiYin D11s) über klassisches Bluetooth. Nur Python-Standardbibliothek.

Einmalig eine Raw-Warteschlange anlegen (Geräte-URI mit `lpinfo -v` finden):

    lpadmin -p PM241_raw -E -v 'usb:///PM-241-BT?serial=...' -m raw

Starten:

    python3 print_server.py            # Standard: Warteschlange PM241_raw
    python3 print_server.py --printer ANDERE_QUEUE --port 8765

Fichero: einmal mit `bluetoothctl` koppeln (`pair` und `trust`), dann wird er
automatisch gefunden (Name FICHERO_… oder D11s_…), sonst `--fichero MAC`.
Per USB: Raw-Warteschlange anlegen, sie wird unter dem Namen D11s_raw erkannt
(`--fichero-queue`):

    lpadmin -p D11s_raw -E -v 'usb:///D11s?serial=...' -m raw
"""
import argparse
import base64
import json
import re
import os
import ssl
import socket
import subprocess
import threading
import time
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


# ---------- Fichero D11s (AiYin D11s, LuckPrinter-SDK) über klassisches Bluetooth ----------
# Protokoll: github.com/0xMH/fichero-printer, docs/PROTOCOL.md (geprüft mit Firmware 2.4.6).
FICHERO_PREFIX = "bt:"
FICHERO_HEAD = 96          # Punkte quer (12 mm), 12 Bytes pro Zeile
FICHERO_MAX_ACROSS = 128   # breitere Labels als 16 mm passen nicht in den Drucker
FICHERO_LOCK = threading.Lock()
FICHERO_STATUS = {0x02: "Deckel offen", 0x04: "kein Papier", 0x08: "Akku schwach", 0x10: "überhitzt", 0x40: "überhitzt"}


def find_fichero():
    """Erster gekoppelter Fichero/D11s laut bluetoothctl, als (MAC, Name)."""
    try:
        out = subprocess.run(["bluetoothctl", "devices", "Paired"], capture_output=True, text=True, timeout=5).stdout
    except Exception:
        return None
    for line in out.splitlines():
        m = re.match(r"^Device ([0-9A-F:]{17}) (.+)$", line.strip(), re.I)
        if m and re.match(r"^(FICHERO|D11)", m.group(2), re.I) and not m.group(2).upper().endswith("_BLE"):
            return m.group(1).upper(), m.group(2)
    return None


def fichero_queues(printers=None):
    """CUPS-Warteschlangen, die das Fichero-Protokoll bekommen (USB)."""
    printers = list_printers() if printers is None else printers
    wanted = {q.strip() for q in ARGS.fichero_queue.split(",") if q.strip()}
    return {q: f"Fichero (USB, {q})" for q in printers if q in wanted}


def fichero_printers():
    if ARGS.fichero == "off":
        return {}
    if ARGS.fichero:
        mac, name = ARGS.fichero.upper(), "Fichero"
    else:
        found = find_fichero()
        if not found:
            return {}
        mac, name = found
    return {FICHERO_PREFIX + mac: f"{name} (Bluetooth)"}


def _bits(data, wb, w, h):
    return [[(data[y * wb + (x >> 3)] >> (7 - (x & 7))) & 1 for x in range(w)] for y in range(h)]


def fichero_raster(lab):
    """Label (1 = Schwarz, MSB links) in 96 Punkte breite Druckzeilen umsetzen.

    Querformat-Labels (breiter als der Druckkopf) werden um 90° gegen den Uhrzeigersinn
    gedreht, damit der Text längs des Etiketts läuft. Quer wird mittig auf 96 Punkte
    beschnitten bzw. aufgefüllt (14 mm Etikett, 12 mm Druckkopf)."""
    w, h, wb = int(lab["width"]), int(lab["height"]), int(lab["bytesPerRow"])
    if not (8 <= w <= MAX_DOTS_W and 8 <= h <= MAX_DOTS_H) or wb != (w + 7) // 8:
        raise ValueError("Ungültige Labelgröße")
    data = base64.b64decode(lab["bitmap"], validate=True)
    if len(data) != wb * h:
        raise ValueError("Bitmap passt nicht zur Labelgröße")
    px = _bits(data, wb, w, h)
    if w > FICHERO_MAX_ACROSS:
        if h > FICHERO_MAX_ACROSS:
            raise ValueError(f"Label {w / 8:g} × {h / 8:g} mm ist zu groß für den Fichero (höchstens 16 mm breit)")
        px = [[px[x][w - 1 - y] for x in range(h)] for y in range(w)]
        w, h = h, w
    off = (w - FICHERO_HEAD) // 2
    out = bytearray()
    for row in px:
        line = [row[x + off] if 0 <= x + off < w else 0 for x in range(FICHERO_HEAD)]
        for i in range(0, FICHERO_HEAD, 8):
            b = 0
            for j in range(8):
                b = (b << 1) | line[i + j]
            out.append(b)
    return out, h


def build_fichero(labels, copies, density):
    """Liste von (Name, Bytes, Antwort erwartet) für den ganzen Auftrag."""
    level = 0 if density <= 5 else (1 if density <= 10 else 2)
    steps = [("Dichte", bytes([0x10, 0xFF, 0x10, 0x00, level]), True)]
    for lab in labels:
        raster, rows = fichero_raster(lab)
        for _ in range(copies):
            steps += [
                ("Papier", bytes.fromhex("10FF8400"), True),       # Etiketten mit Lücke
                ("Wecken", bytes(12), False),
                ("Start", bytes.fromhex("10FFFE01"), False),
                ("Bild", bytes.fromhex("1D7630000C00") + rows.to_bytes(2, "little") + raster, False),
                ("Vorschub", bytes.fromhex("1D0C"), False),
                ("Ende", bytes.fromhex("10FFFE45"), "done"),
            ]
    return steps


def _recv(sock, wait):
    sock.settimeout(wait)
    out = b""
    try:
        while True:
            chunk = sock.recv(256)
            if not chunk:
                break
            out += chunk
            sock.settimeout(0.3)
    except socket.timeout:
        pass
    return out


def fichero_status_text(code):
    return ", ".join(t for bit, t in FICHERO_STATUS.items() if code & bit) or f"Status {code:#04x}"


def send_fichero(mac, steps):
    if not hasattr(socket, "AF_BLUETOOTH"):
        raise RuntimeError("Dieses Python kann kein Bluetooth (AF_BLUETOOTH fehlt)")
    with FICHERO_LOCK:
        sock = socket.socket(socket.AF_BLUETOOTH, socket.SOCK_STREAM, socket.BTPROTO_RFCOMM)
        try:
            sock.settimeout(15)
            try:
                sock.connect((mac, 1))
            except OSError as e:
                raise RuntimeError(f"Fichero nicht erreichbar ({e.strerror or e}). Eingeschaltet, gekoppelt, "
                                   "und nicht gerade mit der Handy-App verbunden?")
            sock.sendall(bytes.fromhex("10FF40"))
            st = _recv(sock, 2)
            if st and st[0] & 0x5E:
                raise RuntimeError("Fichero meldet: " + fichero_status_text(st[0]))
            for name, data, ack in steps:
                for i in range(0, len(data), 256):
                    sock.sendall(data[i:i + 256])
                    time.sleep(0.02)
                if ack == "done":
                    reply, deadline = b"", time.time() + 60
                    while time.time() < deadline and b"\xaa" not in reply and b"OK" not in reply:
                        reply += _recv(sock, 2)
                    if b"\xaa" not in reply and b"OK" not in reply:
                        raise RuntimeError("Fichero hat den Druck nicht bestätigt")
                elif ack:
                    reply = _recv(sock, 1.5)
                    if reply.startswith(b"ER") and name != "Dichte":
                        raise RuntimeError(f"Fichero lehnt „{name}“ ab")
        finally:
            sock.close()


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
            bt = fichero_printers()
            names = {p: p for p in printers}
            names.update(fichero_queues(printers))
            names.update(bt)
            printers += list(bt)
            fi = list(bt) + list(fichero_queues(printers))
            default = ARGS.printer if ARGS.printer in printers else (printers[0] if printers else "")
            return self._json(200, {"ok": True, "printers": printers, "names": names,
                                    "fichero": {p: {"headMM": FICHERO_HEAD / 8, "maxMM": FICHERO_MAX_ACROSS / 8} for p in fi},
                                    "default": default,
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
        ctx = ssl.create_default_context(cafile=ARGS.ca or None)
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
                                             "Starte mit --ca ca.crt (CA-Zertifikat des Servers)."})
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
            printer = req.get("printer") or ARGS.printer
            is_bt = printer.startswith(FICHERO_PREFIX)
            if is_bt:
                if printer not in fichero_printers():
                    raise ValueError("Der Fichero ist nicht gekoppelt (bluetoothctl pair/trust)")
            elif printer not in list_printers():
                raise ValueError(f"Drucker „{printer}“ ist in CUPS nicht vorhanden")
            is_fichero_usb = not is_bt and printer in fichero_queues()
            labels = req.get("labels") or []
            if not (1 <= len(labels) <= MAX_LABELS):
                raise ValueError("Keine oder zu viele Labels")
            copies = max(1, min(100, int(req.get("copies", 1))))
            density = max(1, min(15, int(req.get("density", 8))))
            gap = max(0.0, min(10.0, float(req.get("gapMM", 2))))
            if is_bt:
                steps = build_fichero(labels, copies, density)
            elif is_fichero_usb:
                # über CUPS nur in eine Richtung: keine Status- oder OK-Antworten
                job = b"".join(d for _, d, _ in build_fichero(labels, copies, density))
            else:
                job = build_tspl(labels, copies, density, gap, not ARGS.no_invert)
        except (ValueError, KeyError, TypeError, json.JSONDecodeError) as e:
            return self._json(400, {"error": str(e) or "Ungültige Anfrage"})
        if is_bt:
            if ARGS.dry_run:
                out = ROOT / "last_job.fichero"
                out.write_bytes(b"".join(d for _, d, _ in steps))
                return self._json(200, {"ok": True, "job": f"Testlauf: {out.name}", "labels": len(labels), "copies": copies})
            try:
                send_fichero(printer[len(FICHERO_PREFIX):], steps)
            except RuntimeError as e:
                return self._json(500, {"error": str(e)})
            return self._json(200, {"ok": True, "job": "", "labels": len(labels), "copies": copies})
        if ARGS.dry_run:
            out = ROOT / ("last_job.fichero" if is_fichero_usb else "last_job.tspl")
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
                   help="Adresse der Lagerverwaltung, z. B. https://mein-server.local:15000 (oder LABELWERK_INVENTORY)")
    p.add_argument("--ca", default=os.getenv("LABELWERK_CA", ""),
                   help="CA-Zertifikat für Lagerverwaltung und Logger, z. B. ca.crt vom Server (oder LABELWERK_CA)")
    p.add_argument("--inventory-cert", default=os.getenv("LABELWERK_INVENTORY_CERT", ""),
                   help="Zertifikat (cert.pem) der Lagerverwaltung, dem vertraut werden soll")
    p.add_argument("--inventory-insecure", action="store_true",
                   help="Zertifikat der Lagerverwaltung nicht prüfen (nur im eigenen Netz)")
    p.add_argument("--logger", default=os.getenv("LABELWERK_LOGGER", ""),
                   help="Adresse des Makerspace-Loggers, z. B. https://mein-server.local:18080 (oder LABELWERK_LOGGER)")
    p.add_argument("--fichero", default=os.getenv("LABELWERK_FICHERO", ""),
                   help="Bluetooth-Adresse (klassisch) des Fichero D11s; leer = gekoppelten suchen, off = aus")
    p.add_argument("--fichero-queue", default=os.getenv("LABELWERK_FICHERO_QUEUE", "D11s_raw"),
                   help="CUPS-Raw-Warteschlange(n) des Fichero per USB, durch Komma getrennt (Standard: D11s_raw)")
    p.add_argument("--dry-run", action="store_true", help="Nicht drucken, TSPL-Auftrag nach last_job.tspl schreiben")
    ARGS = p.parse_args()
    if ARGS.ca and not Path(ARGS.ca).is_file():
        p.error(f"CA-Zertifikat nicht gefunden: {ARGS.ca}")
    srv = ThreadingHTTPServer(("127.0.0.1", ARGS.port), Handler)
    print(f"Labelwerk läuft auf http://localhost:{ARGS.port}  (Drucker: {ARGS.printer}, Strg-C beendet)")
    if ARGS.inventory:
        print(f"Lagerverwaltung: {ARGS.inventory}")
    if ARGS.logger:
        print(f"Makerspace-Logger: {ARGS.logger}")
    for name in list(fichero_printers().values()) + list(fichero_queues().values()):
        print(f"Bluetooth: {name}")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
