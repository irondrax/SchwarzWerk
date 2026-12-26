"""Fehltreffer: Texte ohne Personendaten dürfen (fast) nichts schwärzen – und echte Namen nicht verloren gehen."""
import numpy as np
import pymupdf as fitz
import pytest

from schwarzwerk import detect, docx_redact, engine, ocr, pdf

pytestmark = pytest.mark.skipif(not detect.nlp_available(), reason="kein Sprachmodell")
needs_ocr = pytest.mark.skipif(not pdf.ocr_available(), reason="keine OCR-Sprachdaten")

TEXTS = {
    "Arztbrief": """Entlassungsbrief
Diagnosen:
F90.0 Einfache Aktivitäts- und Aufmerksamkeitsstörung
F81.0 Lese- und Rechtschreibstörung
Aktuelle Anamnese
Die Vorstellung erfolgte wegen Konzentrationsproblemen. Schwangerschaft und Geburt verliefen komplikationslos.
Körperlicher Befund
Größe 128 cm, Gewicht 26 kg, Blutdruck 100/60 mmHg. Herz und Lunge unauffällig. Reflexe seitengleich.
Psychopathologischer Befund
Bewusstseinsklar, allseits orientiert. Stimmung ausgeglichen, Antrieb gesteigert. Kein Hinweis auf Suizidalität.
Testpsychologische Untersuchung
WISC-V: Sprachverständnis 104, Visuell-räumliche Verarbeitung 97, Arbeitsgedächtnis 85, Verarbeitungsgeschwindigkeit 88
CBCL, TRF und YSR waren auffällig. Der DISYPS-III bestätigt den Verdacht.
Medikation: Methylphenidat 10 mg morgens, Melatonin 2 mg zur Nacht
Procedere: Wir empfehlen Ergotherapie und eine Wiedervorstellung in 3 Monaten.""",
    "Ergotherapie": """Bericht über die ergotherapeutische Behandlung
Verordnung: Sensomotorisch-perzeptive Behandlung, 10 Einheiten
Name der Praxis und Stempel
Therapieziele
Verbesserung der Graphomotorik
Verbesserung der Handlungsplanung
Steigerung der Ausdauer
Eingesetzte Mittel: Marburger Konzentrationstraining, Schaukel, Trampolin, Knete, Bohnenbad
Der Junge zeigt Freude am Bauen mit Lego und Playmobil. Beim Schneiden mit der Schere braucht er Hilfe.
Das Mädchen kann Schleife binden, Fahrrad fahren und schwimmen. Die Stifthaltung ist verkrampft.
Name: Bitte in Druckbuchstaben ausfüllen
Patient: Siehe Deckblatt
Patientin: Weiblich
Frau Kollegin, Herr Kollege, die Herren Ärzte
Dr. Titel bitte angeben""",
    "Formular": """ANTRAG AUF KOSTENÜBERNAHME
ANGABEN ZUR PERSON
Name: Vorname: Geburtsdatum:
Straße und Hausnummer:
Familienstand: ledig Verheiratet Geschieden
Krankenkasse Versichertennummer Status
VERORDNUNG VON HEILMITTELN
Bitte Zutreffendes ankreuzen
Erstverordnung Folgeverordnung Gruppentherapie Hausbesuch
Unterschrift des Antragstellers
Datum, Stempel, Unterschrift
WICHTIGER HINWEIS
Bitte beachten Sie die Rückseite""",
    "Schule": """Zeugnis für das zweite Halbjahr
Deutsch Lesen befriedigend
Mathematik ausreichend
Sachunterricht gut
Religion Sport Musik Kunst sehr gut
Arbeitsverhalten und Sozialverhalten
Er arbeitet im Unterricht mit und meldet sich häufig. Im Fach Deutsch benötigt er Unterstützung.
Bemerkungen: Teilnahme an der Arbeitsgemeinschaft Schach. Versäumte Tage 3, davon entschuldigt 3.
Wechsel an die Gesamtschule wird empfohlen. Der Förderschwerpunkt Lernen wurde geprüft.""",
    "Brief": """Sehr geehrte Damen und Herren,
vielen Dank für Ihr Schreiben. Hiermit kündige ich den Vertrag fristgerecht zum nächstmöglichen Zeitpunkt.
Bitte senden Sie mir eine schriftliche Bestätigung. Die Rechnung über 145,90 Euro wurde bezahlt.
Artikel 4711, Menge 3, Einzelpreis 12,50 EUR, Gesamt 37,50 EUR, Rechnungsnummer 2021-0045
Gemäß Paragraph 5 Absatz 2 der Satzung. Laut Bundesgesetzblatt und Sozialgesetzbuch gilt die Frist.
Mit freundlichen Grüßen""",
    "OCR": """Seite 2
Heilpädagogische Frühförde-
rung
Die Mutter gibt an, dass Wut-
anfälle auftreten.
Soziale Kompetenz Spiel
Verhalten Beobachtung
Interaktion Eltern Kind
Grobmotorik Hüpfen Balancieren
Feinmotorik Malen Schneiden
Sprache Wortschatz Grammatik
Selbstständigkeit Anziehen Essen
Wahrnehmung Hören Sehen Tasten
Ressourcen Humor Kreativität""",
}

