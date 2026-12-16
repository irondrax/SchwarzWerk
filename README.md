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
Der Ablauf ist in drei Schritte gegliedert – oben im Fenster sichtbar: **1 Öffnen · 2 Prüfen · 3 Speichern**.

1. **Öffnen:** Datei ins Fenster ziehen, „Datei auswählen …“ oder eine Datei aus „Zuletzt geöffnet“ wählen.
   Die Seiten erscheinen sofort originalgetreu; die Analyse läuft mit Fortschrittsanzeige im Hintergrund
   und kann abgebrochen werden.
2. **Prüfen:**
   - Rechts: Treffer nach Kategorien (**Name, Adresse, Organisation, Sonstiges**, Eigene Begriffe) mit Anzahl
     der Stellen. Haken an der Kategorie = Filter, Haken am Begriff = schwärzen. Suchfeld (Strg+F).
   - Auf der Seite: Klick auf einen Balken = (nicht) schwärzen, Rechtsklick = Kategorie ändern / entfernen.
     Maus über Liste oder Balken hebt alle Vorkommen farbig hervor.
   - **Bereich schwärzen (B):** Rechteck aufziehen; verschieben, an der Ecke vergrößern, Rechtsklick entfernt.
   - **Original zeigen (O)**, Zoom, Seiten-Miniaturen, **Rückgängig/Wiederholen (Strg+Z / Strg+Y)**.
3. **Speichern (Strg+S):** Kopie `…_geschwaerzt.pdf/.docx`, danach „Datei öffnen“ oder „Ordner öffnen“.
   Das Original wird nie verändert. Beim Schließen mit ungespeicherter Arbeit fragt das Programm nach.

**Unterschriften:** Handschriftliche Unterschriften (auf Scans) und eingefügte Unterschriftsbilder (PDF, Word)
werden als Vorschlag in der Kategorie „Unterschrift“ gelistet. Bitte prüfen: Die Erkennung ist eine Schätzung
und kann Stempel oder Striche einschließen bzw. Unterschriften übersehen. Einzelne Vorschläge lassen sich abwählen.

**Startseite (Strg+H):** Führt zurück zur Startseite. Ist ein Dokument offen, fragt das Programm vorher nach –
die Bearbeitung endet dann.

**Schwärzungsfarben:** Jede Kategorie hat eine eigene Farbe (Name rot, Adresse blau, Organisation violett,
Sonstiges grün). Rechtsklick auf einen Begriff → „Schwärzungsfarbe …“ setzt eine eigene Farbe für diesen Begriff;
Rechtsklick auf eine Kategorie ändert die Farbe der ganzen Gruppe. Standardfarben stellen die Einstellungen wieder her.
Die Legende nach dem Speichern erklärt die verwendeten Farben.

**Einstellungen (⚙):** KI-Erkennung, OCR erzwingen, Design (wie Windows / hell / dunkel), Verlauf.
**Hilfe (F1):** alle Tastenkürzel.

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

Vor der Texterkennung wird jede Scan-Seite aufbereitet (Schatten ausgleichen, Kontrast, Rauschen mindern,
schiefe Seiten begradigen); mehrere Seiten werden parallel erkannt. Messung mit `python tools/ocr_benchmark.py`.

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
GitHub Actions baut die EXE, testet sie und veröffentlicht sie als Release (`SchwarzWerk-Komplett.zip`).

**Hotfixes:** Commit-Nachricht mit `[hotfix]` erzeugt `SchwarzWerk-Hotfix.zip` (nur die geänderten Dateien seit
`tools/hotfix_base.txt`). Die Basis wird mit `[release]` und einer vollständigen Version neu gesetzt.
Lokal testen: `python tools/make_hotfix.py`.

## Updates
Button **„🔄 Updates“**: fragt – nur auf Knopfdruck und nach Bestätigung – bei GitHub nach einer neuen Version.
Es werden dabei keine Dokumente oder Inhalte übertragen; die Netzwerksperre gibt ausschließlich die
GitHub-Server (und ggf. den System-Proxy) frei, und nur für die Dauer der Prüfung.
Das Update wird per SHA-256-Prüfsumme kontrolliert, danach ersetzt SchwarzWerk seine Dateien und startet neu.
