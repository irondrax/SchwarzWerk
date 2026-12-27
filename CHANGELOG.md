# Änderungen

## 0.8.8 (Hotfix)
- Beim Öffnen eines Dokuments ragt das Fenster nicht mehr über den Bildschirmrand. Bei wenig Platz blendet die
  Werkzeugleiste „Breite“, „Seite“, Seitenzahl und Zoomwert aus. Lange Dateinamen werden gekürzt.
- „Neu beginnen“ in der Karte „Weiterarbeiten“: öffnet das Dokument ohne den gemerkten Stand.
- Kein Absturz mehr, wenn das Programm kurz nach einer abgebrochenen Update-Suche geschlossen wird.

## 0.8.7 (Hotfix)
- **Neuer Name: SchwärzWerk**, mit neuem Schriftzug. Im dunklen Design ist der Balken weiß, damit er sichtbar bleibt.
  Programmdatei, Ordner und Downloads heißen technisch weiter „SchwarzWerk“, damit Updates und gemerkte Stände
  funktionieren.
- **Neues Startfenster:** links ein neues Dokument, rechts „Weiterarbeiten“ und die zuletzt geöffneten Dateien. Beim
  ersten Start stehen dort die drei Schritte. Nur noch beschriftete Knöpfe; die übrigen erscheinen mit dem Dokument.
- „Fortsetzen“ lädt den gemerkten Stand ohne Rückfrage. Gespeicherte Arbeitsstände lassen sich direkt öffnen.
- **Neues Update-Fenster:** Suchen, Neuerungen, Installation und Neustart laufen in einem einzigen Fenster.
  „Nach Updates suchen“ steht jetzt auch in den Einstellungen.
- Link zur Projektseite auf GitHub auf der Startseite und in der Hilfe.

## 0.8.6 (Hotfix)
- **Geschwärzte Scans sind nicht mehr um ein Mehrfaches größer als das Original.** Die geschwärzten Seitenbilder werden
  wieder so stark komprimiert wie vorher. Bereits gespeicherte Dateien ändern sich nicht; bei Bedarf neu speichern.

## 0.8.5 (Hotfix)
**Deutlich weniger falsche Schwärzungen.**
- „Name: Bitte ausfüllen“, „Herr Kollege“ und Ähnliches gelten nicht mehr als Name.
- Vergilbte oder verrauschte Scans: keine Fantasiewörter mehr durch die Erkennung farbiger Schrift.
- „Herr Lang“ schwärzt nicht mehr „nicht lang“: Einzelne Namen, Orte und Organisationen zählen nur großgeschrieben.
  Eigene Begriffe gelten weiter unabhängig von der Schreibweise.
- Neu: **Unsichere Treffer** stehen mit „?“ in der Liste, werden aber **nicht geschwärzt**. Mit „Alle schwärzen“ oder
  dem Haken lassen sie sich übernehmen; vor dem Speichern fragt das Programm einmal nach. Bitte kurz durchsehen.
- Neu: **Fachwörterbuch** für schulische, psychologische und medizinische Berichte (Testverfahren, Medikamente,
  Diagnosen, Therapie- und Schulbegriffe). „Heidelberger Rechentest“ oder „Turm von London“ gelten nicht als Ort.
  Begriffe, die auch Nachnamen sind („Romberg“, „Vojta“), werden als unsicher angezeigt.
- **Allein stehende Vor- und Nachnamen** werden geschwärzt, wenn der Name im Dokument erkannt wurde: „Miriam Oswald“ …
  „Miriam lacht“, „Miriams Heft“. Ist der Nachname auch ein gewöhnliches Wort („im Sommer“), wird er als unsicher gezeigt.
- Bereits gespeicherte Bearbeitungsstände behalten ihre Haken. Für die neuen Regeln beim Öffnen „Neu beginnen“ wählen.
- Nachnamen mit Sonderzeichen („Dvořák“, „Şahin“) werden nach einer Anrede vollständig erkannt.

