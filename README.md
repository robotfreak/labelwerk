# Labelwerk

Label-Generator für Phomemo-Etikettendrucker (M220, PM-241-BT; 203 dpi, 8 Punkte/mm). Eine einzelne HTML-Datei ohne Build-Schritt.

## Vorlagen

- **Adresse**: Empfänger mit optionaler Absenderzeile
- **Absender**: eigene Adresse für Briefe, mehrzeilig oder einzeilig, optional mit „Abs.“
- **Gridfinity**: Symbol (Zylinder-, Sechskant-, Senk-, Linsenkopf- und Holzschraube, Gewindestift, Mutter, Unterlegscheibe, Federring, Gewindeeinsatz, Kugellager, Magnet) und Text wie `M3x10`, optional Unterzeile; passt auf 14-mm-Etiketten. Serie als Liste (`Text;Symbol;Unterzeile` pro Zeile) oder aus Gewinde und Längen (M3 + `6 8 10` → M3x6, M3x8, M3x10), als ZIP oder Direktdruck
- **Elektronik**: Schaltzeichen (IC, Transistor NPN/PNP, MOSFET, Diode, Z-Diode, LED, Widerstand, Potentiometer, Kondensator, Elko, Spule, Quarz, Sicherung, Batterie, Taster, Schalter, Relais, Steckverbinder, Pfosten- und Buchsenleiste) und Text wie `10 kΩ` oder `BC547`, optional Unterzeile; Serie als Liste wie bei Gridfinity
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

**Von anderen Geräten aus** geht es über einen Proxy mit HTTPS und Login, der an 127.0.0.1 weiterreicht und dabei den
Header `Host: localhost` setzt und `Origin` entfernt. Fertig eingerichtet ist das in
[makerspace-verwaltung](https://github.com/robotfreak/makerspace-verwaltung) mit `./webdienste.sh install labelwerk`. Gedruckt
wird dann auf dem Drucker, der am Server hängt oder mit ihm gekoppelt ist.

## Fichero D11s über Bluetooth

Der Druckhelfer druckt auch auf einen Fichero-Etikettendrucker (baugleich AiYin D11s, App „Labelife“
bzw. „Fichero“), ohne Handy-App und ohne Zusatzpakete über klassisches Bluetooth.

1. Einmal koppeln (Drucker einschalten, Handy-App trennen):

   ```bash
   bluetoothctl pair AA:BB:CC:DD:EE:FF
   bluetoothctl trust AA:BB:CC:DD:EE:FF
   ```

   Die Adresse zeigt `bluetoothctl devices`. Gemeint ist der Eintrag `FICHERO_…`,
   nicht `FICHERO_…_BLE`.
2. `print_server.py` neu starten. Der gekoppelte Drucker erscheint als „FICHERO_… (Bluetooth)“ in
   der Druckerauswahl. Mit `--fichero MAC` lässt sich die Adresse vorgeben, mit `--fichero off`
   abschalten.

**Per USB** (meldet sich als „Memory Corp. Printer“) geht es auch ohne Koppeln, über eine
Raw-Warteschlange mit dem Namen `D11s_raw` (anderer Name: `--fichero-queue`). Über CUPS gibt es
allerdings keine Rückmeldungen wie „kein Papier“.

```bash
lpadmin -p D11s_raw -E -v 'usb:///D11s?serial=…' -m raw
```

**Auf einem anderen Rechner** muss das auf diesem Rechner noch einmal eingerichtet werden:
Die Bluetooth-Kopplung gilt nur für den Rechner, auf dem sie gemacht wurde. Die USB-Warteschlange legt CUPS
nicht von selbst an (die automatische `D11s` hat einen falschen Treiber).

```bash
lsusb | grep 09c5          # sieht der Rechner den Drucker?
lpinfo -v | grep -i d11s   # Geräte-URI, z. B. usb://…/D11s?serial=…
sudo lpadmin -p D11s_raw -E -v 'usb:///D11s?serial=…' -m raw
lpstat -e                  # D11s_raw muss auftauchen
```

Danach `print_server.py` neu starten. Er braucht `lpstat`/`lp` bzw. `bluetoothctl` auf dem Rechner selbst,
in einem Docker-Container findet er den Fichero deshalb nicht.

Der Druckkopf ist 12 mm breit (96 Punkte). Passende Größen sind 30 × 14, 40 × 14 und 50 × 14 mm.
Querformat-Labels werden gedreht und quer mittig auf 12 mm beschnitten, deshalb den Rand bei
mindestens 1,5 mm lassen. Schwärzung 1–5 = hell, 6–10 = mittel, 11–15 = kräftig.
Protokoll: [0xMH/fichero-printer](https://github.com/0xMH/fichero-printer).

## Anbindung an die Lagerverwaltung (robotfreak/inventory)

- **Link aus der Lagerverwaltung:** Im Label-Menü eines Lagerorts öffnet „In Labelwerk öffnen“
  Labelwerk mit Bezeichnung, Datenbank-ID, Beschreibung, Artikeln und übergeordnetem Ort.
  Labelwerk versteht dafür Links wie `/?tpl=box&id=EUR014&dbid=42&title=…&items=…&loc=…`
  (jedes Feld einer Vorlage lässt sich so vorbelegen, dazu `size=50x30`).
- **Ortsliste in Labelwerk:** Mit `--inventory` holt der Druckserver alle Lagerorte von
  `/api/locations` der Lagerverwaltung. Labelwerk zeigt sie bei der Vorlage „Lagerbox“ als
  durchsuchbare Liste zum Übernehmen, Drucken oder als ZIP.

  ```bash
  curl -o ca.crt http://mein-server.local/ca.crt     # einmalig: CA-Zertifikat des Servers holen
  python3 print_server.py --inventory https://mein-server.local:15000 --ca ca.crt
  ```

  Alternativ über `LABELWERK_INVENTORY` und `LABELWERK_CA`. Den HTTPS-Zugang auf dem Server richtet
  `https/` in [makerspace-verwaltung](https://github.com/robotfreak/makerspace-verwaltung) ein.
  Direkt auf Port 5000 ist die Lagerverwaltung von anderen Rechnern aus nicht mehr erreichbar.

Der QR-Code enthält standardmäßig `inv_loc:{dbid}`, das Format, das der Scanner der
Lagerverwaltung erkennt.

## Anbindung an den Makerspace-Logger (robotfreak/makerspace-logger)

- **Link aus dem Logger:** In der Filamentliste öffnet „🏷 Label“ Labelwerk mit Material,
  Hersteller, Farbe, Farbton, Durchmesser, Spulengewicht, Temperaturen, Spulen-ID und NFC-Tag.
- **Spulenliste in Labelwerk:** Mit `--logger` holt der Druckserver alle Spulen von
  `/api/v1/filaments`. Labelwerk zeigt sie bei der Vorlage „Filament“ zum Übernehmen, Drucken
  oder als ZIP.

  ```bash
  python3 print_server.py --logger https://mein-server.local:18080 \
      --inventory https://mein-server.local:15000 --ca ca.crt
  ```

Der optionale QR-Code auf Filament-Labels enthält standardmäßig `filament:{fid}`
(`{fid}` = Spulen-ID, `{tag}` = NFC-Tag). Der Logger liest bisher keine QR-Codes.

## Tests

```bash
node test/parsers.test.js
```
