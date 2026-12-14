"""Erkennung personenbezogener Daten (Regex + optional lokales spaCy-Modell)."""
from __future__ import annotations

import re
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

# Wörter, die das NER-Modell häufig fälschlich als Person/Ort markiert
_STOP = {"Sehr", "Herr", "Frau", "Datum", "Betreff", "Seite", "Mit", "Ihr", "Ihre", "Tel", "Telefon",
         "Fax", "Mobil", "Handy", "E-Mail", "Email", "Anschrift", "Adresse", "IBAN", "BIC", "Kontakt"}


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


def _load_nlp():
    global _nlp, _nlp_failed
    if _nlp is None and not _nlp_failed:
        try:
            import spacy
            for name in ("de_core_news_lg", "de_core_news_md", "de_core_news_sm"):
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
    return _load_nlp() is not None


def detect(text: str, use_ner: bool = True, include_org: bool = False,
           extra_terms: list[str] | None = None) -> list[Finding]:
    found: list[Finding] = []
    for cat, pat in PATTERNS:
        for m in pat.finditer(text):
            val = m.group().strip(" .,;:-/")
            if cat == "TELEFON" and sum(c.isdigit() for c in val) < 6:
                continue
            if cat == "STEUER" and not any(c.isdigit() for c in val):
                continue
            found.append(Finding(val, cat, m.start(), m.start() + len(val)))

    if use_ner and (nlp := _load_nlp()) is not None:
        for chunk_start in range(0, len(text), 100_000):
            doc = nlp(text[chunk_start:chunk_start + 100_000])
            for ent in doc.ents:
                cat = {"PER": "PERSON", "LOC": "ORT", "ORG": "ORG"}.get(ent.label_)
                if not cat or (cat == "ORG" and not include_org):
                    continue
                val = ent.text.strip(" .,;:-\n")
                if len(val) < 3 or val in _STOP or not val[0].isupper():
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
