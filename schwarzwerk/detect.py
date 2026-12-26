"""Erkennung personenbezogener Daten (Regex + optional lokales spaCy-Modell)."""
from __future__ import annotations

import importlib.util
import re
import threading
from dataclasses import dataclass, replace

from . import fachwoerter

CATEGORIES = {
    "PERSON": "Name",
    "ADRESSE": "Adresse",
    "ORT": "Ort",
    "TELEFON": "Telefon",
    "EMAIL": "E-Mail",
    "IBAN": "IBAN",
    "DATUM": "Datum",
    "STEUER": "Steuer-/Ausweis-Nr.",
    "URL": "Web-Adresse",
    "ORG": "Organisation",
    "SONSTIGES": "Sonstiges",
    "UNTERSCHRIFT": "Unterschrift",
    "MANUELL": "Manuell",
}

# --- Adressen ---
_CAP = r"[A-ZÄÖÜ][\wäöüß.'-]*"
_SUF = r"(?i:straße|strasse|str\.|str|weg|allee|platz|gasse|ring|damm|ufer|chaussee|steig|pfad|stieg|markt|berg)"
# Hausnummer mit Zusatz und Bereich: 12, 12a, 12 a, 12-14, 7/2 – aber kein Datum („5.3.“) und keine PLZ
_NO = (r"\d{1,4}(?!\d)(?!\.\d)(?:[ \t]?[a-zA-Z](?!\w))?"
       r"(?:[ \t]?[-–/][ \t]?\d{1,4}(?!\d)(?!\.\d)(?:[ \t]?[a-zA-Z](?!\w))?)?")
_ADDR_PATTERNS = [
    # „Lindenweg 4“, „Karl-Marx-Allee 3“, „HAUPTSTRASSE 12“, „Alte Landstraße 22“
    re.compile(rf"\b(?:(?:Alte[rs]?|Neue[rs]?|Große[rs]?|Kleine[rs]?|Lange[rs]?|Obere[rs]?|Untere[rs]?|Hohe[rs]?"
               rf"|Am|Im|An der|Auf der)\s)?[A-ZÄÖÜ][\wäöüß.'-]+{_SUF}\s?{_NO}"),
    re.compile(rf"\b[a-zäöüß][\wäöüß-]*(?:straße|strasse|str\.)\s?{_NO}"),  # klein geschrieben
    # „Hamburger Str. 165“, „Lange Straße 7/2“, „Konrad Adenauer Ring 3“
    re.compile(rf"\b(?:{_CAP}[ \t]){{1,3}}(?:Straße|Strasse|STRASSE|STRAßE|Str\.|Str|Weg|Allee|Platz|Gasse|Ring|Damm"
               rf"|Ufer|Chaussee|Steig|Pfad|Stieg)\s?{_NO}"),
    # „Straße des 17. Juni 135“, „Platz der Republik 1“
    re.compile(rf"\b(?:Straße|Strasse|Str\.|Platz|Allee|Weg|Ring|Ufer)[ \t](?:des|der|am|an der|im|zum|zur|vom|von)[ \t]"
               rf"(?:\d{{1,2}}\.[ \t])?{_CAP}(?:[ \t]{_CAP})?\s{_NO}"),
]
# „Am Markt 5“, „An der Alten Mühle 7“, „Unter den Linden 77“: nur mit Prüfung des Hauptworts (siehe _addr_prep_ok)
_ADDR_PREP = re.compile(
    rf"\b(?:Am|An der|An den|An dem|Im|In der|In den|Auf der|Auf dem|Auf den|Zum|Zur|Unter den|Unter der|Hinter der"
    rf"|Hinter dem|Vor dem|Vor der|Beim|Bei der)[ \t]((?:{_CAP}[ \t]){{1,3}}){_NO}")