# Erst nach den Regeln geschrieben (unabhängige Gegenprobe): bitte nicht die Regeln daran anpassen
FRESH = {
    "Kita": """Entwicklungsgespräch in der Kita
Das Kind besucht die Bärengruppe und kommt morgens gern. Beim Mittagessen probiert es Gemüse und Reis.
Lieblingsspiele: Verstecken, Memory, Puzzle, Kaufladen
Im Morgenkreis singt es mit und kennt viele Lieder. Turnen am Donnerstag 45 Minuten.
Ansprechpartner: Siehe Aushang im Eingangsbereich
Absprachen: Mehr Bewegung, weniger Bildschirmzeit, feste Schlafenszeiten""",
    "Physio": """Befundbericht Physiotherapie
Diagnose: Chronische Lumbalgie, Zustand nach Bandscheibenvorfall L4/L5
Beweglichkeit der Lendenwirbelsäule eingeschränkt, Finger-Boden-Abstand 25 cm. Lasègue negativ.
Muskulatur: Rückenstrecker verspannt, Bauchmuskulatur abgeschwächt
Maßnahmen: Manuelle Therapie, Krankengymnastik, Wärmepackung, Eigenübungen
Verlauf: Schmerzreduktion von 7 auf 3. Empfehlung: Folgeverordnung und Rückenschule""",
    "Versicherung": """Schadenmeldung Haftpflichtversicherung
Schadenart: Leitungswasser Glasbruch Diebstahl
Schadenhöhe: Etwa 850 Euro. Beschreibung: Waschmaschine ausgelaufen, Parkett beschädigt
Versicherungsnehmer: Bitte vollständig ausfüllen
ERKLÄRUNG ZUR SCHWEIGEPFLICHT
Ich entbinde die behandelnden Ärzte von der Schweigepflicht. Zutreffendes bitte ankreuzen.
Die Bearbeitung dauert etwa 14 Tage. Belege, Fotos und Rechnungen bitte beifügen.""",
    "Protokoll": """Protokoll der Teamsitzung
Tagesordnung: Begrüßung, Urlaubsplanung, Fortbildung, Verschiedenes
Die Kollegin aus der Verwaltung stellt den neuen Dienstplan vor. Herr Direktor lässt sich entschuldigen.
Beschluss: Die Anschaffung von zwei Laptops wird genehmigt. Einstimmig angenommen.
Nächster Termin: Mittwoch 14 Uhr im großen Besprechungsraum. Kaffee und Kuchen sind vorhanden.""",
    "Neuropsychologie": """Neuropsychologische Untersuchung
Eingesetzte Verfahren: Zahlenspanne, Wortliste, Turm von Hanoi, Stroop-Test, Trail Making Test
Alertness und geteilte Aufmerksamkeit unterdurchschnittlich. Exekutivfunktionen leicht beeinträchtigt.
Gedächtnis: Verzögerter Abruf Prozentrang 16, Wiedererkennen Prozentrang 50
Affektiv niedergedrückt, Schwingungsfähigkeit erhalten. Keine Aggravation. Beurteilung: Leichte kognitive Störung""",
}