## 0.8.4 (Hotfix)
**Wichtig: schließt Fälle, in denen Daten ungeschwärzt blieben.** Bereits geschwärzte Dateien, auf die einer der Punkte
zutrifft, bitte noch einmal prüfen.

PDF und Scans
- Gedrehte Seiten: Balken und selbst gezogene Bereiche sitzen jetzt an der richtigen Stelle.
- Wird das Original nach dem Öffnen verändert, speichert SchwarzWerk nicht mehr, sondern bietet an, neu zu lesen.
- Einstellige Hausnummern, Initialen und sehr kleine Schrift werden gelesen.
- „Name:Lukas Brenner“ (ohne Leerzeichen) wird geschwärzt; teilweise überlappende Treffer lassen keinen Rest stehen.
- Scan-Seiten mit nur einer kurzen Zeile gelten nicht mehr als leer. Blau gedruckter Text wird gelesen.
- Schrift, die als Zeichnung gespeichert ist, wird per Texterkennung gelesen. Solche Seiten werden beim Schwärzen in ein
  Bild umgewandelt, ebenso Seiten, auf denen ein Bereich eine gezeichnete Unterschrift nur teilweise abdeckt.
- Mehrseitige, gedrehte TIFF-Dateien: alle Seiten werden geladen.

Erkennung
- Adressen wie „Hamburger Str. 165“, „Am Markt 5“, „Straße des 17. Juni 135“, „Musterstraße 12-14“.
- Namen in GROSSBUCHSTABEN, mit Initiale („Dr. A. Kessler“) und über einen Zeilenumbruch.
- Datum „12. März 2021“ und „2021-03-12“, Kranken- und Rentenversicherungsnummer.

Word
- Namen neben Tabulatoren und Zeilenumbrüchen werden geschwärzt; Tabulatoren werden nicht mehr vervielfacht.
- Gelöschter Text aus der Änderungsverfolgung, Diagramm- und SmartArt-Beschriftungen und Formulardaten werden
  mitgeschwärzt. Bildbeschreibungen, Vorschaubild, Firma, Bearbeiterliste und eigene Eigenschaften werden entfernt.
- Unterschriften: auch frei schwebende Bilder; Nummern stammen immer aus der Word-Datei.

Neu: Kontrolle nach dem Speichern
- Die fertige Datei wird nach allen ausgewählten Begriffen durchsucht. Ist noch etwas lesbar, erscheint eine Warnung mit
  Fundort. Bei Scans prüft das nur die Textebene, nicht das Bild.
- Vor dem Speichern wird gefragt, wenn ausgewählte Begriffe auf keiner Seite gefunden wurden.

Sonstiges
- Gemerkte Stände aus 0.8.3 werden einmal neu gelesen; Haken, Farben und Bereiche bleiben, neue Treffer kommen dazu.
- „Später neu starten“ nach einem Update schaltet die Rückfrage bei ungespeicherter Arbeit nicht mehr ab.
- „Liste leeren“ löscht die Dateipfade vollständig.
- Neue Vollversionen ohne Hotfix-Paket werden angezeigt. Fehlen die Sprachdaten der Texterkennung, erscheint eine Warnung.

## 0.8.3 (Hotfix)
- **Bearbeitungsstand speichern und später weitermachen**
  - „Stand merken“ (Strg+M): automatisch je Dokument. Beim nächsten Öffnen fragt SchwarzWerk „Weitermachen?“.
  - „Stand speichern unter …“ (Strg+Umschalt+S): als Projektdatei `.swproj`; Öffnen per Dialog oder Ablegen.
  - Gespeichert werden Treffer, Haken, Kategorie-Filter, Bereiche, Farben und die zuletzt sichtbare Seite – bei
    PDFs/Scans auch das Ergebnis der Texterkennung, damit sie nicht erneut laufen muss.
  - Wurde das Original seither verändert, werden Auswahl und Farben übernommen, Bereiche nicht.
  - Rückfrage bei ungespeicherter Arbeit: „Geschwärzt speichern / Stand merken / Verwerfen / Abbrechen“.
  - Startseite markiert Dokumente mit gemerktem Stand; Rechtsklick „Gemerkten Stand löschen“.
  - Hinweis: Ein Stand enthält die gefundenen Daten unverschlüsselt.
