"""Fachwörterbuch für schulische, psychologische und medizinische Berichte.

Das Sprachmodell hält Fachwörter oft für Namen oder Orte. Was hier steht, wird nicht vorgeschlagen – es sei denn, es
steht nach einer Anrede („Frau Leber“) oder neben einem echten Namen. Neue Wörter einfach in die passende Liste
schreiben. Bitte keine gebräuchlichen Vor- oder Nachnamen eintragen; dafür gibt es NAMESAKES.
"""
import re

_SCHULE = """
Förderschwerpunkt Förderbedarf Förderplan Förderort Förderschule Grundschule Gesamtschule Hauptschule Realschule
Gymnasium Oberschule Berufskolleg Schulbegleitung Schulbegleiter Integrationshilfe Inklusion Regelschule
Nachteilsausgleich Klassenkonferenz Klassenarbeit Klassenlehrerin Klassenstufe Schuljahr Halbjahr Zeugnis Versetzung
Jahrgangsstufe Lernentwicklungsbericht Lernzielkontrolle Lernstand Leseverständnis Leseflüssigkeit
Lesegeschwindigkeit Rechtschreibung Rechtschreibleistung Zahlenraum Zehnerübergang Einmaleins Grundrechenarten
Addition Subtraktion Multiplikation Division Textaufgaben Geometrie Sachkunde Sachunterricht Mathematik Deutsch
Englisch Erdkunde Biologie Physik Chemie Geschichte Religion Ethik Textilgestaltung Musik Schwimmunterricht
Arbeitsverhalten Sozialverhalten Mitarbeit Hausaufgaben Pausenhof Pausenaufsicht Offener Ganztag Hort Lerngruppe
Kleingruppe Einzelförderung Wochenplan Freiarbeit Stuhlkreis Morgenkreis Tokensystem Verstärkerplan Schulpsychologie
Schulsozialarbeit Schulamt Schulleitung Elternabend Elternsprechtag Einschulung Rückstellung Vorschule Kindergarten
Kindertagesstätte Anlauttabelle Lautgebärden Silbentrennung Legasthenie Dyskalkulie Arbeitstempo Heftführung
Schriftbild Lineatur Feinmotorik Sonderpädagogik Sonderpädagoge AO-SF Klassenleitung Klassenlehrer Fachlehrer
Lehrkraft Lehrkräfte Schüler Schülerin Unterricht Unterrichtsfach Lernverhalten Lernschwierigkeiten Lernbehinderung
Lernausgangslage Leistungsstand Leistungsbewertung Schulhalbjahr Schulkonferenz Schulbesuch Schulform
Schulformwechsel Schullaufbahn Schulverweigerung Schulangst Schulreife Schulfähigkeit Schuleingangsphase
Schuleingangsuntersuchung Schulbericht Schulzeugnis Zeugniskonferenz Bemerkungen Fehlzeiten Fehlstunden Zeitzuschlag
Arbeitsblätter Arbeitsblatt Arbeitsheft Schreibheft Schreiblernheft Druckschrift Schreibschrift Grundschrift
Abschreiben Diktat Aufsatz Lesetext Lesetexte Kopfrechnen Rechnen Mengenverständnis Zahlbegriff Zahlverständnis
Stellenwert Stellenwertsystem Bruchrechnung Hauptfächer Nebenfächer Naturwissenschaften Gesellschaftslehre
Hauswirtschaft Technik Informatik Latein Französisch Spanisch Türkisch Gruppenarbeit Partnerarbeit Einzelarbeit
Stillarbeit Unterrichtsgespräch Unterrichtsstörungen Klassenverband Klassenraum Sitzordnung Sitzplatz Pausen
Pausensituation Pausenregelung Betreuung Ganztagsschule Ganztagsbetreuung Förderkurs Förderunterricht
Förderempfehlung Förderziele Förderangebot Förderstunden Zieldifferent Zielgleich Zieldifferente Zielgleiche
Unterrichtung Kompetenzbereiche Kompetenzbereich Abitur Berufsschule Realschulabschluss Hauptschulabschluss
Schulabschluss Praktikum Schulpraktikum Vorschulkind Vorschulkinder Kita Krippe Kitagruppe Erzieherin Erzieher
Sonderpädagogin Schulpsychologe Schulpsychologin Schulsozialarbeiter Arbeitsgemeinschaft Schach Chor Klassenfahrt
Wandertag Bundesjugendspiele Entwicklungsgespräch Bärengruppe Lieblingsspiele Bildungsplan Bildungsbereiche
Integrationskraft Integrationsplatz Schulwechsel Probeunterricht Lernbereich Lernbereiche
"""