def _active(text, **k):
    return [f.text for f in detect.unique_terms(detect.detect(text, **k)) if f.sure]


@pytest.mark.parametrize("name,limit", [("Arztbrief", 0), ("Ergotherapie", 0), ("Formular", 0), ("Schule", 0),
                                        ("Brief", 0), ("OCR", 0)])
def test_ordinary_text_is_not_redacted(name, limit):
    assert len(_active(TEXTS[name])) <= limit, _active(TEXTS[name])


@pytest.mark.parametrize("name,limit", [("Kita", 0), ("Physio", 0), ("Versicherung", 0), ("Protokoll", 0),
                                        ("Neuropsychologie", 0)])
def test_fresh_text_is_not_redacted(name, limit):
    assert len(_active(FRESH[name])) <= limit, _active(FRESH[name])


NAMES = [("Herr Klein berichtet.", "Klein"), ("Frau Lang kam.", "Lang"), ("Herr Koch und Frau Schäfer", "Koch"),
         ("Herr Kaiser rief an.", "Kaiser"), ("Name: Brenner, Lukas", "Brenner, Lukas"), ("Name: Brenner", "Brenner"),
         ("Name: Yıldız, Ayşe", "Yıldız, Ayşe"), ("Patient: Thi Nguyen", "Thi Nguyen"),
         ("Frau Oguz-Demir kam", "Oguz-Demir"), ("Frau Dr. Sommer", "Sommer"), ("Name: LUKAS BRENNER", "LUKAS BRENNER"),
         ("Die Mutter, Sabine Winter, ist Lehrerin.", "Sabine Winter"), ("Herr Wolf\nFrau Stein", "Wolf"),
         ("Herr Wolf\nFrau Stein", "Stein"), ("Lukas spielt gern.", "Lukas"),
         ("Frau Dr. Dvořák hat behandelt.", "Dvořák"), ("Herr Şahin rief an.", "Şahin")]


@pytest.mark.parametrize("text,name", NAMES)
def test_real_names_stay_active(text, name):
    assert name in _active(text)
    assert name in _active(text, scans=[(0, len(text))])  # auch auf Scans


@pytest.mark.parametrize("name", "Fröhlich Ehrlich Selig Heilig Kurz Lustig Traurig Laut Still Montag König Lehrer".split())
def test_surnames_that_are_ordinary_words(name):
    for text in (f"Herr {name} kam zum Termin.", f"Frau Dr. {name} hat behandelt."):
        assert name in _active(text), text
    assert name in [f.text for f in detect.detect(f"Name: {name}")]  # mindestens als Vorschlag


def test_without_word_classes_nothing_is_uncertain():
    """Fehlt die Wortart-Erkennung, bleibt alles aktiv – lieber zu viel als zu wenig geschwärzt."""
    with detect._load_nlp().select_pipes(disable=["tagger"]):
        found = detect.detect(TEXTS["Ergotherapie"] + "\nHerr Klein kam mit Lukas Brenner aus Freiburg.")
    assert found and all(f.sure for f in found)


def test_line_break_after_salutation():
    assert _active("Der Bericht betrifft Herrn Lukas\nBrenner aus Freiburg.")[-1] == "Lukas Brenner"


def test_uncertain_never_hides_certain():
    """Ein Vorschlag, der einen sicheren Treffer umschließt, darf ihn nicht verdrängen."""
    F = detect.Finding
    terms = {f.text: f.sure for f in detect.unique_terms([F("A", "ORT", 0, 1, False), F("A", "ORT", 5, 6, True)])}
    assert terms == {"A": True}
    assert detect._confirm([F("Lukas Brenner", "PERSON", 0, 13), F("Brenner", "PERSON", 20, 27, False)])[1].sure