_NOT_A_STREET = {w.casefold() for w in (
    "Jahr Jahre Jahren Montag Dienstag Mittwoch Donnerstag Freitag Samstag Sonntag Januar Februar März April Mai Juni "
    "Juli August September Oktober November Dezember Tag Tage Tagen Woche Wochen Monat Monate Monaten Alter Ende Anfang "
    "Beginn Seite Seiten Abschnitt Kapitel Absatz Punkt Nummer Nr Nr. Raum Zimmer Haus Zeitraum Zeitpunkt Bereich "
    "Anhang Anlage Tabelle Abbildung Abb. Teil Test Vergleich Durchschnitt Mittel Schnitt Verlauf Schuljahr Klasse "
    "Stufe Achse Gruppe Fall Frage Item Skala Vormittag Nachmittag Abend Morgen Uhr Sommer Winter Herbst Frühjahr "
    "Frühling Quartal Semester Befund Bericht Wert Prozentrang Untertest Station Etage Stock Paragraph Artikel Kindergarten "
    "Schule Weg Platz Aufgabe Termin Stunde Stunden Sitzung Phase Übung Blatt Frühstück Mittagessen Abendessen Essen "
    "Nacht Mittag Schulbeginn Aufnahme Entlassung Untersuchung Kontrolle Therapie Behandlung").split()}
_UNIT_AFTER = re.compile(r"\s?(?:%|Uhr\b|Jahr|Monat|Woche|Tag|Stunde|Minute|Sekunde|mal\b|Mal\b|Prozent|Punkt|von\b|bis\b"
                         r"|kg\b|g\b|cm\b|m\b|mg\b|ml\b|Kinder|Person|Termin|Sitzung|Schüler)")
_LABELS = {"anschrift", "adresse", "wohnhaft", "wohnort", "tel", "telefon", "herr", "herrn", "frau", "familie"}

_MONTH = (r"(?:Januar|Februar|März|Maerz|April|Mai|Juni|Juli|August|September|Oktober|November|Dezember"
          r"|(?:Jan|Feb|Mär|Mrz|Apr|Jun|Jul|Aug|Sept?|Okt|Nov|Dez)\b\.?)")

