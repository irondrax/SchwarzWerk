"""Word (.docx): Text extrahieren und Begriffe durch Balken ersetzen.

Durchsucht ALLE Textteile des Dokuments: Haupttext, Tabellen, Textfelder/Formen, Kopf- und Fußzeilen,
Fuß- und Endnoten, Kommentare sowie Hyperlink-Texte, Feldcodes und Hyperlink-Ziele (z. B. mailto:).
"""
from __future__ import annotations

import copy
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


def _norm(text: str) -> str:
    return " ".join(text.split()).casefold()


def _redact_texts(ts: list, pattern: re.Pattern, color_for=None) -> int:
    """Ersetzt Treffer durch Blöcke. color_for(Treffertext) -> Hex färbt die Blöcke (optional).
    Läufe werden dabei getrennt, damit nur die Blöcke die Farbe erhalten, nicht der Nachbartext."""
    full = "".join(t.text or "" for t in ts)
    matches = list(pattern.finditer(full))
    if not matches:
        return 0
    chars = list(full)
    color_at: dict[int, str] = {}
    for m in matches:
        col = color_for(m.group()) if color_for is not None else None
        for i in range(m.start(), m.end()):
            if not chars[i].isspace():
                chars[i] = BLOCK
                if col:
                    color_at[i] = col
    new, pos = "".join(chars), 0
    for t in ts:  # Längen bleiben gleich -> Formatierung je Abschnitt bleibt erhalten
        n = len(t.text or "")
        seg_new = new[pos:pos + n]
        cols = [color_at.get(pos + k) for k in range(n)]
        if any(cols):
            _split_run(t, seg_new, cols)
        else:
            t.text = seg_new
        pos += n
    return len(matches)


def _split_run(t, text: str, cols: list) -> bool:
    """Lauf mit einem w:t in Teilläufe aufspalten: gleiche Farbe bleibt zusammen.
    Nur für einfache Läufe (genau ein w:t); sonst wird der Lauf komplett gefärbt."""
    r = t.getparent()
    if r is None or r.tag != qn("w:r") or len(r.findall(qn("w:t"))) != 1:
        if any(cols):
            color = next(c for c in cols if c)
            _color_run(t, color)
        t.text = text
        return True
    pieces: list[tuple[str, str | None]] = []
    for ch, col in zip(text, cols):
        if pieces and pieces[-1][1] == col:
            pieces[-1] = (pieces[-1][0] + ch, col)
        else:
            pieces.append((ch, col))
    if len(pieces) == 1 and pieces[0][1] is None:
        t.text = text
        return True
    parent = r.getparent()
    idx = parent.index(r)
    for k, (piece, col) in enumerate(pieces):
        nr = copy.deepcopy(r)
        nt = nr.find(qn("w:t"))
        nt.text = piece
        nt.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
        if col:
            _color_run(nt, col)
        parent.insert(idx + k, nr)
    parent.remove(r)
    return True


def _color_run(t, color: str) -> None:
    """Schriftfarbe des Laufs setzen, in dem das w:t-Element steht."""
    from docx.shared import RGBColor
    from docx.text.run import Run
    r = t.getparent()
    if r is None or r.tag != qn("w:r"):
        return
    Run(r, None).font.color.rgb = RGBColor.from_string(color.lstrip("#").upper())


def build_pattern(terms: list[str]) -> re.Pattern | None:
    terms = [t for t in {t.strip() for t in terms} if t]
    if not terms:
        return None
    alts = "|".join(r"\s+".join(re.escape(w) for w in t.split()) for t in sorted(terms, key=len, reverse=True))
    # nur ganze Wörter – nie Buchstaben mitten in einem Wort
    return re.compile(r"(?<!\w)(?:" + alts + r")(?!\w)", re.IGNORECASE)


def redact(src: str, dst: str, terms: list[str], color_of=None) -> int:
    doc = docx.Document(src)
    count_sig = redact_signatures(doc, terms, color_of)
    pattern = build_pattern(terms)
    lookup = {_norm(t): t for t in terms if t.strip()}
    color_for = None
    if color_of is not None:
        color_for = lambda matched: color_of(lookup.get(_norm(matched), matched))  # noqa: E731
    count = 0
    for part, root in _xml_parts(doc):
        if pattern:
            for p in root.iter(W_P):
                ts = _own_texts(p)
                if ts:
                    count += _redact_texts(ts, pattern, color_for)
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
    _save_atomic(doc, dst)
    return count + count_sig


def _save_atomic(doc, dst: str) -> None:
    """Erst temporär im Zielordner speichern, dann ersetzen – bei einem Fehler bleibt das Ziel unberührt."""
    import os
    tmp = str(dst) + ".sw-tmp"
    try:
        doc.save(tmp)
        os.replace(tmp, dst)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)


# ---------------------------------------------------------------- Unterschriften (eingefügte Bilder)
EMU_PER_CM = 360000


def signature_pictures(doc) -> list:
    """Eingebettete Bilder in Unterschriftsgröße (Vorschlag): (Bild-Teil, Größe in cm)."""
    out = []
    for shape in doc.inline_shapes:
        try:
            w, h = shape.width / EMU_PER_CM, shape.height / EMU_PER_CM
            if h < 0.4 or h > 3.5 or w > 9 or w / h < 1.3:
                continue
            blip = shape._inline.xpath(".//a:blip/@r:embed")
            if not blip:
                continue
            part = doc.part.related_parts[blip[0]]
            out.append((part, round(w, 1), round(h, 1)))
        except Exception:
            continue
    return out


def _png_solid(w: int, h: int, rgb: tuple[int, int, int]) -> bytes:
    """Minimale PNG-Datei mit einer Farbe (ohne Zusatzbibliothek)."""
    import struct
    import zlib

    def chunk(tag: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    raw = b"".join(b"\x00" + bytes(rgb) * w for _ in range(h))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


def signature_terms(doc) -> list[str]:
    from .pdf import SIG_PREFIX
    return [f"{SIG_PREFIX}{k + 1}" for k in range(len(signature_pictures(doc)))]


def redact_signatures(doc, terms: list[str], color_of=None) -> int:
    """Ausgewählte Unterschriftsbilder durch einfarbige Flächen ersetzen (Bild wird nicht mehr angezeigt)."""
    from .pdf import SIG_PREFIX
    from .theme import hex_rgb
    n = 0
    wanted = set(terms)
    for k, (part, _w, _h) in enumerate(signature_pictures(doc)):
        term = f"{SIG_PREFIX}{k + 1}"
        if term not in wanted:
            continue
        col = color_of(term) if color_of else "#000000"
        rgb = tuple(int(c * 255) for c in hex_rgb(col))
        part._blob = _png_solid(16, 16, rgb)
        n += 1
    return n