_PSYCH = """
Aufmerksamkeit Aufmerksamkeitsspanne Konzentration Impulsivität Hyperaktivität Ablenkbarkeit Autismus
Autismus-Spektrum-Störung Asperger-Syndrom Mutismus Enuresis Enkopresis Trichotillomanie Anorexie Bulimie Adipositas
Depression Dysthymia Dysthymie Manie Hypomanie Angststörung Panikstörung Agoraphobie Phobie Zwangsstörung
Zwangsgedanken Belastungsstörung Anpassungsstörung Bindungsstörung Persönlichkeitsstörung Borderline Schizophrenie
Psychose Halluzinationen Dissoziation Suizidalität Selbstverletzung Affekt Affektlabilität Affektregulation Antrieb
Psychomotorik Bewusstsein Orientierung Auffassung Gedankengang Ich-Störungen Krankheitseinsicht Intelligenz
Intelligenzquotient Gesamt-IQ Gesamtwert Indexwert Prozentrang Prozentränge T-Wert Standardwert Skalenwert
Konfidenzintervall Vertrauensintervall Normbereich Normstichprobe Sprachverständnis Wahrnehmungsgebundenes
Arbeitsgedächtnis Verarbeitungsgeschwindigkeit Matrizentest Mosaiktest Wortschatz Zahlensymboltest Symbolsuche
Bilderkonzepte Figurenwaage Zahlennachsprechen Gemeinsamkeitenfinden WISC-V WISC-IV WPPSI WAIS-IV K-ABC KABC-II
SON-R IDS-2 CFT CBCL TRF YSR DISYPS-III FBB-ADHS Conners-Skalen KITAP TAP BDI-II DIKJ PHOKI SDQ ADOS-2 ADI-R FSK SRS
Stroop-Test Rey-Figur Exekutivfunktionen Handlungsplanung Inhibition Alertness Flexibilität Vigilanz Exploration
Anamnese Fremdanamnese Eigenanamnese Verhaltensbeobachtung Projektive Satzergänzungstest Familie-in-Tieren
Sceno-Test Verhaltenstherapie Psychotherapie Psychoedukation Spieltherapie Elterntraining Tagesklinik Triangulierung
Komorbidität Remission Resilienz Selbstwert Selbstwirksamkeit Frustrationstoleranz Perseveration Stereotypien
Theory-of-Mind Achse Globalbeurteilung Multiaxiale Klassifikation Emotional Emotionale Soziale Internalisierende
Externalisierende Störungen Störung Trennungsangst Prüfungsangst Leistungsangst Versagensängste Verlustängste
Zwangshandlungen Tics Ticstörung Tourette-Syndrom Aufmerksamkeitsdefizit Hyperkinetische ADHS ADS Autismusspektrum
Asperger Selektiver Selektive Traumatisierung Trauma Traumafolgestörung Flashbacks Vermeidungsverhalten Rückzug
Rückzugsverhalten Aggressivität Aggressionen Wutausbrüche Reizbarkeit Schlafstörungen Einschlafstörungen
Durchschlafstörungen Albträume Appetit Essverhalten Essstörung Tagesstruktur Psychostatus Stimmung Stimmungslage
Stimmungsschwankungen Antriebsminderung Blickkontakt Kontaktaufnahme Kontaktverhalten Interaktionsverhalten
Spielverhalten Lernanamnese Familienanamnese Sozialanamnese Entwicklungsanamnese Schwangerschaftsanamnese
Schulanamnese Stanine Rohwert Rohwerte Wertpunkte Skala Skalen Subtest Subtests Untertest Untertests Testergebnisse
Testbatterie Testverfahren Testdiagnostik Testsituation Testprofil Leistungsprofil Leistungsdiagnostik
Persönlichkeitsdiagnostik Diagnostik Verfahren Fragebogen Elternfragebogen Lehrerfragebogen Selbstbeurteilung
Fremdbeurteilung Selbsturteil Fremdurteil Elternurteil Lehrerurteil Cut-off Normwert Normwerte Mittelwert
Standardabweichung Gesamtskala Indices Index Gemeinsamkeiten Matrizen Zahlenspanne Zahlenfolgen Wortliste
Wortflüssigkeit Merkspanne Kurzzeitgedächtnis Langzeitgedächtnis Merkfähigkeit Daueraufmerksamkeit Reaktionszeit
Reaktionszeiten Auslassungen Fehlerzahl Impulskontrolle Emotionsregulation Selbstregulation Selbstbild Selbstkonzept
Selbstständigkeit Selbstvertrauen Selbstbewusstsein Mentalisierung Kognition Kognitive Affektiv Affektive
Schwingungsfähigkeit Aggravation Simulation Beurteilung Verlauf Behandlungsverlauf Behandlungsplan Einzeltherapie
Familientherapie Gruppentherapie Kunsttherapie Musiktherapie Reittherapie Traumatherapie Systemische
Tiefenpsychologisch Psychoanalyse Krisenintervention Kriseninterventionen Achtsamkeit Entspannungsverfahren
Muskelentspannung Expositionstraining Kompetenztraining Gruppentraining Bezugsperson Bezugspersonen Bezugstherapeut
Disharmonie Erziehungsstil Erziehungsberatung Jugendhilfe Hilfeplan Hilfeplangespräch Kochgruppe Wiedererkennen
Abruf Delir Demenz Alzheimer-Demenz Parkinson-Syndrom Korsakow-Syndrom Burnout Schmerzstörung Somatisierung
Somatisierungsstörung Konversionsstörung ICD-10 ICD-11 DSM-5 WISC WAIS WMS MMST DemTect MoCA PHQ-9 GAD-7 SCL-90 BSI
MMPI FPI SKID ELFRA SETK HAWIK HAWIK-IV HAWIVA BUEGA ZAREKI-R HSP SLRT-II ELFE WRT DERET Movement ABC-2 FEW-2 FEW-3
DTVP-3 M-ABC-2 LOS KF-18 ET-6-6 BAYLEY SPM FRAKIS VBV SCAS DISYPS DISYPS-II FBB-SSV SBB-ADHS SBB AFS PFK CAARS
TROG-D PDSS AWST-R HSET MAKRO-KJ PLAKSS IDIS SI-Beobachtungen SEED WET BISC
"""

