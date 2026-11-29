# Labelwerk

Label-Generator für Phomemo-Etikettendrucker (M220, PM-241-BT; 203 dpi, 8 Punkte/mm). Eine einzelne HTML-Datei ohne Build-Schritt.

## Vorlagen

- **Adresse**: Empfänger mit optionaler Absenderzeile
- **Lagerbox**: Boxtyp IKEA Samla (`SAM…`) oder Eurobox (`EUR…`), Bezeichnung, Datenbank-ID, Titel, Inhalt, Standort; QR-Code mit Vorgabe `loc_id:{dbid}` (`{dbid}` = Datenbank-ID, `{id}` = Bezeichnung). Serien per Muster (z. B. `SAM###`, DB-ID zählt optional mit) oder als Liste `Bezeichnung;DB-ID`, als ZIP oder Direktdruck
- **Versand**: Absender, Empfänger, Versandart, Gewicht, Hinweise, Code-128-Barcode
- **Filament**: Material, Hersteller, Farbe (als Raster), Temperaturen, Trocknung, Öffnungsdatum, optional QR
- **Freitext**: Überschrift, Unterzeile, optional QR-Code oder Barcode

Ausgabe ist ein reines Schwarzweiß-PNG in Labelgröße, optional um 90° gedreht.

## Kontakte importieren

vCard- oder Google-CSV-Export (contacts.google.com → Exportieren) laden, durchsuchen, in Adress- oder
Versandlabel übernehmen oder mehrere als ZIP speichern. Die Datei wird nur im Browser gelesen.

## Benutzen

`index.html` im Browser öffnen. Bibliotheken (qrcode-generator, JsBarcode, JSZip) und Schriften
kommen von cdnjs bzw. Google Fonts, es braucht also eine Internetverbindung.

Drucken: PNG in der Phomemo-App als Bild einfügen, auf volle Labelfläche ziehen, Dithering aus.

## Direkt drucken (PM-241-BT und andere TSPL-Drucker)

`print_server.py` stellt Labelwerk unter `http://localhost:8765` bereit und schickt Labels als TSPL-Bitmap
über CUPS an den Drucker. Nur Python-Standardbibliothek, kein Herstellertreiber nötig.

1. Raw-Warteschlange anlegen (Geräte-URI mit `lpinfo -v` finden):

   ```bash
   lpadmin -p PM241_raw -E -v 'usb:///PM-241-BT?serial=…' -m raw
   ```

2. Helfer starten und `http://localhost:8765` öffnen:

   ```bash
   python3 print_server.py
   ```

Dann gibt es Knöpfe für **Drucken**, **Serie drucken** (Lagerboxen) und **Auswahl drucken** (Kontakte).
Optionen: `--printer QUEUE`, `--port N`, `--no-invert` (Standard ist invertiert, weil der
PM-241-BT im Bitmap 0 als Schwarz erwartet; für Drucker mit 1 = Schwarz),
`--dry-run` (schreibt den Auftrag nach `last_job.tspl` statt zu drucken).

Der Helfer lauscht nur auf 127.0.0.1 und nimmt Druckaufträge nur von localhost-Seiten mit eigenem
Header an, damit fremde Webseiten nicht drucken können.

## Tests

```bash
node test/parsers.test.js
```
