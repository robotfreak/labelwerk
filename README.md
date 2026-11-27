# Labelwerk

Label-Generator für den Phomemo M220 (203 dpi, 8 Punkte/mm). Eine einzelne HTML-Datei ohne Build-Schritt.

## Vorlagen

- **Adresse**: Empfänger mit optionaler Absenderzeile
- **Lagerbox**: QR-Code, Box-ID, Titel, Inhalt, Standort; Serien (z. B. `BOX-###`) als ZIP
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

## Tests

```bash
node test/parsers.test.js
```
