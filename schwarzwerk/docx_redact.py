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
TEXT_PARTS = ("document.main", "header", "footer", "footnotes", "endnotes", "comments", "glossary")
W_P, W_R, W_T, W_DEL, W_INSTR = qn("w:p"), qn("w:r"), qn("w:t"), qn("w:delText"), qn("w:instrText")
W_DELINSTR = qn("w:delInstrText")
XML_SPACE = "{http://www.w3.org/XML/1998/namespace}space"
A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
C_V = "{http://schemas.openxmlformats.org/drawingml/2006/chart}v"
PERSON_ATTRS = (qn("w:author"), qn("w:initials"))  # Kommentare, Änderungsverfolgung
# Elemente zwischen Textstücken eines Laufs, die in Word als Abstand erscheinen
SEPARATORS = {qn("w:tab"): "\t", qn("w:ptab"): "\t", qn("w:br"): "\n", qn("w:cr"): "\n",
              qn("w:noBreakHyphen"): "-"}
DELETED_NOTE = "[Gelöschter Text aus der Änderungsverfolgung]"


def _parse(part) -> etree._Element | None:
    """XML-Wurzel eines Teils (auch solcher, die python-docx nicht selbst auswertet)."""
    root = getattr(part, "element", None)
    if root is None:
        root = getattr(part, "_sw_root", None)
    if root is None:
        try:
            root = etree.fromstring(part.blob)
        except (etree.XMLSyntaxError, ValueError):
            return None
        part._sw_root = root
    return root


def _store(part) -> None:
    if hasattr(part, "_sw_root"):
        part._blob = etree.tostring(part._sw_root, xml_declaration=True, encoding="UTF-8", standalone=True)


def _xml_parts(doc) -> Iterator[tuple[object, etree._Element]]:
    """(Part, XML-Wurzel) aller Teile mit Fließtext."""
    for part in doc.part.package.iter_parts():
        ct = part.content_type or ""
        if "wordprocessingml" in ct and any(k in ct for k in TEXT_PARTS):
            root = _parse(part)
            if root is not None:
                yield part, root


def _drawing_parts(doc) -> Iterator[tuple[object, etree._Element]]:
    """Diagramme und SmartArt (eigene Dateien mit Beschriftungen)."""
    for part in doc.part.package.iter_parts():
        ct = part.content_type or ""
        if ct.endswith("+xml") and "drawingml" in ct or "ms-office.drawingml" in ct:
            root = _parse(part)
            if root is not None:
                yield part, root


def _drawing_texts(root) -> Iterator[list]:
    """Textstücke je Absatz einer Zeichnung: Liste von (Element, Text)."""
    for p in root.iter(A + "p"):
        seg = [(t, t.text or "") for t in p.iter(A + "t")]
        if seg:
            yield seg
    for v in root.iter(C_V):
        if v.text and not v.text.replace(".", "").replace("-", "").isdigit():
            yield [(v, v.text)]


def _flags(el, p) -> tuple[bool, bool, bool]:
    """(gehört direkt zu Absatz p, neu eingefügt, gelöscht/verschoben) laut Änderungsverfolgung."""
    ins = gone = False
    anc = el.getparent()
    while anc is not None and anc.tag != W_P:
        ins = ins or anc.tag in (qn("w:ins"), qn("w:moveTo"))
        gone = gone or anc.tag in (qn("w:del"), qn("w:moveFrom"))
        anc = anc.getparent()
    return anc is p, ins, gone


def _streams(p: etree._Element) -> list[list]:
    """Lesbare Fassungen eines Absatzes als Listen von (Element oder None, Text). None = Trenner (Tab, Umbruch).
    1. aktueller Text, 2. bei nachverfolgten Änderungen zusätzlich der ursprüngliche Text."""
    now, old, tracked = [], [], False
    for el in p.iter(W_T, W_DEL, *SEPARATORS):
        if el.tag in SEPARATORS and el.getparent().tag != W_R:
            continue  # z. B. Tabstopp-Einstellungen
        own, ins, gone = _flags(el, p)
        if not own:  # gehört zu einem Textfeld im Absatz
            continue
        gone = gone or el.tag == W_DEL
        tracked = tracked or gone
        item = (None, SEPARATORS[el.tag]) if el.tag in SEPARATORS else (el, el.text or "")
        if not gone:
            now.append(item)
        if not ins or gone:
            old.append(item)
    out = [now] if any(e is not None for e, _ in now) else []
    if tracked and any(e is not None for e, _ in old):
        out.append(old)
    return out


