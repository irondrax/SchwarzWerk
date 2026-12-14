# SchwarzWerk

Windows-Programm zum **lokalen Schwärzen** personenbezogener Daten in PDF- und Word-Dokumenten (.docx)
sowie in **gescannten Dokumenten** (Scan-PDFs, JPG, PNG, TIFF).
Es werden **keine Daten ins Internet gesendet** – das Programm sperrt beim Start sogar aktiv jeden
Netzwerkzugriff des eigenen Prozesses.

## Was wird erkannt?
Namen, Adressen (Straße + Hausnr.), PLZ + Ort, Telefon-/Mobilnummern, E-Mail, IBAN, Datumsangaben
(z. B. Geburtsdatum), Steuer-ID/Ausweisnummern, Web-Adressen – optional Firmen/Organisationen.
Namen und Orte erkennt ein lokales KI-Sprachmodell (spaCy, Deutsch), der Rest über feste Muster.
Eigene Begriffe lassen sich zusätzlich hinzufügen; jeder Treffer kann per Haken ab-/angewählt werden.

## Bedienung
1. Dokument per Drag & Drop ins Fenster ziehen oder „Dokument öffnen“ – die Seiten werden sofort
   **originalgetreu** angezeigt (Zoom: Strg+Mausrad, „Seitenbreite“).
2. Nach der Analyse liegen schwarze Balken über den gefundenen Stellen.
   - **Filter** Name / Adresse / Organisation / Sonstiges: ganze Kategorien ein- oder ausschalten.
   - Einzelne Treffer per Haken in der Liste oder per **Klick auf den Balken** ab-/anwählen
     (abgewählt = rot gestrichelter Rahmen). Klick auf einen Listeneintrag springt zur Stelle.
   - „👁 Original zeigen“ blendet die Balken aus und zeigt die Fundstellen nur umrandet.
   - **„▭ Bereich schwärzen“**: Rechteck mit der Maus ziehen (z. B. Unterschrift, Stempel, Foto oder
     von der OCR nicht erkannter Text). Rechtsklick auf den Bereich entfernt ihn.
3. „Geschwärzt speichern…“ → Kopie wird gespeichert (`…_geschwaerzt.pdf/.docx`), das Original bleibt unverändert.

Geschwärzt werden immer **nur ganze Wörter** – nie einzelne Buchstaben innerhalb eines Wortes.
Word-Dateien werden originalgetreu angezeigt, wenn Microsoft Word installiert ist (lokale Umwandlung,
nichts verlässt den PC); sonst erscheint eine Textansicht.

**PDF:** Der Text wird echt entfernt (nicht nur überdeckt), Metadaten (Autor usw.) werden gelöscht.
**Word:** Treffer werden durch `█████` ersetzt, Dokumenteigenschaften geleert.

> Automatische Erkennung ist nie 100 % perfekt – das Ergebnis vor der Weitergabe kurz prüfen.
**Scans / Bilder:** Seiten ohne Textebene werden automatisch per **lokaler Texterkennung (OCR)** gelesen
(in PyMuPDF eingebautes Tesseract, deutsche Sprachdaten liegen im Ordner `tessdata`). Die gefundenen Stellen
werden direkt **in den Bildpixeln** geschwärzt – darunter bleibt nichts erhalten. Bilddateien werden als PDF gespeichert.
Bei gemischten Seiten (Text + eingescannte Bereiche) die Option „Texterkennung (OCR) erzwingen“ aktivieren.

> Tipp für gute OCR-Ergebnisse: mit mindestens 300 dpi scannen. Handschrift wird nicht zuverlässig erkannt.
> Alte .doc-Dateien vorher in Word als .docx speichern.

## Installation
**Fertige EXE:** Im GitHub-Reiter *Actions → Windows-Build* das Artefakt `SchwarzWerk-Windows` herunterladen,
entpacken, `SchwarzWerk.exe` starten.

**Selbst bauen (Windows, PowerShell, Python 3.12):**
```powershell
./build_windows.ps1
```

**Direkt aus dem Quellcode starten:**
```powershell
pip install -r requirements.txt
python -m spacy download de_core_news_md
python run.py
```

Tests: `pip install pytest && python -m pytest`

## Neues Release erstellen
Version in `schwarzwerk/__init__.py` erhöhen und einen Commit mit `[release]` in der Nachricht pushen –
GitHub Actions baut die EXE, testet sie und veröffentlicht sie als Release (`SchwarzWerk-Windows.zip`).

## Updates
Button **„🔄 Updates“**: fragt – nur auf Knopfdruck und nach Bestätigung – bei GitHub nach einer neuen Version.
Es werden dabei keine Dokumente oder Inhalte übertragen; die Netzwerksperre gibt ausschließlich die
GitHub-Server (und ggf. den System-Proxy) frei, und nur für die Dauer der Prüfung.
Das Update wird per SHA-256-Prüfsumme kontrolliert, danach ersetzt SchwarzWerk seine Dateien und startet neu.