def test_surname_does_not_black_out_ordinary_word(tmp_path):
    """„Herr Lang“ darf „nicht lang“ nicht schwärzen – „LANG“ und eigene Begriffe schon."""
    text = "Herr Lang kam. Es dauerte nicht lang. Name: LANG. Eine lange Pause."
    d = fitz.open()
    d.new_page().insert_text((50, 72), text, fontsize=11)
    src, out = str(tmp_path / "l.pdf"), str(tmp_path / "o.pdf")
    d.save(src)
    doc = engine.load(src)
    cased = detect.cased_terms({"Lang": "PERSON", "eigen": "MANUELL"})
    assert cased == {"Lang"}
    assert len(doc.boxes(["Lang"], cased)) == 2 and len(doc.boxes(["Lang"])) == 3
    doc.redact(out, ["Lang"], cased=cased)
    with fitz.open(out) as o:
        rest = o[0].get_text()
    assert "nicht lang" in rest and "Lang" not in rest and "LANG" not in rest
    assert engine.verify(out, ["Lang"], cased) == [] and engine.verify(out, ["Lang"])
    import docx
    w = docx.Document()
    w.add_paragraph(text)
    w.save(tmp_path / "l.docx")
    docx_redact.redact(str(tmp_path / "l.docx"), str(tmp_path / "o.docx"), ["Lang"], cased=cased)
    rest = docx_redact.extract_text(str(tmp_path / "o.docx"))
    assert "nicht lang" in rest and "LANG" not in rest


def _noisy(path, text, seed=1):
    """Scan auf vergilbtem Papier mit Farbrauschen und schlechter Auflösung."""
    d = fitz.open()
    p = d.new_page(width=595, height=842)
    p.insert_textbox(fitz.Rect(50, 50, 545, 800), text, fontsize=11)
    px = p.get_pixmap(dpi=130)
    a = np.frombuffer(px.samples, np.uint8).reshape(px.height, px.stride)[:, :px.width * 3]
    a = a.reshape(px.height, px.width, 3).astype(float)
    a = (a * .6 + np.roll(a, 1, 1) * .4) * np.array([1, .95, .85])
    a += np.random.default_rng(seed).normal(0, 14, a.shape)
    o = fitz.open()
    q = o.new_page(width=595, height=842)
    q.insert_image(q.rect, pixmap=fitz.Pixmap(fitz.csRGB, px.width, px.height,
                                              np.clip(a, 0, 255).astype(np.uint8).tobytes(), 0))
    o.save(path)
    return str(path)


@needs_ocr
def test_noisy_yellow_scan(tmp_path):
    """Farbrauschen ist keine blaue Schrift: keine Fantasiewörter, echte Namen werden trotzdem gefunden."""
    src = _noisy(tmp_path / "n.pdf", TEXTS["Ergotherapie"] + "\nHerr Lukas Brenner wohnt in Freiburg.")
    with fitz.open(src) as d:
        assert ocr.colored_mask(ocr._render_rgb(d[0], 150)).mean() < 0.001
    an = pdf.analyze(src, parallel=False)
    on = _active(an.text, scans=an.scan_spans())
    assert "Lukas Brenner" in on and "Freiburg" in on
    assert len(on) <= 4, on