def _joined(seg: list) -> str:
    return "".join(t for _e, t in seg)


def extract_text(path: str) -> str:
    doc = docx.Document(path)
    lines, deleted = [], []
    for _part, root in _xml_parts(doc):
        for p in root.iter(W_P):
            for seg in _streams(p):
                is_old = any(e is not None and _flags(e, p)[2] for e, _ in seg)
                (deleted if is_old else lines).append(_joined(seg))
    for _part, root in _drawing_parts(doc):
        lines.extend(_joined(seg) for seg in _drawing_texts(root))
    if deleted:  # nicht mehr sichtbar, steckt aber noch in der Datei
        lines += [DELETED_NOTE, *deleted]
    return "\n".join(lines)


def _norm(text: str) -> str:
    return " ".join(text.split()).casefold()


class _Matcher:
    """Findet alle Begriffe, auch wenn sie sich teilweise überlappen (sonst bliebe ein Rest stehen)."""

    def __init__(self, terms: list[str], cased=()):
        self.cased = {t.strip() for t in cased}  # zählen nur großgeschrieben („Lang“, nicht „lang“)
        self.any = build_pattern(terms)
        self.single = [(t, build_pattern([t])) for t in sorted({t.strip() for t in terms if t.strip()},
                                                               key=len, reverse=True)]

    def spans(self, text: str) -> list[tuple[int, int, str]]:
        """(Beginn, Ende, Begriff); vollständig in einem längeren Treffer enthaltene entfallen."""
        if self.any is None or not self.any.search(text):
            return []
        out: list[tuple[int, int, str]] = []
        for term, pat in self.single:
            for m in pat.finditer(text):
                if term in self.cased and not m.group()[0].isupper():
                    continue
                if not any(a <= m.start() and m.end() <= b for a, b, _ in out):
                    out.append((m.start(), m.end(), term))
        return out

    def mask(self, text: str, char: str) -> str:
        chars = list(text)
        for a, b, _ in self.spans(text):
            for i in range(a, b):
                if not chars[i].isspace():
                    chars[i] = char
        return "".join(chars)


def _redact_segments(streams: list[list], matcher: _Matcher, color_for=None) -> int:
    """Ersetzt Treffer in den Textstücken durch Blöcke. Die Treffer aller Fassungen werden zuerst gesammelt,
    damit die Schwärzung der einen Fassung nicht die Suche in der anderen stört."""
    marks: dict[object, dict[int, str | None]] = {}
    count = 0
    for seg in streams:
        hits = matcher.spans(_joined(seg))
        count = max(count, len(hits)) if seg is not streams[0] else len(hits)
        for a, b, term in reversed(hits):  # der längste Begriff bestimmt die Farbe
            col = color_for(term) if color_for is not None else None
            pos = 0
            for el, text in seg:
                if el is not None:
                    for i in range(max(a, pos), min(b, pos + len(text))):
                        if not text[i - pos].isspace():
                            marks.setdefault(el, {})[i - pos] = col
                pos += len(text)
    for el, at in marks.items():
        text = "".join(BLOCK if i in at else ch for i, ch in enumerate(el.text or ""))
        _write(el, text, [at.get(i) for i in range(len(text))])
    return count


def _write(t, text: str, cols: list) -> None:
    """Neuen Text eintragen. Mit Farben wird der Lauf so geteilt, dass nur die Blöcke farbig sind; alle übrigen
    Inhalte des Laufs (Tabs, Umbrüche, Bilder) bleiben genau einmal und an ihrer Stelle erhalten."""
    r = t.getparent()
    if not any(cols) or r is None or r.tag != W_R:
        t.text = text
        if t.tag in (W_T, W_DEL):
            t.set(XML_SPACE, "preserve")
        return
    rpr = r.find(qn("w:rPr"))

    def new_run():
        nr = etree.SubElement(r.getparent(), W_R, dict(r.attrib))
        if rpr is not None:
            nr.append(copy.deepcopy(rpr))
        return nr

    pieces: list[tuple[str, str | None]] = []
    for ch, col in zip(text, cols):
        if pieces and pieces[-1][1] == col:
            pieces[-1] = (pieces[-1][0] + ch, col)
        else:
            pieces.append((ch, col))
    after = list(t.itersiblings())
    runs = []
    for piece, col in pieces:
        nr = new_run()
        nt = etree.SubElement(nr, t.tag)
        nt.text = piece
        nt.set(XML_SPACE, "preserve")
        if col:
            _color_run(nt, col)
        runs.append(nr)
    if after:
        nr = new_run()
        nr.extend(after)  # verschieben, nicht kopieren
        runs.append(nr)
    r.remove(t)
    prev = r
    for nr in runs:
        prev.addnext(nr)
        prev = nr
    if all(c.tag == qn("w:rPr") for c in r):
        r.getparent().remove(r)


