# Labelwerk

Label-Generator für Phomemo-Etikettendrucker. Gehört zur Lagerverwaltung `robotfreak/inventory`
(lokal `~/work/inventory`), siehe Abschnitt Kopplung.

## Aufbau

- `index.html`: die ganze App, eine Datei ohne Build-Schritt. Bibliotheken (qrcode-generator,
  JsBarcode, JSZip) und Schriften kommen von cdnjs bzw. Google Fonts.
  - Vorlagen stehen in `TEMPLATES` (Felder) und `DRAW` (Zeichnen auf Canvas).
  - Gerendert wird mit 8 Punkten/mm (203 dpi), danach harte Schwelle auf reines Schwarzweiß.
  - Zustand liegt in `localStorage` (`labelwerk.v1`). Werden Vorgaben geändert, alte Werte in
    `OLD_DEFAULTS` eintragen, damit unverändert gespeicherte alte Vorgaben umgestellt werden.
- `print_server.py`: lokaler Druckhelfer, nur Python-Standardbibliothek. Liefert `index.html` aus,
  `/api/status`, `/api/print` (TSPL über CUPS oder Fichero über Bluetooth) und `/api/inventory/locations` (Proxy zur
  Lagerverwaltung).
- `test/`: Node-Test für die vCard/CSV-Parser; sie werden direkt aus `index.html` geladen.

Es gibt zusätzlich ein veröffentlichtes Claude-Artifact mit derselben Seite. Es ist eine Kopie
und wird nicht automatisch aktualisiert. Quelle ist `index.html` hier im Repo.

## Drucker

- Phomemo **PM-241-BT** per USB, CUPS-Raw-Warteschlange `PM241_raw`
  (`usb:///PM-241-BT?serial=…`). Die Warteschlange `PM-241-BT` hat einen falschen
  HP-DesignJet-Treiber und ist nicht zu benutzen.
- Der Drucker spricht **TSPL**. Im `BITMAP`-Befehl ist **0 = Schwarz**, deshalb invertiert
  `print_server.py` standardmäßig (`--no-invert` schaltet das ab). Labelwerk selbst packt
  Bits mit 1 = Schwarz.
- **Fichero D11s** (AiYin D11s, LuckPrinter-SDK, Firmware 2.4.6) per klassischem Bluetooth,
  RFCOMM Kanal 1 (Name `FICHERO_…`). Ohne Koppeln verbindet er, antwortet
  aber nicht. BLE (`FICHERO_…_BLE`, eigene Adresse) scheitert unter BlueZ mit „br-connection-not-supported“, daher
  SPP. Im Bild ist **1 = Schwarz** (nicht invertieren), 96 Punkte quer, eine Zeile = 12 Bytes.
  Ablauf und Bytes in `build_fichero()`. Dichte-Befehl ist `10 FF 10 00 nn` (ohne die `00` kommt `ER`).
  Getestet mit 14×30-mm-Etiketten. Per USB (`09c5:0200`, „Memory Corp. Printer“) legt CUPS
  selbst eine Warteschlange `D11s` mit falschem HP-Treiber an; benutzt wird die Raw-Warteschlange
  `D11s_raw`, dieselben Bytes per `lp`, ohne Rückmeldungen. USB-Druck ist geprüft.
- Früher: Phomemo M220 (bis 80 mm breit), gedruckt über die Phomemo-App als PNG.

## Kopplung mit der Lagerverwaltung

- `mein-server.local` steht hier und in der README für den Rechner, auf dem die Dienste laufen
  (aktuelle Installation: `raspi500.local`). Keine echten Hostnamen in Code und README.
- QR-Code für Lagerorte: `inv_loc:{dbid}` (`{dbid}` = `locations.id`). Der Scanner der
  Lagerverwaltung erkennt nur `inv_loc:` und `loc:`, nicht `loc_id:`.
- Bezeichnung (`id`, z. B. `EUR014`, `SAM003`) und Datenbank-ID (`dbid`) sind verschiedene Werte.
  Boxtypen: `SAM` = IKEA Samla, `EUR` = Eurobox.
- Labelwerk übernimmt Felder aus Link-Parametern, z. B.
  `/?tpl=box&id=EUR014&dbid=42&title=…&items=…&loc=…&size=50x30`. Die Lagerverwaltung erzeugt
  solche Links unter `/labelwerk/<id>`.
- Mit `--inventory https://mein-server.local:15000 --ca ca.crt` holt der Druckserver `/api/locations`.
  `ca.crt` ist das CA-Zertifikat des Caddy auf dem Server (`http://mein-server.local/ca.crt`, siehe
  `https/` in `robotfreak/makerspace-verwaltung`) und gilt auch für den Logger. Port 5000 der App
  ist nur auf dem Server selbst erreichbar, ohne HTTPS.
- Ändert sich das JSON von `/api/locations` (Felder `id`, `name`, `description`, `full_path`,
  `parent_path`, `item_count`, `items`), muss `locToData()` in `index.html` mitziehen.

## Kopplung mit dem Makerspace-Logger

`robotfreak/makerspace-logger` (lokal `~/work/makerspace-logger`), läuft unter
`https://mein-server.local:18080` (intern `http://…:8080`), verwaltet u. a. Filamentspulen mit NFC-Tags.

- Der Druckserver holt mit `--logger URL` die Spulen von `/api/v1/filaments`
  (Felder `id`, `tag_uid`, `brand`, `material`, `color_name`, `color_hex`, `nozzle_temp_c`,
  `bed_temp_c`, `spool_weight_g`, `remaining_g`, `diameter_mm`, `is_active` …). Abbildung auf die
  Vorlage in `filToData()`.
- Der Logger leitet unter `/labelwerk/filament/<id>` mit vorbelegtem Filament-Label weiter
  (Knopf „🏷 Label“ in der Filamentliste).
- QR-Vorgabe für Spulen: `filament:{fid}` (`{tag}` = NFC-Tag). Wird noch von nichts gelesen.
- Beide Listen (Lagerorte, Spulen) laufen über `makeSourceList()` in `index.html`.

## Auf einem Server

`webdienste.sh` in `robotfreak/makerspace-verwaltung` richtet den Druckserver als Dienst `labelwerk` auf Port 8766 ein
(8765 belegt dort OpenSCAD). Von außen geht es über Caddy auf Port 18766 mit Login. Caddy setzt `Host: localhost` und
entfernt `Origin`; der eigene Header `X-Labelwerk` bleibt der Schutz gegen fremde Webseiten. Deshalb nie CORS-Preflights
(`OPTIONS`) erlauben.

## Prüfen

```bash
node test/parsers.test.js
python3 -m py_compile print_server.py
python3 print_server.py --port 8770 --dry-run   # schreibt last_job.tspl statt zu drucken
```

Ein echter Testdruck kostet ein Etikett: vorher fragen.

## Sonstiges

- Das Repo ist öffentlich. Kontaktexporte (`*.vcf`, `*.csv`) und ZIPs sind in `.gitignore`.
- Commit-Nachrichten auf Deutsch.