_MEDIZIN = """
Diagnose Befund Epikrise Therapie Prognose Prozedere Medikation Dosierung Methylphenidat Atomoxetin Lisdexamfetamin
Guanfacin Melatonin Risperidon Aripiprazol Fluoxetin Sertralin Escitalopram Citalopram Mirtazapin Quetiapin
Olanzapin Pipamperon Promethazin Lorazepam Valproat Levetiracetam Lamotrigin Ibuprofen Paracetamol Metamizol
Pantoprazol Ramipril Metoprolol Bisoprolol Amlodipin Torasemid Simvastatin Metformin Insulin Levothyroxin
Prednisolon Salbutamol Amoxicillin Cefuroxim Ritalin Medikinet Concerta Elvanse Strattera Tavor Abilify Hypertonie
Hypotonie Diabetes Mellitus Asthma Epilepsie Absence Migräne Neurodermitis Skoliose Hüftdysplasie Cerebralparese
Spastik Ataxie Dyspraxie Dysarthrie Aphasie Hemiparese Lumbalgie Bandscheibenvorfall Arthrose Osteoporose Fraktur
Appendektomie Tonsillektomie Adenotomie Paukenröhrchen Otitis Media Tinnitus Strabismus Amblyopie Visus Audiogramm
Elektroenzephalogramm EEG EKG MRT Sonographie Echokardiographie Röntgen Labor Blutbild Hämoglobin Leukozyten
Thrombozyten Kreatinin Ferritin TSH Herzfrequenz Blutdruck Perzentile Kopfumfang Körpergewicht Körpergröße Sectio
Spontangeburt Frühgeburt Schwangerschaftswoche Gestationsalter Reflexe Muskeltonus Koordination Hirnnerven Pupillen
Lichtreaktion Meningismus Abdomen Lunge Schilddrüse Lymphknoten Allergien Impfstatus Laktoseintoleranz
Nahrungsmittelallergie Ergotherapie Logopädie Physiotherapie Frühförderung Heilpädagogik Sensorische Integration
Sensomotorik Graphomotorik Stifthaltung Auge-Hand-Koordination Visuomotorik Händigkeit Körperschema Gleichgewicht
Tiefenwahrnehmung Propriozeption Vestibulär Taktil Kinästhetisch Marburger-Konzentrationstraining Attentioner
Hypotonus Tonusregulation Mundmotorik Artikulation Sigmatismus Schetismus Kappazismus Dysgrammatismus Stottern
Wortfindung Phonologische Bewusstheit Schluckstörung Heilmittel Heilmittelverordnung Folgeverordnung Hausbesuch
Rehabilitation Pflegegrad Schwerbehindertenausweis Medizinischer Dienst Überweisung Arztbrief Hausarzt Kinderarzt
Sozialpädiatrisches Zentrum Knete Bohnenbad Hängematte Rollbrett Schaukel Trampolin Kletterwand Dexamfetamin
Methylphenidathydrochlorid Clonidin Clobazam Sultiam Oxcarbazepin Carbamazepin Topiramat Ethosuximid Gabapentin
Pregabalin Haloperidol Tiaprid Amisulprid Clozapin Paliperidon Venlafaxin Duloxetin Bupropion Amitriptylin Opipramol
Trimipramin Doxepin Diazepam Midazolam Zopiclon Zolpidem Lithium Diclofenac Naproxen Acetylsalicylsäure Aspirin
Tilidin Tramadol Oxycodon Fentanyl Morphin Novalgin Omeprazol Candesartan Valsartan Losartan Enalapril Lisinopril
Hydrochlorothiazid Furosemid Spironolacton Atorvastatin Rosuvastatin Apixaban Rivaroxaban Edoxaban Marcumar
Phenprocoumon Clopidogrel Heparin Sitagliptin Empagliflozin Dapagliflozin Semaglutid Euthyrox L-Thyroxin Cortison
Hydrocortison Budesonid Formoterol Montelukast Cetirizin Loratadin Desloratadin Penicillin Ciprofloxacin
Clarithromycin Azithromycin Doxycyclin Cotrimoxazol Nitrofurantoin Folsäure Eisen Vitamin Magnesium Kalium Natrium
Calcium Movicol Macrogol Circadin Slenyto Equasym Kinecteen Intuniv Agakalin Elontril Cipralex Zoloft Risperdal
Seroquel Zyprexa Dipiperon Atosil Truxal Chlorprothixen Melperon Orfiril Keppra Ospolot Retard Tablette Tabletten
Kapsel Kapseln Tropfen Salbe Bedarfsmedikation Dauermedikation Unverträglichkeiten Nebenwirkungen Zustand
Nebendiagnose Nebendiagnosen Hauptdiagnose Verdachtsdiagnose Differentialdiagnose Vorerkrankungen Voroperationen
Vorbefunde Befundbericht Entlassungsbrief Entlassungsbericht Verlaufsbericht Therapiebericht Allgemeinzustand
Ernährungszustand Allgemeinbefund Untersuchungsbefund Lokalbefund Neurologie Kardiologie Orthopädie Pädiatrie
Radiologie Psychiatrie Chirurgie Dermatologie Urologie Gynäkologie Onkologie Pneumologie Gastroenterologie
Endokrinologie Rheumatologie Augenheilkunde Kardiomyopathie Herzinsuffizienz Vorhofflimmern Herzrhythmusstörungen
Koronare Herzkrankheit Myokardinfarkt Schlaganfall Hirninfarkt Pneumonie Bronchitis COPD Pulmo Cholezystolithiasis
Gastritis Refluxkrankheit Obstipation Diarrhoe Appendizitis Hernie Niereninsuffizienz Harnwegsinfekt Anämie
Hypothyreose Hyperthyreose Struma Gonarthrose Coxarthrose Meniskus Kreuzband Rotatorenmanschette Lendenwirbelsäule
Halswirbelsäule Brustwirbelsäule Wirbelsäule Schulter Ellenbogen Handgelenk Hüfte Kniegelenk Sprunggelenk
Rückenstrecker Bauchmuskulatur Muskulatur Beweglichkeit Schmerzen Schmerzreduktion Zyanose Ödeme Ikterus Dyspnoe
Vesikuläratmen Darmgeräusche Druckschmerz Sinusrhythmus Indifferenztyp Grundrhythmus Alpha Blutzucker Cholesterin
Triglyceride Transaminasen Bilirubin Harnstoff Harnsäure Elektrolyte Entzündungswerte Ultraschall
Computertomographie Magnetresonanztomographie Endoskopie Koloskopie Gastroskopie Laborwerte Impfungen Windpocken
Masern Mumps Röteln Keuchhusten Scharlach Fieberkrämpfe Krampfanfall Krampfanfälle Neugeborenengelbsucht
Kaiserschnitt Geburtsgewicht Meilensteine Krabbeln Sauberkeitsentwicklung Sprachentwicklung
Sprachentwicklungsstörung Sprachentwicklungsverzögerung Entwicklungsverzögerung Hypoton Hyperton Hypotone Tonus
Rumpfstabilität Haltungskontrolle Pinzettengriff Dreipunktgriff Bilateralintegration Bilaterale Kraftdosierung
Mittellinie Handdominanz Rechtshänder Linkshänder Grobmotorik Mundschluss Lippenschluss Zungenruhelage Zungenstoß
Schluckmuster Minimalpaare Metaphon Reimwörter Silbenklatschen Bildergeschichten Lautbildung Lautbestand
Lautdifferenzierung Artikulationsstörung Interdentalis Lateralis Stimmstörung Redefluss Redeflussstörung Mutistisch
Patholinguistische Leitsymptomatik Alltagstraining Alltagskompetenzen Schnürsenkel Reißverschluss Besteck
Therapieinhalte Therapieziele Therapiematerial Therapieverlauf Therapieknete Igelball Kirschkernkissen Steckbrett
Lego Playmobil Memory Puzzle Rasierschaum Fingerfarben Gewichtsdecke Sandsack Klettergerüst Balancieren Schaukeln
Eigenübungen Krankengymnastik Lymphdrainage Wärmepackung Fango Rückenschule Heimprogramm Hilfsmittel
Hilfsmittelversorgung Orthese Einlagen Rollstuhl Rollator Hörgerät Hörgeräte Brille Kostenzusage Kostenübernahme
Erstverordnung Verordnungsmenge Frequenz Therapieeinheit Therapieeinheiten Anschlussheilbehandlung
Arbeitsunfähigkeit Nachsorge Wiedervorstellung Procedere Finger-Boden-Abstand Finger-Nase-Versuch Knie-Hacke-Versuch
Pulsstatus
"""