- Fehler aus 0.8.2 behoben: Die Ansicht hielt die PDF-Datei unter Windows gesperrt (Original ließ sich nicht
  verschieben/ändern, und die Word-Vorschaukopie konnte nicht gelöscht werden). Die Ansicht liest das Dokument
  jetzt in den Arbeitsspeicher.

## 0.8.2 (Hotfix)
Fehler
- **Absturz nach dem Hotfix 0.8.1** („No module named 'schwarzwerk.app'“) behoben: Hotfixes enthalten jetzt alle
  Programmdateien des Pakets (wenige hundert KB), damit auch der Lader von 0.8.0 alles findet. Ab der nächsten
  vollständigen Version sucht der Lader fehlende Module zusätzlich im Programm und startet bei einem defekten Hotfix
  automatisch ohne ihn.
- Datenschutz: Die ungeschwärzte Ansichtskopie von Word-Dateien wird gelöscht (beim Schließen, bei neuem Dokument,
  Startseite; alte Reste beim Programmstart).
- Hinweis „Text unter Unterschrift“ wurde sofort überschrieben – jetzt in der Abschlussmeldung.
- Schließen während des Speicherns wartet, bis die Datei fertig ist.
- Speichern ist atomar: Bei einem Fehler bleibt eine vorhandene Zieldatei unverändert.

Neu
- Passwortgeschützte PDFs: Passwortabfrage beim Öffnen (Passwort nur im Arbeitsspeicher); die geschwärzte Kopie
  wird ohne Passwort gespeichert.

Leistung
- Große Dokumente öffnen sofort: Seiten erscheinen als Platzhalter und werden nach und nach gerendert.
- Die Ansicht öffnet das Dokument nur einmal (bei Fotos wird das Bild nicht mehr je Seite neu umgewandelt).
- Parallele Texterkennung erst ab 3 Scan-Seiten.

## 0.8.1 (Hotfix)
- Schriftzug im Dunkelmodus ohne weißen Rand: „Schwarz“ ist weiß, „Werk“ bleibt #E1394F.

## 0.8.0
Fehler
- Hell/Dunkel-Wechsel: Symbole, Logo, Schriftzug und Hinweise wurden nicht neu gezeichnet und blieben in der
  alten Farbe. Jetzt wird alles Farbabhängige erneuert; „Wie Windows“ folgt dem System auch während der Laufzeit.
- Fortschritt zeigte anfangs „Seite 0 von N“; Einzahl/Mehrzahl in der Zusammenfassung („1 Stelle“).
- Ein-Tasten-Kürzel B/O lösten auch beim Tippen in Liste oder Suchfeld aus.

Design
- Logo-Symbol sauber ausgeschnitten (Hintergrund außen transparent, weiße Seite bleibt); scharf auf HiDPI.
- Schriftzug „Schwarz“ schwarz, „Werk“ #E1394F – in beiden Designs; im Dunkelmodus beide mit feinem weißem Rand.
- Akzentfarbe Markenrot #E1394F; Warnhinweise in Bernstein.
- Kopfleiste aufgeräumt: Symbole für Startseite, Öffnen, Hell/Dunkel-Schnellschalter, Einstellungen, Hilfe, Updates.
- Umschalter „Geschwärzt | Original“; schlankere Ansichtsleiste; breitere Trefferliste.
- Leere Kategorien gedämpft; Hinweis, wenn nichts gefunden wurde.
- „Zuletzt geöffnet“ mit Dateiname, Ordner und Zeitpunkt („heute 14:32“).

Komfort
- F3 / Umschalt+F3: nächste/vorherige geschwärzte Stelle; Enter im Suchfeld springt zum Treffer.
- In der Liste: Leertaste = an/abwählen, Entf = entfernen.
- Nach dem Speichern: Hinweisleiste mit „Datei öffnen / Ordner öffnen“ statt Dialog; letzter Speicherordner wird gemerkt.
- Strg+R erneut analysieren; „Ganze Seite“ (Strg+9) und 100 % (Strg+1).

