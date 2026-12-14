"""Word (.docx): Text extrahieren und Begriffe durch Balken ersetzen.

Durchsucht ALLE Textteile des Dokuments: Haupttext, Tabellen, Textfelder/Formen, Kopf- und Fußzeilen,
Fuß- und Endnoten, Kommentare sowie Hyperlink-Texte, Feldcodes und Hyperlink-Ziele (z. B. mailto:).
"""
from __future__ import annotations

import re
from collections.abc import Iterator

import docx
from docx.oxml.ns import qn
from lxml import etree

BLOCK = "█"
TEXT_PARTS = ("document.main", "header", "footer", "footnotes", "endnotes", "comments")
W_P, W_T, W_INSTR = qn("w:p"), qn("w:t"), qn("w:instrText")
PERSON_ATTRS = (qn("w:author"), qn("w:initials"))  # Kommentare, Änderungsverfolgung


def _xml_parts(doc) -> Iterator[tuple[object, etree._Element]]:
    """(Part, XML-Wurzel) aller Teile mit Fließtext."""
    for part in doc.part.package.iter_parts():
        ct = part.content_type or ""
        if "wordprocessingml" not in ct or not any(k in ct for k in TEXT_PARTS):
            continue
        root = getattr(part, "element", None)
        if root is None:  # generische Teile (z. B. Fußnoten) – XML selbst lesen
            root = etree.fromstring(part.blob)
            part._sw_root = root
        yield part, root


def _own_texts(p: etree._Element, tag=W_T) -> list:
    """w:t-Elemente, die direkt zu diesem Absatz gehören (nicht zu einem verschachtelten Textfeld)."""
    out = []
    for t in p.iter(tag):
        anc = t.getparent()
        while anc is not None and anc.tag != W_P:
            anc = anc.getparent()
        if anc is p:
            out.append(t)
    return out


def _paragraph_texts(doc) -> Iterator[list]:
    for _part, root in _xml_parts(doc):
        for p in root.iter(W_P):
            ts = _own_texts(p)
            if ts:
                yield ts


def extract_text(path: str) -> str:
    return "\n".join("".join(t.text or "" for t in ts) for ts in _paragraph_texts(docx.Document(path)))


def _redact_texts(ts: list, pattern: re.Pattern) -> int:
    full = "".join(t.text or "" for t in ts)
    matches = list(pattern.finditer(full))
    if not matches:
        return 0
    chars = list(full)
    for m in matches:
        for i in range(m.start(), m.end()):
            if not chars[i].isspace():
                chars[i] = BLOCK
    new, pos = "".join(chars), 0
    for t in ts:  # Längen bleiben gleich -> Formatierung je Abschnitt bleibt erhalten
        n = len(t.text or "")
        t.text = new[pos:pos + n]
        pos += n
    return len(matches)


def build_pattern(terms: list[str]) -> re.Pattern | None:
    terms = [t for t in {t.strip() for t in terms} if t]
    if not terms:
        return None
    alts = "|".join(r"\s+".join(re.escape(w) for w in t.split()) for t in sorted(terms, key=len, reverse=True))
    # nur ganze Wörter – nie Buchstaben mitten in einem Wort
    return re.compile(r"(?<!\w)(?:" + alts + r")(?!\w)", re.IGNORECASE)


def redact(src: str, dst: str, terms: list[str]) -> int:
    doc = docx.Document(src)
    pattern = build_pattern(terms)
    count = 0
    for part, root in _xml_parts(doc):
        if pattern:
            for p in root.iter(W_P):
                ts = _own_texts(p)
                if ts:
                    count += _redact_texts(ts, pattern)
                for instr in _own_texts(p, W_INSTR):  # Feldcodes, z. B. HYPERLINK "mailto:…"
                    if instr.text and pattern.search(instr.text):
                        instr.text = pattern.sub(lambda m: "x" * len(m.group()), instr.text)
            # Hyperlink-Ziele (mailto:, Webadressen) mit Treffern entfernen
            for rel in list(getattr(part, "rels", {}).values()):
                if getattr(rel, "is_external", False) and pattern.search(rel.target_ref or ""):
                    rel._target = "#"
        # Autor-Namen in Kommentaren und nachverfolgten Änderungen immer entfernen
        for el in root.iter():
            for a in PERSON_ATTRS:
                if el.get(a):
                    el.set(a, "")
        if hasattr(part, "_sw_root"):
            part._blob = etree.tostring(part._sw_root, xml_declaration=True, encoding="UTF-8", standalone=True)
    cp = doc.core_properties
    for attr in ("author", "last_modified_by", "title", "subject", "keywords", "comments", "category"):
        setattr(cp, attr, "")
    doc.save(dst)
    return count