def _color_run(t, color: str) -> None:
    """Schriftfarbe des Laufs setzen, in dem das w:t-Element steht."""
    from docx.shared import RGBColor
    from docx.text.run import Run
    r = t.getparent()
    if r is None or r.tag != W_R:
        return
    Run(r, None).font.color.rgb = RGBColor.from_string(color.lstrip("#").upper())


def build_pattern(terms: list[str]) -> re.Pattern | None:
    terms = [t for t in {t.strip() for t in terms} if t]
    if not terms:
        return None
    alts = "|".join(r"\s+".join(re.escape(w) for w in t.split()) for t in sorted(terms, key=len, reverse=True))
    # nur ganze Wörter – nie Buchstaben mitten in einem Wort
    return re.compile(r"(?<!\w)(?:" + alts + r")(?!\w)", re.IGNORECASE)


def _redact_instr(p, matcher: _Matcher) -> None:
    """Feldcodes, z. B. HYPERLINK "mailto:…" – Word verteilt sie oft auf mehrere Stücke."""
    for tag in (W_INSTR, W_DELINSTR):
        els = [el for el in p.iter(tag) if _flags(el, p)[0]]
        full = "".join(el.text or "" for el in els)
        new, pos = matcher.mask(full, "x"), 0
        if new != full:
            for el in els:
                n = len(el.text or "")
                el.text = new[pos:pos + n]
                pos += n


def _clean_attrs(root, matcher: _Matcher) -> None:
    """Angaben, die in Word nicht im Text zu sehen sind: Autoren, Bildbeschreibungen, Feld- und Steuerelementnamen."""
    for el in root.iter():
        if not isinstance(el.tag, str):
            continue
        for a in PERSON_ATTRS:
            if el.get(a):
                el.set(a, "")
        local = etree.QName(el).localname
        if local in ("docPr", "cNvPr"):  # Alternativtext und Bildname (oft der Dateiname)
            for a in ("descr", "title"):
                if el.get(a):
                    el.set(a, "")
            if el.get("name"):
                el.set("name", f"Objekt {el.get('id', '')}".strip())
        elif el.tag == qn("w:hyperlink") and el.get(qn("w:tooltip")):
            el.set(qn("w:tooltip"), matcher.mask(el.get(qn("w:tooltip")), "x"))
        elif el.tag == qn("w:fldSimple") and el.get(qn("w:instr")):
            el.set(qn("w:instr"), matcher.mask(el.get(qn("w:instr")), "x"))
        elif local in ("alias", "tag", "docVar") and el.get(qn("w:val")):
            el.set(qn("w:val"), matcher.mask(el.get(qn("w:val")), "x"))
        elif local in ("shape", "imagedata", "rect"):  # ältere Zeichnungen (VML)
            for a in list(el.attrib):
                if etree.QName(a).localname in ("alt", "title"):
                    el.set(a, "")


def _clean_package(doc, matcher: _Matcher) -> None:
    """Dateiteile außerhalb des Texts: Vorschaubild, Firmenangaben, eigene Eigenschaften, Bearbeiterliste."""
    package = doc.part.package
    for rid, rel in list(package.rels.items()):
        if rel.reltype.endswith("/thumbnail"):
            package.rels.pop(rid)
    for part in package.iter_parts():
        for rel in list(getattr(part, "rels", {}).values()):  # Hyperlink-Ziele (mailto:, Webadressen)
            if rel.is_external and matcher.spans(rel.target_ref or ""):
                rel._target = "#"
        ct, name = part.content_type or "", str(part.partname)
        if "extended-properties" in ct:
            root = _parse(part)
            for el in root if root is not None else ():
                if etree.QName(el).localname in ("Company", "Manager", "HyperlinkBase", "Template"):
                    el.text = ""
        elif "custom-properties" in ct or "wordprocessingml.people" in ct:
            root = _parse(part)
            if root is not None:
                for el in list(root):
                    root.remove(el)
        elif name.startswith("/customXml/") and "Props" not in name:
            # Daten hinter Formularfeldern: Word trägt sie beim Öffnen wieder in den Text ein
            root = _parse(part)
            for el in root.iter() if root is not None else ():
                if isinstance(el.tag, str):
                    if el.text and el.text.strip():
                        el.text = matcher.mask(el.text, BLOCK)
                    for a, v in list(el.attrib.items()):
                        el.set(a, matcher.mask(v, "x"))
        elif "wordprocessingml.settings" in ct:
            root = _parse(part)
            if root is not None:
                _clean_attrs(root, matcher)
        _store(part)