# ------------------------------------------------------------------ Fachberichte (nach dem Wörterbuch geschrieben)
# Je Bericht: Text und die Angaben, die geschwärzt werden müssen. Bitte das Wörterbuch nicht an diese Texte anpassen.
REPORTS = {
    "Schulbericht": ("""Bericht der Schule zur Vorstellung in der Ambulanz
Schüler: Jonas Hartwig, Klasse 4b, Uhlandschule
Jonas arbeitet im Mathematikunterricht langsam. Im Lesen erreicht er das Klassenziel nicht, das Kopfrechnen fällt schwer.
Beim Abschreiben von der Tafel lässt er Buchstaben aus. Seine Mappe ist unordentlich, Material fehlt oft.
In der Pause spielt er Fußball. Konflikte mit Mitschülern löst er selten allein.
Bisherige Hilfen: Lerntandem, Leseförderkurs, Konzentrationsinsel, Kopfhörer, Timer
Die Klassenlehrerin Frau Petersen steht für Rückfragen zur Verfügung.""", ["Jonas Hartwig", "Petersen"]),
    "Neuropsychologie": ("""Neuropsychologischer Befund
Patientin: Miriam Oswald, geboren am 04.05.2011
Untersucht wurden Intelligenz, Gedächtnis, Aufmerksamkeit und visuell-konstruktive Leistungen.
WISC-V: Fluides Schlussfolgern 102, Visuell-Räumlich 95. VLMT: Lernleistung Prozentrang 25, Interferenzliste 5.
TAP: Geteilte Aufmerksamkeit T 38, Reaktionswechsel T 41, Arbeitstempo reduziert. d2-R: Konzentrationsleistung 82.
Miriam zeigte sich kooperativ, Ermüdung nach 40 Minuten. Linksseitige Extinktion fand sich nicht.
Interpretation: Teilleistungsschwäche im Bereich der Inhibition. Komorbide Zwangssymptome sind möglich.
Dr. Konrad Ziegler, Neuropsychologe""", ["Miriam Oswald", "04.05.2011", "Konrad Ziegler"]),
    "Klinikbrief": ("""Sehr geehrter Herr Kollege Baumgart,
wir berichten über Herrn Tarek Mansour, der sich vom 02.03.2022 bis 09.03.2022 in stationärer Behandlung befand.
Diagnosen: Paroxysmales Vorhofflimmern, Arterielle Hypertonie, Hyperurikämie, Nikotinabusus
Therapie: Elektrische Kardioversion, Frequenzkontrolle, Rhythmisierung mit Amiodaron
Entlassungsmedikation: Eliquis 5 mg, Beloc zok 47,5 mg, Allopurinol 100 mg, Torasemid 5 mg
Auskultation: Vesikuläres Atemgeräusch, keine Rasselgeräusche. Extremitäten: Keine Ödeme, Fußpulse tastbar.
Procedere: Langzeit-EKG in 6 Wochen, Kontrolle der Nierenwerte beim Hausarzt Dr. Seidel.""",
                    ["Tarek Mansour", "02.03.2022", "Seidel"]),
    "Ergotherapie": ("""Ergotherapeutischer Abschlussbericht
Name: Emil Rademacher
Emil kam mit Schwierigkeiten beim Malen, Kneten und Ausschneiden. Eltern berichten von Stolpern und Umstoßen von Gläsern.
Befunderhebung: Postrotatorischer Nystagmus verkürzt, Diadochokinese dysrhythmisch, Einbeinstand 3 Sekunden
Angebote: Kletterparcours, Schwungtuch, Bällebad, Linsenkiste, Webrahmen, Holzarbeiten, Marionetten
Erreicht: Scherenschnitt entlang gerader Linien, Schleife, Knopf und Druckknopf. Emil traut sich mehr zu.
Offen: Schreibdruck, Zeilentreue, Ausdauer. Mutter Sandra Rademacher wünscht eine Fortsetzung.""",
                     ["Emil Rademacher", "Sandra Rademacher"]),
    "Jugendamt": ("""Stellungnahme zum Antrag auf Eingliederungshilfe nach Paragraph 35a
Kind: Leonie Falkenberg, wohnhaft Gartenweg 7, 72070 Tübingen
Teilhabebeeinträchtigung in den Lebensbereichen Familie, Freizeit und Schule liegt vor.
Vorgeschlagen werden Schulassistenz, Autismustherapie und Entlastung durch den Familienunterstützenden Dienst.
Leonie meidet Menschenmengen, Geräusche und Veränderungen. Rituale geben ihr Sicherheit.
Skalierung: CGAS 48, Belastung der Eltern hoch. Wiederholungsbegutachtung in zwölf Monaten.""",
                  ["Leonie Falkenberg", "Gartenweg 7", "72070 Tübingen"]),
}