## 0.7.3
- Neues Logo: Symbol aus dem Logo-Bild für Fenster, Taskleiste und Startseite; Schriftzug „Schwarz“ in Textfarbe,
  „Werk“ in #E1394F.
- Rückfragen (Speichern/Verwerfen/Abbrechen, Ja/Nein) mit deutschen Schaltflächen.

## 0.7.2
- Updates nur noch als Hotfix: Es werden ausschließlich geänderte Programmdateien geladen (wenige KB),
  nie mehr das ganze Programm. Jeder Hotfix ist mit SHA-256 geprüft.
- Größere Versionen werden nicht mehr automatisch installiert; der Hinweis verweist auf die Download-Seite.
- Start ohne Hotfix: `SchwarzWerk.exe --ohne-hotfix`.
- Vollständiges Programm: `SchwarzWerk-Komplett.zip` (einmalig manuell installieren, danach nur Hotfixes).

## 0.7.1
- Text unter farbigen Unterschriften (z. B. blauer Kugelschreiber) wird wieder lesbar: die Tinte wird vor der
  Texterkennung von Schrift getrennt.
- Unterschriften dürfen über die ganze Zeile gehen; ihre Fläche wird vollständig geschwärzt.
- Hinweis in der Statuszeile, wenn Text unter einer Unterschrift liegt und nachgeprüft werden sollte.

## 0.7.0
- Updater: Fortschrittsfenster mit Phasen (Herunterladen mit MB-Anzeige, Prüfsumme, Entpacken, Installieren).
  Die Installation läuft in einem sichtbaren Konsolenfenster mit Dateifortschritt und wird abbrechbar bis zum Start.
- Neue Kategorie „Unterschrift“: handschriftliche Unterschriften auf Scans, eingefügte Unterschriftsbilder in PDF
  und Word werden als Vorschlag gelistet (standardmäßig aktiv, einzeln abwählbar).
- „Startseite“-Schaltfläche (Strg+H): fragt vor dem Zurückkehren, speichert oder verwirft die Bearbeitung.
- Drag & Drop funktioniert im gesamten Fenster; beim Ziehen erscheint ein Hinweis „Dokument hier ablegen“.
- Scharfe Ansicht: Seiten werden in der Auflösung des Zooms gerendert (bis 300 dpi).

## 0.6.3
- „Zuletzt geöffnet“: einzelne Einträge entfernen (Entf-Taste oder Rechtsklick) oder die ganze Liste leeren.
- Neue, klar gezeichnete Symbole für Rückgängig, Wiederholen, Einstellungen, Hilfe, Updates und Zoom.

## 0.6.2
- Absturz behoben: Wer Begriffe oder Kategorien mehrmals hintereinander an- und abwählte, konnte das Programm
  zum Absturz bringen.

## 0.6.1
- Leere Scan-Seiten werden nicht mehr gelesen: Es entstehen keine Treffer und keine Balken mehr.
  Die Statuszeile nennt leere Seiten.
- Rauschen der Texterkennung wird herausgefiltert; Namen und Orte aus Zeichenfetzen (z. B. „EEE“, „ADE Ka SON“)
  werden nicht mehr gemeldet.
- Hinweis: Großgeschriebene Abkürzungen wie „BASF“ werden automatisch nicht mehr erkannt. Bitte bei Bedarf
  über „＋ Begriff“ hinzufügen.

## 0.6.0
- Schwärzungsfarben: Jede Kategorie (Name, Adresse, Organisation, Sonstiges, Eigene Begriffe) bekommt eine eigene
  Farbe – in der Vorschau und im gespeicherten Dokument.
- Einzelne Begriffe können über Rechtsklick → „Schwärzungsfarbe …“ eine eigene Farbe erhalten.
- Kategorie-Farben lassen sich in den Einstellungen ändern und auf Standard zurücksetzen.
- Legende im Speicherdialog zeigt, welche Farbe welche Kategorie hat.
- Word: Blöcke erscheinen in der Begriffsfarbe; der Nachbartext bleibt unverändert gefärbt.