def redact(src: str, dst: str, terms: list[str], color_of=None, cased=()) -> int:
    doc = docx.Document(src)
    count = redact_signatures(doc, terms, color_of)
    matcher = _Matcher(terms, cased)
    for part, root in _xml_parts(doc):
        for p in list(root.iter(W_P)):
            count += _redact_segments(_streams(p), matcher, color_of)
            _redact_instr(p, matcher)
        _clean_attrs(root, matcher)
        _store(part)
    for part, root in _drawing_parts(doc):
        for seg in list(_drawing_texts(root)):
            count += _redact_segments([seg], matcher)
        _store(part)
    _clean_package(doc, matcher)
    cp = doc.core_properties
    for attr in ("author", "last_modified_by", "title", "subject", "keywords", "comments", "category"):
        setattr(cp, attr, "")
    _save_atomic(doc, dst)
    return count


def leftovers(path: str, terms: list[str], cased=()) -> list[tuple[str, str]]:
    """Kontrolle einer gespeicherten Datei: (Begriff, Fundort) für jeden Begriff, der noch lesbar ist.
    Durchsucht wird jeder XML-Teil der Datei, auch eingebettete Office-Dateien."""
    import zipfile
    matcher = _Matcher(terms, cased)
    found: dict[str, str] = {}

    def check(text: str, where: str):
        for _a, _b, term in matcher.spans(text or ""):
            found.setdefault(term, where)

    def scan(z: zipfile.ZipFile, prefix: str = ""):
        for name in z.namelist():
            low, where = name.lower(), prefix or _place(name)
            if low.endswith((".docx", ".xlsx", ".pptx", ".xlsm", ".docm")):
                import io
                try:
                    with zipfile.ZipFile(io.BytesIO(z.read(name))) as inner:
                        scan(inner, "eingebettete Datei")
                except zipfile.BadZipFile:
                    pass
                continue
            if not low.endswith((".xml", ".rels")):
                continue
            try:
                root = etree.fromstring(z.read(name))
            except etree.XMLSyntaxError:
                continue
            if low.endswith(".rels"):
                for el in root:
                    if el.get("TargetMode") == "External":
                        check(el.get("Target", ""), "Link-Ziel")
                continue
            inside = set()
            for p in root.iter(W_P):
                for seg in _streams(p):
                    check(_joined(seg), where)
                    inside.update(e for e, _ in seg if e is not None)
            for seg in _drawing_texts(root):
                check(_joined(seg), where)
            for el in root.iter():
                if isinstance(el.tag, str) and el not in inside:
                    if el.text:
                        check(el.text, where)
                    for a in ("descr", "title", qn("w:author"), qn("w:tooltip"), qn("w:instr")):
                        if el.get(a):
                            check(el.get(a), where)

    with zipfile.ZipFile(path) as z:
        scan(z)
    return sorted(found.items())


def _place(name: str) -> str:
    for key, label in (("header", "Kopfzeile"), ("footer", "Fußzeile"), ("footnotes", "Fußnote"),
                       ("endnotes", "Endnote"), ("comments", "Kommentar"), ("chart", "Diagramm"),
                       ("diagrams", "SmartArt"), ("docProps", "Dateieigenschaften"), ("customXml", "Formulardaten"),
                       ("document", "Text")):
        if key in name:
            return label
    return name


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
    for shape in doc.element.body.iter(qn("wp:inline"), qn("wp:anchor")):  # im Text und frei schwebend
        try:
            ext = shape.find(qn("wp:extent"))
            w, h = int(ext.get("cx")) / EMU_PER_CM, int(ext.get("cy")) / EMU_PER_CM
            if h < 0.4 or h > 3.5 or w > 9 or w / h < 1.3:
                continue
            blip = [b.get(qn("r:embed")) for b in shape.iter(A + "blip") if b.get(qn("r:embed"))]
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