_ALLGEMEIN = """
Bereich Bericht Beobachtung Beobachtungen Befunde Ergebnis Ergebnisse Empfehlung Empfehlungen Zusammenfassung
Material Alter Größe Gewicht Ressourcen Stärken Schwächen Ziele Ziel Maßnahmen Fortschritte Auffälligkeiten Punkte
Frage Fragestellung Hinweise Hinweis
"""

# Fachbegriffe, die auch Nachnamen sind: nur als unsicher anzeigen, nie stillschweigend verwerfen
NAMESAKES = {w.casefold() for w in (
    "Babinski Lasègue Lasegue Romberg Bobath Vojta Affolter Ayres Reynell Mottier Stroop Rey Osterrieth Conners Wechsler "
    "Asperger Apgar Herz Kunst Sport Wahn Milz Poltern Leber Frostig Kanner Piaget Montessori Castillo Morales").split()}

WORDS = {w.casefold() for w in (_SCHULE + _PSYCH + _MEDIZIN + _ALLGEMEIN).split()}

# Endungen, die nur Fachwörter haben (zusammengesetzte Wörter gibt es zu viele für eine Liste)
_ENDINGS = re.compile(
    r".{3,}(?:störung(?:en)?|therapie|syndrom|training|tests?|testung|screening|diagnostik|motorik|verhalten|förderung|"
    r"fähigkeit(?:en)?|fertigkeit(?:en)?|schwäche|bewusstheit|gedächtnis|wahrnehmung|fragebogen|entwicklung|verordnung|"
    r"behandlung|untersuchung|erkrankung(?:en)?|symptomatik|anamnese|insuffizienz|dysplasie|parese|plegie|ektomie|"
    r"skopie|graphie|gramm|pathie|algie|ämie|urie|itis|thymie|phobie|manie|phrenie|phenidat|azepam|azepin|idon|oxetin|"
    r"azol|sartan|olol|statin|cillin|mycin|floxacin|gliptin|gliflozin|profen)", re.IGNORECASE)