## 0.5.0
**Wichtig für Nutzer von 0.2–0.4:** Bitte diese Version einmalig manuell herunterladen (ZIP entpacken).
Der Updater dieser alten Versionen hatte einen Fehler (siehe unten) und bricht bei 0.5.0 bewusst ab.

Fehlerbehebungen
- Updater: konnte beim Aktualisieren fremde Dateien im Programmordner löschen (z. B. wenn das ZIP direkt in
  „Downloads“ entpackt wurde). Kopiert jetzt nur noch, löscht nie; das ZIP enthält einen Ordner „SchwarzWerk“.
- Ergebnis einer abgebrochenen Analyse konnte in einem neu geöffneten Dokument landen.
- Oberfläche fror beim ersten Analysieren kurz ein (Sprachmodell wurde im Vordergrund geladen).
- Handy-Fotos mit EXIF-Drehung lagen quer und wurden nicht erkannt.

Datenschutz
- Word: auch Textfelder, Fuß-/Endnoten, Kommentare, Hyperlink-Ziele (mailto:) und Autorennamen
  (Kommentare, Änderungsverfolgung) werden geschwärzt bzw. entfernt.
- PDF: Kommentare/Notizen, Formularfeld-Inhalte, Lesezeichen, Links und Dateianhänge werden bereinigt.

Texterkennung
- Bildaufbereitung: Schatten/ungleichmäßige Ausleuchtung ausgleichen, Kontrast, Rauschminderung,
  automatisches Begradigen schiefer Seiten, Auflösung passend zum Scan (300–450 dpi).
- Seiten mit gedruckter Kopfzeile + gescanntem Inhalt werden jetzt erkannt.
- Silbentrennung am Zeilenende („Muster-“ / „mann“) wird zusammengeführt und beide Teile geschwärzt.
- Typische OCR-Verwechsler in Nummern (O/0, l/1, S/5 …) bei Telefon, IBAN, Datum, PLZ.
- Mehrere Scan-Seiten werden parallel erkannt (Messung: 6 Seiten 33,6 s → 12,7 s).

Leistung
- Hervorheben beim Überfahren färbt Balken nur noch um statt sie neu zu erzeugen.
- Textausschnitte und Zählungen der Trefferliste werden zwischengespeichert; schnellere Fundstellensuche.

## 0.4.0 (14.12.2026)
- Neues Design im Windows-11-Stil, hell/dunkel (folgt Windows), eigenes App-Icon.
- Startbildschirm mit Drop-Zone und „Zuletzt geöffnet“; Schrittanzeige Öffnen › Prüfen › Speichern.
- Fortschrittsanzeige mit Abbrechen; Speichern im Hintergrund, danach „Datei/Ordner öffnen“.
- Trefferliste nach Kategorien gruppiert, mit Anzahl, Seiten, Textausschnitt und Suche; Kategorie ändern per Rechtsklick.
- Seiten-Miniaturen, Zoom-Regler, Hervorhebung beim Überfahren, Bereiche verschieben/vergrößern.
- Rückgängig/Wiederholen, Warnung bei ungespeicherter Arbeit, Einstellungen-Dialog, Tastenkürzel (F1).

## 0.3.0
- Es werden nur noch ganze Wörter geschwärzt – nie einzelne Buchstaben innerhalb eines Wortes.
- Filter nach Kategorien: Name, Adresse, Organisation, Sonstiges.
- Originalgetreue Seitenansicht sofort nach dem Laden, mit Zoom und Balken-Vorschau.
- Bereiche mit der Maus schwärzen (Unterschriften, Stempel, nicht erkannter Text).
- Word-Dateien werden mit installiertem Microsoft Word originalgetreu angezeigt.

## 0.2.0
- Updater (nur auf Knopfdruck, mit SHA-256-Prüfung).

## 0.1.0
- Erste Version: PDF, Word, Scans mit lokaler OCR.