PATTERNS: list[tuple[str, re.Pattern]] = [
    ("EMAIL", re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")),
    ("URL", re.compile(r"(?:https?://|www\.)\S+[\w/]")),
    ("IBAN", re.compile(r"\b[A-Z]{2}\d{2}(?: ?[A-Z0-9]{4}){3,7}(?: ?[A-Z0-9]{1,3})?\b")),
    ("TELEFON", re.compile(
        r"(?<![\w+])(?:(?:\+|00)\d{2,3}[\s/.-]?(?:\(0\)\s?)?|\(?0)\d{2,5}\)?[\s/.-]?\d[\d\s/.-]{3,12}\d(?!\w)")),
    *(("ADRESSE", p) for p in _ADDR_PATTERNS),
    ("ADRESSE", _ADDR_PREP),
    ("ORT", re.compile(r"\b\d{5}\s+[A-ZÄÖÜ][\wäöüß-]+(?:\s(?:am|an der|im|in|bei)\s[A-ZÄÖÜ][\wäöüß-]+)?")),
    ("DATUM", re.compile(r"\b(?:0?[1-9]|[12]\d|3[01])\.\s?(?:0?[1-9]|1[0-2])\.\s?(?:19|20)?\d{2}\b")),
    ("DATUM", re.compile(rf"\b(?:0?[1-9]|[12]\d|3[01])\.?\s?{_MONTH}\s?(?:19|20)\d{{2}}\b", re.IGNORECASE)),
    ("DATUM", re.compile(r"\b(?:19|20)\d{2}-(?:0[1-9]|1[0-2])-(?:0[1-9]|[12]\d|3[01])\b")),
    ("DATUM", re.compile(r"\b(?:0?[1-9]|[12]\d|3[01])[/-](?:0?[1-9]|1[0-2])[/-](?:19|20)\d{2}\b")),
    ("STEUER", re.compile(r"\b(?:\d{2}\s?\d{3}\s?\d{3}\s?\d{3}|\d{2,3}/\d{3}/\d{4,5}|[CFGHJKLMNPRTVWXYZ][CFGHJKLMNPRTVWXYZ0-9]{8})\b")),
    # Krankenversichertennummer (A123456789) und Rentenversicherungsnummer (12 120380 B 123)
    ("STEUER", re.compile(r"\b(?:[A-Z]\s?\d{9}|\d{2}\s?\d{6}\s?[A-Z]\s?\d{3})\b")),
]


def _addr_prep_ok(m: re.Match, text: str) -> bool:
    """„Am Markt 5“ ja – „Im Jahr 2021“, „Am Montag 5 Stunden“ nein."""
    words = m.group(1).split()
    if any(w.strip(".,").casefold() in _NOT_A_STREET for w in words):
        return False
    if _UNIT_AFTER.match(text, m.end()):
        return False
    # Großes „Am …“ mitten im Satz ist ein Name. Am Satzanfang muss danach etwas folgen, das zu einer Adresse passt
    before = text[:m.start()].rstrip(" \t")
    if before and before[-1] not in ".!?\n":
        return True
    return re.match(r"\s*(?:$|[,;.)/|·]|\n|(?:D-)?\d{5}\b|in\b)", text[m.end():]) is not None


# Filter-Gruppen in der Oberfläche
GROUPS: dict[str, list[str]] = {
    "Name": ["PERSON"],
    "Adresse": ["ADRESSE", "ORT"],
    "Organisation": ["ORG"],
    "Sonstiges": ["TELEFON", "EMAIL", "IBAN", "DATUM", "STEUER", "URL", "SONSTIGES"],
    "Unterschrift": ["UNTERSCHRIFT"],
}


MANUAL_LABEL = "Eigene Begriffe"


def group_name(category: str) -> str:
    """Anzeige-/Farbgruppe für eine Kategorie (eigene Begriffe bilden eine eigene Gruppe)."""
    return group_of(category) or MANUAL_LABEL


def group_of(category: str) -> str | None:
    for g, cats in GROUPS.items():
        if category in cats:
            return g
    return None  # MANUELL: immer aktiv


# Wörter, die das NER-Modell häufig fälschlich als Person/Ort markiert
_STOP = {"Sehr", "Herr", "Frau", "Datum", "Betreff", "Seite", "Mit", "Ihr", "Ihre", "Tel", "Telefon",
         "Fax", "Mobil", "Handy", "E-Mail", "Email", "Anschrift", "Adresse", "IBAN", "BIC", "Kontakt",
         "Mutter", "Vater", "Eltern", "Kind", "Kinder", "Geschwister", "Patient", "Patientin", "Arzt", "Ärztin",
         "Anamnese", "Diagnose", "Befund", "Therapie", "Störung", "Achse", "Stufe", "Medikation", "Keine",
         "Aufnahme", "Entlassung", "Behandlung", "Behandlungsziele", "Ergotherapie", "Heilpädagogik",
         "Psychotherapie", "Kindergarten", "Schule", "Geburt", "Schwangerschaft", "Spiel", "Interessen",
         "Freizeit", "Doktor", "Professor", "Geehrte", "Geehrter", "Liebe", "Lieber", "Grüße", "Unterschrift"}
_STOP_CF = {w.casefold() for w in _STOP}


# Namen nach Anrede/Titel und in beschrifteten Feldern – unabhängig vom Sprachmodell
_TITLE = r"(?:(?:Dr|Prof|med|phil|rer|nat|jur|habil|dent|Dipl|Mag)\b\.?(?:-[A-ZÄÖÜa-zäöü]+\.?)?[ \t]?)"
# Buchstaben aller lateinischen Schriften („Dvořák“, „Şahin“, „Łukasz“)
_UP = "A-Z" + "".join(chr(c) for c in range(0xC0, 0x250) if chr(c).isupper())
_LO = "a-z" + "".join(chr(c) for c in range(0xC0, 0x250) if chr(c).islower())
_NAME_WORD = rf"[{_UP}][{_LO}]+(?:['’-][{_UP}]?[{_LO}]+)*"
_PARTICLE = r"(?:von der|von dem|von den|van der|van den|von|van|zu|zur|vom|de|del|di|da|El|Al)"
_TITLED = re.compile(
    rf"\b(?:(?:Herrn?|Frau|Familie|Fr\.|Hr\.)[ \t]+{_TITLE}*|(?:Dr|Prof)\.[ \t]?{_TITLE}*)"
    rf"((?:[A-ZÄÖÜ]\.[ \t]?){{0,3}}(?:{_PARTICLE}[ \t])?{_NAME_WORD}"
    rf"(?:[ \t](?:[A-ZÄÖÜ]\.[ \t])?(?:{_PARTICLE}[ \t])?{_NAME_WORD})?)")
_FIELD = re.compile(
    r"\b(?:Name|Vorname|Nachname|Zuname|Familienname|Geburtsname|Patient(?:in)?|Versicherte[rn]?)[ \t]*:[ \t]*"
    r"((?:[" + _UP + r"][\wäöüß.'’-]*)(?:,?[ \t][" + _UP + r"][\wäöüß.'’-]*){0,3})")


@dataclass(frozen=True)
class Finding:
    text: str
    category: str
    start: int = -1
    end: int = -1
    sure: bool = True   # False = Vorschlag: wird angezeigt, aber nicht von selbst geschwärzt

    @property
    def label(self) -> str:
        return CATEGORIES.get(self.category, self.category)


_nlp = None
_nlp_failed = False
_nlp_lock = threading.Lock()
MODELS = ("de_core_news_lg", "de_core_news_md", "de_core_news_sm")


def _load_nlp():
    with _nlp_lock:
        return _load_nlp_locked()


def _load_nlp_locked():
    global _nlp, _nlp_failed
    if _nlp is None and not _nlp_failed:
        try:
            import spacy
            for name in MODELS:
                try:
                    _nlp = spacy.load(name, disable=["parser", "lemmatizer", "morphologizer", "attribute_ruler"])
                    break
                except OSError:
                    continue
        except Exception:
            pass
        if _nlp is None:
            _nlp_failed = True
    return _nlp


def nlp_available() -> bool:
    """Schnell und ohne das Modell zu laden (kein Einfrieren der Oberfläche)."""
    if _nlp is not None:
        return True
    if _nlp_failed:
        return False
    try:
        return any(importlib.util.find_spec(m) is not None for m in MODELS)
    except Exception:
        return False


def preload() -> None:
    """Sprachmodell im Hintergrund laden, damit die erste Analyse nicht wartet."""
    threading.Thread(target=_load_nlp, daemon=True, name="nlp-preload").start()


DIGIT_CATS = {"TELEFON", "IBAN", "DATUM", "ORT", "STEUER"}
_OCR_DIGITS = str.maketrans({"O": "0", "o": "0", "D": "0", "Q": "0", "I": "1", "l": "1", "|": "1", "i": "1",
                             "S": "5", "s": "5", "B": "8", "Z": "2", "z": "2", "G": "6", "g": "9"})
_NUMLIKE = re.compile(r"[0-9OoDQIl|iSsBZzGg+/.()-]{4,}")


def ocr_digit_fix(text: str) -> str:
    """Typische OCR-Verwechsler in Zahlenfolgen korrigieren (O->0, l->1, S->5 …), gleiche Länge.
    Nur in Zeichenfolgen, die überwiegend aus Ziffern bestehen – normale Wörter bleiben unverändert."""
    def fix(m):
        t = m.group()
        digits = sum(c.isdigit() for c in t)
        letters = sum(c.isalpha() for c in t)
        if digits >= 4 and letters <= max(1, digits // 3):
            return t.translate(_OCR_DIGITS)
        return t
    return _NUMLIKE.sub(fix, text)


_INITIAL = re.compile(r"[A-ZÄÖÜ]\.?")


def _plausible_entity(val: str) -> bool:
    """Filtert OCR-Bruchstücke und Fachbegriffe, die das Sprachmodell fälschlich meldet."""
    words = val.split()
    if not words or len(val) < 3 or not val[0].isupper():
        return False
    if "\n" in val:  # über Zeilen hinweg zusammengesetzte Fetzen sind keine Namen/Orte
        return False
    if any(len(w) >= 3 and not any(c.islower() for c in w) for w in words):
        return False  # Großbuchstaben-Fetzen wie „EEE“ oder „ENN“
    if any(len(w) >= 3 and not any(c in "aeiouäöüyAEIOUÄÖÜY" for c in w) for w in words):
        return False  # Wörter ohne Vokal
    if val.casefold() in _STOP_CF or all(w.strip(".,:;").casefold() in _STOP_CF for w in words):
        return False
    if sum(c.isalpha() for c in val) < 0.7 * len(val.replace(" ", "")):
        return False  # viele Sonderzeichen/Ziffern = OCR-Müll
    # einzelne Buchstaben nur als Initiale („Max J. Mustermann“, „A. Kessler“) neben einem richtigen Wort
    single = [w for w in words if len(w.strip(".,:;-")) < 2]
    if single and (not all(_INITIAL.fullmatch(w) for w in single) or len(single) == len(words)):
        return False
    if val.endswith("-") or val.startswith("-"):
        return False  # abgetrenntes Wortstück
    return True


def _trim_labels(val: str) -> int:
    """Länge vorangestellter Beschriftungen („Anschrift Hamburger Str. 1“), die nicht zur Fundstelle gehören."""
    cut = 0
    for m in re.finditer(r"\S+\s+", val):
        w = m.group().strip().strip(".,:;").casefold()
        if m.start() != cut or not (w in _LABELS or w in _STOP_CF):
            break
        cut = m.end()
    return cut


def _chunks(text: str, size: int = 100_000):
    """(Beginn, Abschnitt): an einem Zeilenende oder Leerzeichen trennen, nie mitten in einem Namen."""
    pos = 0
    while pos < len(text):
        end = min(len(text), pos + size)
        if end < len(text):
            cut = text.rfind("\n", pos + size // 2, end)
            if cut < 0:
                cut = text.rfind(" ", pos + size // 2, end)
            if cut > pos:
                end = cut + 1
        yield pos, text[pos:end]
        pos = end


_CAPS_WORD = re.compile(r"\b[A-ZÄÖÜ][A-ZÄÖÜß]{2,}\b")


def _soften(text: str) -> str:
    """Gleich langer Text für den zweiten Durchlauf: Zeilenumbruch -> Leerzeichen, MUSTERMANN -> Mustermann."""
    def low(m):
        t = m.group()
        new = t[0] + t[1:].lower()
        return new if len(new) == len(t) else t
    return _CAPS_WORD.sub(low, text).replace("\n", " ")


# Automatisch gefundene Einzelwörter dieser Kategorien gelten nur großgeschrieben („Lang“, nicht „lang“)
NAME_CATS = {"PERSON", "ORT", "ORG"}


def cased_terms(findings: dict[str, str]) -> set[str]:
    """Begriffe, bei denen die Großschreibung zählt: einzelne Namen, Orte, Organisationen (keine eigenen Begriffe)."""
    return {t for t, c in findings.items() if c in NAME_CATS and len(t.split()) == 1 and t[:1].isupper()}


# Wortarten (STTS), die sicher kein Name sind; Adjektive nur mit eindeutiger Endung („Marburger“ bleibt Vorschlag)
_NO_NAME_TAG = re.compile(r"V|ADV|PART|PTK|PP|PD|PI|PW|KO|AP|ART|PRO|ITJ|\$|XY")
_ADJ_END = re.compile(r"(?:isch|lich|ig|bar|sam|los|haft|iert|bedingt)(?:e|er|es|en|em)?$", re.IGNORECASE)
_ROLES = {w.casefold() for w in (
    "Kollege Kollegin Kollegen Kolleginnen Titel Vorname Nachname Name Geburtsname Geburtsdatum Direktor Direktorin "
    "Präsident Präsidentin Minister Ministerin Lehrerin Therapeut Therapeutin Ärzte Ärztin Arzt Doktor Professor Rektor "
    "Rektorin Deckblatt Unterschrift Straße Datum Geschlecht Alter Adresse Anrede Verfasser Antragsteller Weiblich Männlich Divers Unbekannt Bitte Siehe Nein Ja Keine Entfällt").split()}


class _Words:
    """Wortart und Wortschatz je Textstelle – trennt Namen von Fachwörtern und Lesefehlern."""

    def __init__(self):
        self.at: dict[int, tuple[str, bool]] = {}   # Beginn des Worts -> (Wortart, dem Modell bekannt)

    @property
    def tagged(self) -> bool:
        """Liefert das Modell überhaupt Wortarten? Sonst wird nichts als unsicher eingestuft."""
        return any(tag for tag, _ in self.at.values())

    def add(self, doc, offset: int, only=None):
        for t in doc:
            pos = offset + t.idx
            if t.text[:1].isalnum() and (only is None or only(pos)):
                self.at[pos] = (t.tag_, t.has_vector)

    def of(self, a: int, b: int, text: str) -> list[tuple[str, str, bool]]:
        out = []
        for m in re.finditer(r"\w[\w'’.-]*", text[a:b]):
            tag, known = self.at.get(a + m.start(), ("", False))
            out.append((m.group(), tag, known))
        return out


_SALUTATION = re.compile(r"(?:Herrn?|Frau|Familie)\s+(?=[A-ZÄÖÜ])")


def _not_a_name(words: list[tuple[str, str, bool]]) -> bool:
    """Eindeutig gewöhnliche Wörter: kein Eigenname darunter, nur Adjektive, Verben, Adverbien …"""
    return bool(words) and all(
        t and (_NO_NAME_TAG.match(t) or (t.startswith("ADJ") and _ADJ_END.search(w))) for w, t, _ in words)


def _entities(nlp, text: str, include_org: bool, scans: list[tuple[int, int]], words: _Words) -> list[Finding]:
    """Namen, Orte, Organisationen. Zweiter Durchlauf für das, was das Modell sonst nicht erkennt:
    Namen in GROSSBUCHSTABEN und Namen, die über einen Zeilenumbruch gehen."""
    cats = {"PER": "PERSON", "LOC": "ORT", **({"ORG": "ORG"} if include_org else {})}
    out: list[Finding] = []
    procedures = fachwoerter.procedures(text)

    def ents(src, only=None):
        for start, part in _chunks(src):
            doc = nlp(part)
            words.add(doc, start, only)
            for ent in doc.ents:
                cat = cats.get(ent.label_)
                val = ent.text.strip(" .,;:-\n\t")
                if cat and val:
                    pos = start + ent.start_char + ent.text.index(val)
                    yield cat, pos, pos + len(val)

    def scanned(a):
        return any(x <= a < y for x, y in scans)

    def add(val, cat, a, b, caps=False):
        if cat == "PERSON" and (m := _SALUTATION.match(val)):  # „Frau Klein“ -> „Klein“, gilt so im ganzen Text
            val, a = val[m.end():], a + m.end()
        ws = words.of(a, b, text)
        if _not_a_name(ws) or any(x <= a and b <= y for x, y in procedures):
            return
        plain = [w[:1].islower() or w.isdigit() or fachwoerter.is_term(w) for w, _, _ in ws]
        if ws and all(plain):  # Fachwörter aus Schule, Psychologie und Medizin
            return
        proper = any(t == "NE" for _, t, _ in ws)
        known = [k for w, _, k in ws if len(w) > 2]
        if len(ws) == 1:
            sure = proper and (known == [True] or not scanned(a))
        else:
            sure = proper and not (scanned(a) and any(c.isdigit() for c in val))
        if caps and scanned(a):  # Großbuchstaben auf Scans sind oft Lesefehler
            sure = sure and bool(known) and all(known)
        sure = sure or not tagged
        if ws and all(p or fachwoerter.is_namesake(w) for p, (w, _, _) in zip(plain, ws)):
            sure = False  # „Romberg sicher“, „nach Vojta“: Fachbegriff oder Person?
        out.append(Finding(val, cat, a, b, sure))

    first = list(ents(text))
    tagged = words.tagged
    for cat, a, b in first:
        if _plausible_entity(text[a:b]):
            add(text[a:b], cat, a, b)
    soft = _soften(text)
    if soft == text:
        return out
    taken = [(f.start, f.end) for f in out]
    # Wortart von GROSSGESCHRIEBENEN Wörtern aus der Normalschreibung übernehmen
    for cat, a, b in list(ents(soft, lambda pos: _CAPS_WORD.match(text, pos) is not None)):
        raw = text[a:b]
        breaks = raw.count("\n")
        caps = [w for w in raw.split() if _CAPS_WORD.fullmatch(w.strip(".,:;-"))]
        if (not breaks and not caps) or not _plausible_entity(soft[a:b]):
            continue
        if breaks:
            parts = raw.split()
            # höchstens ein Umbruch mitten in einem Namen; was schon vollständig erkannt ist, bleibt wie es ist
            if cat != "PERSON" or breaks > 1 or not 2 <= len(parts) <= 4 or not all(w[0].isupper() for w in parts):
                continue
            rest = parts[1:] if _SALUTATION.match(raw) else parts  # „Herrn Lukas / Brenner“ ist eine Person
            if any(w.strip(".,:;").casefold() in _STOP_CF or w in ("Herrn", "Familie") for w in rest):
                continue  # „… Wolf / Frau Stein“ sind zwei Personen
            if any(s < b and a < e and len(text[s:e].split()) >= 2 for s, e in taken):
                continue
        elif len(raw.split()) == 1:
            line = text[text.rfind("\n", 0, a) + 1:(text + "\n").index("\n", b)]
            if len(raw) < 5 or not any(c.islower() for c in line):
                continue  # Abkürzungen, OCR-Fetzen und Überschriften in Großbuchstaben
        add(" ".join(raw.split()), cat, a, b, bool(caps))
    return out


def _titled_names(text: str, words: _Words | None = None) -> list[Finding]:
    """„Dr. A. Kessler“, „Frau von Bergen“, „Name: LUKAS BRENNER“. Mit words (Wortarten) werden gewöhnliche
    Wörter an dieser Stelle aussortiert („Herr Kollege“, „Name: Bitte ausfüllen“)."""
    out = []
    for pat in (_TITLED, _FIELD):
        for m in pat.finditer(text):
            parts = [(w.group(), m.start(1) + w.start()) for w in re.finditer(r"\S+", m.group(1))]
            while parts and parts[-1][0].strip(".,:;").casefold() in _STOP_CF | _ROLES:
                parts.pop()
            if not parts or parts[0][0].strip(".,:;").casefold() in _STOP_CF | _ROLES:
                continue
            a, last = parts[0][1], parts[-1]
            val = text[a:last[1] + len(last[0])].rstrip(" .,;:-")
            if sum(c.isalpha() for c in val) < 2:
                continue
            sure = True
            if words is not None and words.tagged:
                ws = words.of(a, a + len(val), text)
                if ws and not any(t == "NE" for _, t, _ in ws):
                    # Nach einer Anrede ist auch „Fröhlich“ ein Name. In einem Feld („Name: Siehe Deckblatt“)
                    # wird Zweifelhaftes nur vorgeschlagen, nicht stillschweigend verworfen.
                    sure = pat is _TITLED or not (_not_a_name(ws) or _NO_NAME_TAG.match(ws[0][1] or "-"))
            out.append(Finding(val, "PERSON", a, a + len(val), sure))
    return out


def detect(text: str, use_ner: bool = True, include_org: bool = True,
           extra_terms: list[str] | None = None, scans: list[tuple[int, int]] | None = None) -> list[Finding]:
    """scans: Textabschnitte (Beginn, Ende) aus der Texterkennung – dort sind Einzelwörter weniger verlässlich."""
    found: list[Finding] = []
    fixed = ocr_digit_fix(text)
    for cat, pat in PATTERNS:
        # Zahlen auch im unveränderten Text suchen: die OCR-Korrektur würde sonst z. B. „B123456789“ verfälschen
        for src in ((fixed, text) if cat in DIGIT_CATS and fixed != text else (text,)):
            for m in pat.finditer(src):
                if pat is _ADDR_PREP and not _addr_prep_ok(m, src):
                    continue
                raw = m.group()
                start = m.start() + len(raw) - len(raw.lstrip(" .,;:-/"))
                if cat == "ADRESSE":
                    start += _trim_labels(text[start:m.end()])
                val = text[start:m.end()].rstrip(" .,;:-/")  # Originaltext melden (so steht es im Dokument)
                norm_val = src[start:start + len(val)]
                if cat == "TELEFON" and sum(c.isdigit() for c in norm_val) < 6:
                    continue
                if cat == "STEUER" and not any(c.isdigit() for c in norm_val):
                    continue
                if val:
                    found.append(Finding(val, cat, start, start + len(val)))

    words = None
    if use_ner:
        if (nlp := _load_nlp()) is not None:
            words = _Words()
            found.extend(_entities(nlp, text, include_org, scans or [], words))
        found.extend(_titled_names(text, words))
        found = _confirm(found)

    for term in extra_terms or []:
        term = term.strip()
        if term:
            for m in re.finditer(re.escape(term), text, re.IGNORECASE):
                found.append(Finding(m.group(), "MANUELL", m.start(), m.end()))

    # Nur vollständig enthaltene Treffer entfernen (der längere gewinnt). Teilweise Überlappungen bleiben
    # beide stehen – sonst bliebe der nicht abgedeckte Rest ungeschwärzt. Ein bloßer Vorschlag verdrängt nie
    # einen sicheren Treffer.
    found.sort(key=lambda f: (f.start, -f.end, not f.sure))
    result: list[Finding] = []
    last_end = sure_end = -1
    for f in found:
        if f.end > (sure_end if f.sure else last_end):
            result.append(f)
            last_end = max(last_end, f.end)
            if f.sure:
                sure_end = max(sure_end, f.end)
    if use_ner:
        result.extend(_name_parts(text, result, words))
    return result


# Davor steht ein gewöhnliches Wort, kein Nachname: „der Koch“, „im Sommer“
_ARTICLE = re.compile(r"\b(?:de[rmns]|die|das|(?:k|m|s|d)?ein(?:e[rmns]?)?|jede[rmns]?|diese[rmns]?|im|am|zum|zur|beim|vom|"
                      r"ins)[ \t]+$", re.IGNORECASE)


def _name_parts(text: str, found: list[Finding], words: _Words | None) -> list[Finding]:
    """Teile sicher erkannter Namen, die im Text allein stehen: „Miriam Oswald“ … „Miriam lacht“, „Miriams Heft“.
    Nur ganze, großgeschriebene Wörter. Kann der Teil auch ein gewöhnliches Wort sein („im Sommer“), wird er
    nur als unsicher vorgeschlagen."""
    tagged = words is not None and words.tagged
    parts: dict[str, bool] = {}   # Wort -> ist (auch) Vorname
    covered = []
    for f in found:
        if not f.sure:
            continue
        raw = text[f.start:f.end]
        if "\n" not in raw:       # über zwei Zeilen: Teile auch einzeln führen (in Word sind das oft zwei Absätze)
            covered.append((f.start, f.end))
        if f.category != "PERSON":
            continue
        names = [w for w in (m.group().strip(".-'’") for m in re.finditer(r"\w[\w'’.-]*", raw))
                 if len(w) > 2 and w[0].isupper() and w.casefold() not in _STOP_CF | _ROLES
                 and not fachwoerter.is_term(w)]
        titled = _TITLE_BEFORE.search(text[max(0, f.start - 20):f.start]) is not None
        for n, w in enumerate(names):
            comma = "," in raw    # „Brenner, Lukas“
            first = n > 0 if comma else (n < len(names) - 1 and not titled)
            key = w if not w.isupper() else w.capitalize()
            parts[key] = parts.get(key, False) or first
    out: list[Finding] = []
    for w, given in parts.items():
        hits = []
        for m in re.finditer(rf"(?<![\w-]){re.escape(w)}(?:['’]?s|['’])?(?![\w-])", text, re.IGNORECASE):
            if m.group()[0].isupper() and not any(a <= m.start() and m.end() <= b for a, b in covered):
                hits.append(m)
        sure = True
        if tagged:
            # mindestens an einer Stelle (auch im vollen Namen) muss das Wort ein Eigenname sein
            sure = any(words.at.get(m.start(), ("", False))[0] == "NE"
                       for m in re.finditer(rf"(?<!\w){re.escape(w)}(?!\w)", text, re.IGNORECASE))
            for m in hits:
                tag = words.at.get(m.start(), ("", False))[0]
                genitive = "'" in m.group() or "’" in m.group()
                if not genitive and not tag.startswith("N"):  # „Klein ist er nicht“; Hauptwörter wie „Bergmann“ bleiben
                    sure = False
                if (not given or tag != "NE") and _ARTICLE.search(text[max(0, m.start() - 12):m.start()]):
                    sure = False
        out.extend(Finding(m.group(), "PERSON", m.start(), m.end(), sure) for m in hits)
    return out


_TITLE_BEFORE = re.compile(r"(?:\bHerrn?|\bFrau|\bFamilie|\bDr\.|\bProf\.)[ \t]*$")


def _confirm(found: list[Finding]) -> list[Finding]:
    """Ein Einzelwort, das anderswo Teil eines sicheren Namens ist („Herr Brenner“ … „Brenner“), ist auch sicher."""
    names = {w.strip(".,:;").casefold() for f in found if f.sure and f.category in NAME_CATS
             for w in f.text.split() if len(w) > 2}
    return [replace(f, sure=True) if not f.sure and f.text.casefold() in names else f for f in found]


def unique_terms(findings: list[Finding]) -> list[Finding]:
    """Ein Eintrag pro Text – für die Trefferliste in der GUI. Ist er irgendwo sicher, gilt er als sicher."""
    seen: dict[str, Finding] = {}
    for f in findings:
        if f.text not in seen or (f.sure and not seen[f.text].sure):
            seen[f.text] = f
    return sorted(seen.values(), key=lambda f: (f.category, f.text.lower()))