@pytest.mark.parametrize("name", REPORTS)
def test_report_keeps_personal_data(name):
    text, must = REPORTS[name]
    on = " | ".join(_active(text))
    assert all(m in on for m in must), on


def test_dictionary_does_not_hide_people():
    """Auch wer wie ein Fachbegriff heißt, wird nach einer Anrede oder mit Vornamen geschwärzt."""
    from schwarzwerk import fachwoerter
    assert "Vojta" in _active("Frau Vojta rief an.") and "Herz" in _active("Herr Herz kam.")
    assert any("Romberg" in t for t in _active("Die Patientin Clara Romberg wohnt in Kassel."))
    assert not detect.detect("Der Heidelberger Rechentest und der Turm von London wurden durchgeführt.")
    assert "Heidelberg" in _active("Familie Wagner wohnt in Heidelberg.")
    names = ("Müller Schmidt Schneider Fischer Weber Meyer Wagner Becker Schulz Hoffmann Koch Bauer Richter Klein Wolf "
             "Schröder Neumann Schwarz Zimmermann Braun Krüger Hofmann Hartmann Lange Schmitt Werner Krause Meier Lehmann "
             "Schmid Schulze Maier Köhler Herrmann König Walter Mayer Huber Kaiser Fuchs Peters Lang Scholz Möller Weiß "
             "Jung Hahn Schubert Vogel Friedrich Keller Günther Frank Berger Winkler Roth Beck Lorenz Baumann Franke "
             "Albrecht Schuster Simon Ludwig Böhm Winter Kraus Martin Schumacher Krämer Vogt Stein Jäger Otto Sommer Groß "
             "Seidel Heinrich Brandt Haas Schreiber Graf Schulte Dietrich Ziegler Kuhn Kühn Pohl Engel Horn Busch Bergmann "
             "Thomas Voigt Sauer Arnold Wolff Pfeiffer Leon Paul Jonas Finn Noah Elias Luis Felix Lukas Max Emma Mia Hannah "
             "Sofia Anna Lea Lina Marie Lena Emilia Leonie Amelie Melanie Stefanie Mathis Curtis Yılmaz Kaya Demir Hassan "
             "Ali Nowak Kowalski Ivanov Nguyen Tran Silva Garcia Rossi Popović").split()
    assert [n for n in names if fachwoerter.is_term(n)] == []


# ------------------------------------------------------------------ allein stehende Teile erkannter Namen
def _redacted(tmp_path, text, kind):
    """Text als PDF oder Word (jede Zeile ein Absatz) schwärzen und den Rest zurückgeben."""
    src, out = str(tmp_path / f"a.{kind}"), str(tmp_path / f"b.{kind}")
    if kind == "pdf":
        d = fitz.open()
        d.new_page().insert_textbox(fitz.Rect(40, 40, 560, 800), text, fontsize=9)
        d.save(src)
    else:
        import docx
        d = docx.Document()
        for line in text.split("\n"):
            d.add_paragraph(line)
        d.save(src)
    doc = engine.load(src)
    on = {f.text: f.category for f in detect.unique_terms(detect.detect(doc.text)) if f.sure}
    doc.redact(out, list(on), cased=detect.cased_terms(on))
    assert engine.verify(out, list(on), detect.cased_terms(on)) == []
    if kind == "docx":
        return docx_redact.extract_text(out)
    with fitz.open(out) as o:
        return "\n".join(p.get_text() for p in o)


PEOPLE = {"Schulbericht": ["Jonas", "Hartwig", "Petersen"], "Neuropsychologie": ["Miriam", "Oswald", "Ziegler"],
          "Klinikbrief": ["Tarek", "Mansour", "Seidel", "Baumgart"], "Ergotherapie": ["Emil", "Rademacher", "Sandra"],
          "Jugendamt": ["Leonie", "Falkenberg"]}


