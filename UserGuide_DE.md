# ZUGFeRD E-Rechnung erstellen

Dieses Programm bettet strukturierte Rechnungsdaten (XML) in eine bestehende PDF-Rechnung ein.
Das Ergebnis ist eine ZUGFeRD-konforme PDF-Datei nach dem EN 16931 COMFORT-Profil.

## Was wird benoetigt?

- Ein Windows-PC mit Internetzugang (fuer die einmalige Einrichtung)
- Eine Rechnungs-PDF-Datei
- Die Rechnungsdaten als JSON-Datei (siehe Abschnitt "Rechnungsdaten vorbereiten")

## Einrichtung (einmalig)

### 1. Python installieren

1. Oeffnen Sie im Browser: https://www.python.org/downloads/
2. Klicken Sie auf den gelben Button **"Download Python 3.x.x"**.
3. Starten Sie die heruntergeladene Datei.
4. **Wichtig:** Setzen Sie im Installationsfenster unten den Haken bei **"Add Python to PATH"**.
5. Klicken Sie auf **"Install Now"** und warten Sie, bis die Installation abgeschlossen ist.

### 2. Programm herunterladen

Laden Sie den Projektordner `erechnung` auf Ihren PC herunter und merken Sie sich den Speicherort
(z.B. `C:\Users\IhrName\erechnung`).

### 3. Eingabeaufforderung oeffnen

1. Druecken Sie die Tasten **Windows + R**.
2. Tippen Sie `cmd` ein und druecken Sie **Enter**.
3. Navigieren Sie zum Projektordner. Geben Sie dazu ein (Pfad anpassen):

```
cd C:\Users\IhrName\erechnung
```

### 4. Abhaengigkeiten installieren

Fuehren Sie nacheinander diese drei Befehle aus:

```
python -m venv venv
```

```
venv\Scripts\activate
```

```
pip install -r requirements.txt
```

Nach dem zweiten Befehl sollte am Zeilenanfang `(venv)` erscheinen.
Der dritte Befehl laedt die benoetigten Pakete aus dem Internet herunter.

Die Einrichtung ist damit abgeschlossen.

## Benutzung

### Rechnungsdaten vorbereiten

Die Rechnungsdaten muessen als JSON-Datei vorliegen.
Im Projektordner finden Sie die Datei `template.json` als Vorlage.

**Variante A -- Vorlage manuell ausfuellen:**

1. Erstellen Sie eine Kopie von `template.json` (z.B. `meine_rechnung.json`).
2. Oeffnen Sie die Kopie mit einem Texteditor (z.B. Notepad).
3. Ersetzen Sie die Beispielwerte durch Ihre Rechnungsdaten.
4. Die Felder `_comment` und `_codes` am Anfang sind nur Hilfstext und werden ignoriert.

**Variante B -- Automatisch aus PDF extrahieren (mit KI):**

In der Datei `extract_invoice_prompt.md` finden Sie einen Prompt, den Sie zusammen mit Ihrer
Rechnungs-PDF an ein KI-Modell senden koennen (z.B. ChatGPT, Claude). Das Modell gibt Ihnen
die Rechnungsdaten als JSON zurueck, die Sie in eine Datei speichern.

### Wichtige Felder in der JSON-Datei

| Feld | Bedeutung | Beispiel |
|------|-----------|----------|
| `invoice_number` | Rechnungsnummer | `"RE-2026-001"` |
| `invoice_date` | Rechnungsdatum (JJJJ-MM-TT) | `"2026-02-14"` |
| `type` | `"380"` = Rechnung, `"381"` = Gutschrift | `"380"` |
| `currency` | Waehrung (3 Buchstaben) | `"EUR"` |
| `vat_rate` | Umsatzsteuersatz in Prozent | `19.0` |
| `seller` | Verkaeuferdaten (Name, Adresse, USt-IdNr.) | siehe Vorlage |
| `customer` | Kaeufer/Empfaenger | siehe Vorlage |
| `items` | Einzelne Rechnungspositionen | siehe Vorlage |
| `payment` | Zahlungsinformationen (IBAN, BIC) | siehe Vorlage |

### ZUGFeRD-PDF erzeugen

1. Oeffnen Sie die Eingabeaufforderung (`cmd`) und navigieren Sie zum Projektordner:

```
cd C:\Users\IhrName\erechnung
```

2. Aktivieren Sie die virtuelle Umgebung:

```
venv\Scripts\activate
```

3. Fuehren Sie das Programm aus:

```
python zugferd.py meine_rechnung.json meine_rechnung.pdf
```

Ersetzen Sie `meine_rechnung.json` und `meine_rechnung.pdf` durch die tatsaechlichen Dateinamen.
Wenn die Dateien nicht im Projektordner liegen, geben Sie den vollstaendigen Pfad an:

```
python zugferd.py "C:\Users\IhrName\Documents\rechnung.json" "C:\Users\IhrName\Documents\rechnung.pdf"
```

**Hinweis:** Pfade mit Leerzeichen muessen in Anfuehrungszeichen stehen.

4. Die fertige ZUGFeRD-PDF wird im selben Ordner wie die Eingabe-PDF erstellt.
   Der Dateiname endet auf `_zugferd.pdf`.
   Sie koennen mit `-o` auch einen eigenen Ausgabepfad angeben:

```
python zugferd.py rechnung.json rechnung.pdf -o "C:\Users\IhrName\Documents\fertig.pdf"
```

### Ausgabe pruefen

Wenn alles funktioniert hat, erscheint eine Zusammenfassung:

```
ZUGFeRD invoice written to rechnung_zugferd.pdf
  Lines: 5 | Net: 6100.00 EUR | VAT: 1159.00 EUR | Total: 7259.00 EUR
```

Falls Fehler auftreten (z.B. fehlende Pflichtfelder), werden diese in Rot angezeigt.
Korrigieren Sie die JSON-Datei entsprechend und fuehren Sie den Befehl erneut aus.

## Haeufige Probleme

**"python" wird nicht erkannt:**
Python wurde nicht zum PATH hinzugefuegt. Installieren Sie Python erneut und setzen Sie
dabei den Haken bei "Add Python to PATH".

**"No module named facturx":**
Die Abhaengigkeiten wurden nicht installiert. Stellen Sie sicher, dass Sie `venv\Scripts\activate`
ausgefuehrt haben und danach `pip install -r requirements.txt`.

**Fehlermeldung "ERROR: ... is required":**
In der JSON-Datei fehlt ein Pflichtfeld. Die Fehlermeldung nennt das fehlende Feld.
Ergaenzen Sie es in der JSON-Datei.

**Umlaute in Dateipfaden:**
Falls Probleme mit Umlauten im Dateipfad auftreten, verschieben Sie die Dateien in einen
Ordner ohne Sonderzeichen im Pfad (z.B. `C:\Rechnungen\`).