# Verfahren, die nach Orten heißen: Der Ort darin ist keine Adresse
_PROCEDURES = re.compile(
    r"\b(?:Turm von (?:London|Hanoi)|Tower of (?:London|Hanoi)|Wisconsin[ -]Card[ -]Sorting(?:[ -]Test)?|"
    r"(?:Marburger|Hamburger|Heidelberger|Salzburger|Würzburger|Bielefelder|Münchner|Münchener|Freiburger|Basler|Wiener|"
    r"Zürcher|Göttinger|Tübinger|Kölner|Berliner|Dortmunder|Osnabrücker|Bochumer|Weingartener|Mannheimer|Potsdamer|"
    r"Denver|Boston)[ -](?:[A-ZÄÖÜ][\w-]*[ -])?\w*"
    r"(?:training|trainings|test|tests|testbatterie|probe|screening|inventar|skala|skalen|fragebogen|verfahren|"
    r"leseprobe|liste|matrizen|modell|konzept|sprachtest|intelligenztest))\b", re.IGNORECASE)


def procedures(text: str) -> list[tuple[int, int]]:
    """Fundstellen von Testverfahren wie „Heidelberger Rechentest“."""
    return [m.span() for m in _PROCEDURES.finditer(text)]


def is_term(word: str) -> bool:
    """Ist das Wort sicher ein Fachwort? Bei „Müller-Therapie“ bleibt der unbekannte Teil verdächtig."""
    w = word.strip(".,:;-").casefold()
    if w in WORDS:
        return True
    parts = w.split("-")
    if len(parts) == 1:
        return _ENDINGS.fullmatch(w) is not None
    last = parts[-1]
    return ((last in WORDS or last == "test" or last in ("figur", "skala", "skalen", "syndrom") or
             _ENDINGS.fullmatch(last) is not None)
            and all(p in WORDS or p in NAMESAKES or len(p) <= 2 or _ENDINGS.fullmatch(p) for p in parts[:-1]))


def is_namesake(word: str) -> bool:
    return word.strip(".,:;-").casefold() in NAMESAKES