@pytest.mark.parametrize("kind", ["pdf", "docx"])
@pytest.mark.parametrize("name", PEOPLE)
def test_no_part_of_a_name_stays_readable(tmp_path, name, kind):
    rest = _redacted(tmp_path, REPORTS[name][0], kind)
    assert [n for n in PEOPLE[name] if n in rest] == [], rest


@pytest.mark.parametrize("kind", ["pdf", "docx"])
def test_genitive_caps_and_comma(tmp_path, kind):
    rest = _redacted(tmp_path, "Name: Oswald, Miriam\nMiriams Mutter kam. Miriam's Vater auch. Oswalds Bericht liegt "
                               "vor.\nMIRIAM lacht. Die Miriam spielt gern.\nJonas Klein\nJonas malt.", kind)
    assert not any(n in rest for n in ("Miriam", "MIRIAM", "Oswald", "Jonas")), rest


@pytest.mark.parametrize("kind", ["pdf", "docx"])
def test_ordinary_words_stay_readable(tmp_path, kind):
    """Der Nachname ist auch ein normales Wort: dieses bleibt stehen, der Vorname verschwindet überall."""
    rest = _redacted(tmp_path, "Mia Sommer kam. Im Sommer war sie krank. Mia lacht.\n"
                               "Lukas Koch besucht die Kochgruppe. Der Koch war da. Lukas half.", kind)
    assert "Im Sommer war" in rest and "Kochgruppe" in rest and "Der Koch war" in rest
    assert "Mia" not in rest and "Lukas" not in rest
    f = {x.text: x.sure for x in detect.detect("Mia Sommer kam. Im Sommer war sie krank.")}
    assert f["Sommer"] is False and f["Mia Sommer"] is True   # wird als unsicher gezeigt


# Später geschriebene Berichte: Text und Namen, von denen nichts lesbar bleiben darf
LATER = {
    "Kita": ("""Entwicklungsbericht der Kindertagesstätte
Kind: Frieda Lindner
Frieda besucht seit August die Igelgruppe. Mit ihrer Freundin Nele baut sie gern Höhlen.
Friedas Wortschatz wächst. Beim Anziehen braucht die kleine Frieda noch Hilfe.
Gespräch mit Herrn Lindner und Frau Lindner-Voss am 14.03.2023. Lindners wünschen eine Ergotherapie.
Die Linde im Garten ist ihr Lieblingsplatz.
Erzieherin Beate Roth
Rote Farben mag Frieda besonders. Beate begleitet sie beim Turnen.""",
        ["Frieda", "Lindner", "Nele", "Beate", "Roth"]),
    "Psychotherapie": ("""Bericht an den Gutachter
Patient: Winter, David
David leidet seit dem Winter 2021 unter Schlafproblemen und Grübeln.
Davids Vater, Herr Holger Winter, arbeitet im Schichtdienst. Die Mutter Aylin Winter-Demir ist Köchin.
Aylin beschreibt ihren Sohn als still. Holger sei streng.
Ziel ist der Aufbau positiver Aktivitäten. David führt ein Stimmungstagebuch.
Dipl.-Psych. Ute Bergmann
Bergmann, Praxis für Kinder und Jugendliche""",
        ["David", "Holger", "Aylin", "Demir", "Ute", "Bergmann"]),
}


@pytest.mark.parametrize("kind", ["pdf", "docx"])
@pytest.mark.parametrize("name", LATER)
def test_later_reports(tmp_path, name, kind):
    text, names = LATER[name]
    rest = _redacted(tmp_path, text, kind)
    assert [n for n in names if n in rest] == [], rest
    for ordinary in ("Die Linde im Garten", "Rote Farben", "seit dem Winter 2021", "Stimmungstagebuch"):
        assert ordinary not in text or ordinary in rest
