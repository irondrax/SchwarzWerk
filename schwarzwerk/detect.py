"""Erkennung personenbezogener Daten (Regex + optional lokales spaCy-Modell)."""
from __future__ import annotations

import importlib.util
import re
import threading
from dataclasses import dataclass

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

PATTERNS: list[tuple[str, re.Pattern]] = [
    ("EMAIL", re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")),
    ("URL", re.compile(r"(?:https?://|www\.)\S+[\w/]")),
    ("IBAN", re.compile(r"\b[A-Z]{2}\d{2}(?: ?[A-Z0-9]{4}){3,7}(?: ?[A-Z0-9]{1,3})?\b")),
    ("TELEFON", re.compile(
        r"(?<![\w+])(?:(?:\+|00)\d{2,3}[\s/.-]?(?:\(0\)\s?)?|\(?0)\d{2,5}\)?[\s/.-]?\d[\d\s/.-]{3,12}\d(?!\w)")),
    ("ADRESSE", re.compile(
        r"\b[A-ZÄÖÜ][\wäöüß.-]*(?:\s[A-ZÄÖÜ]?[\wäöüß.-]+)?"
        r"(?:straße|strasse|str\.|weg|allee|platz|gasse|ring|damm|ufer|chaussee|steig|pfad)"
        r"\s?\d{1,4}\s?[a-zA-Z]?\b", re.IGNORECASE)),
    ("ORT", re.compile(r"\b\d{5}\s+[A-ZÄÖÜ][\wäöüß-]+(?:\s(?:am|an der|im|in|bei)\s[A-ZÄÖÜ][\wäöüß-]+)?")),
    ("DATUM", re.compile(r"\b(?:0?[1-9]|[12]\d|3[01])\.\s?(?:0?[1-9]|1[0-2])\.\s?(?:19|20)?\d{2}\b")),
    ("STEUER", re.compile(r"\b(?:\d{2}\s?\d{3}\s?\d{3}\s?\d{3}|\d{2,3}/\d{3}/\d{4,5}|[CFGHJKLMNPRTVWXYZ][CFGHJKLMNPRTVWXYZ0-9]{8})\b")),
]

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
         "Freizeit", "Sehr", "Geehrte", "Geehrter", "Liebe", "Lieber", "Grüße", "Unterschrift"}
_STOP_CF = {w.casefold() for w in _STOP}


@dataclass(frozen=True)
class Finding:
    text: str
    category: str
    start: int = -1
    end: int = -1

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
                    _nlp = spacy.load(name, disable=["parser", "lemmatizer", "tagger", "morphologizer", "attribute_ruler"])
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
    if any(len(w.strip(".,:;-")) < 2 for w in words):
        return False
    if val.endswith("-") or val.startswith("-"):
        return False  # abgetrenntes Wortstück
    return True


def detect(text: str, use_ner: bool = True, include_org: bool = True,
           extra_terms: list[str] | None = None) -> list[Finding]:
    found: list[Finding] = []
    fixed = ocr_digit_fix(text)
    for cat, pat in PATTERNS:
        src = fixed if cat in DIGIT_CATS else text
        for m in pat.finditer(src):
            raw = m.group()
            lead = len(raw) - len(raw.lstrip(" .,;:-/"))
            start = m.start() + lead
            val = text[start:m.end()].rstrip(" .,;:-/")  # Originaltext melden (so steht es im Dokument)
            norm_val = src[start:start + len(val)]
            if cat == "TELEFON" and sum(c.isdigit() for c in norm_val) < 6:
                continue
            if cat == "STEUER" and not any(c.isdigit() for c in norm_val):
                continue
            if val:
                found.append(Finding(val, cat, start, start + len(val)))

    if use_ner and (nlp := _load_nlp()) is not None:
        for chunk_start in range(0, len(text), 100_000):
            doc = nlp(text[chunk_start:chunk_start + 100_000])
            for ent in doc.ents:
                cat = {"PER": "PERSON", "LOC": "ORT", "ORG": "ORG"}.get(ent.label_)
                if not cat or (cat == "ORG" and not include_org):
                    continue
                val = ent.text.strip(" .,;:-\n")
                if not _plausible_entity(val):
                    continue
                found.append(Finding(val, cat, chunk_start + ent.start_char,
                                     chunk_start + ent.start_char + len(val)))

    for term in extra_terms or []:
        term = term.strip()
        if term:
            for m in re.finditer(re.escape(term), text, re.IGNORECASE):
                found.append(Finding(m.group(), "MANUELL", m.start(), m.end()))

    # Überlappungen entfernen: längerer Treffer gewinnt
    found.sort(key=lambda f: (f.start, -(f.end - f.start)))
    result: list[Finding] = []
    last_end = -1
    for f in found:
        if f.start >= last_end:
            result.append(f)
            last_end = f.end
    return result


def unique_terms(findings: list[Finding]) -> list[Finding]:
    """Ein Eintrag pro (Text, Kategorie) – für die Trefferliste in der GUI."""
    seen: dict[str, Finding] = {}
    for f in findings:
        seen.setdefault(f.text, f)
    return sorted(seen.values(), key=lambda f: (f.category, f.text.lower()))
