"""PDF: Text extrahieren (inkl. lokaler OCR für Scans), Fundstellen auf ganze Wörter abbilden,
echte Schwärzung (Text und Bildpixel werden entfernt)."""
from __future__ import annotations

import os
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pymupdf as fitz

from .theme import hex_rgb

OCR_LANG = "deu"
MIN_TEXT_CHARS = 25  # weniger Text auf einer Seite => als Scan behandeln
IMAGE_EXT = {".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp"}
_EDGE = " \t.,;:!?()[]{}\"'„“”‚‘’«»<>*|"
PAD_X, PAD_Y = 0.6, 1.5  # Punkte Rand um OCR-Wortboxen (seitlich knapp, damit Nachbarwörter frei bleiben)


def tessdata_dir() -> str | None:
    """Mitgelieferte Sprachdaten (Ordner 'tessdata' neben Programm/EXE)."""
    bases = [Path(getattr(sys, "_MEIPASS", "")), Path(sys.executable).parent,
             Path(__file__).resolve().parent.parent]
    for b in bases:
        if (b / "tessdata" / f"{OCR_LANG}.traineddata").exists():
            return str(b / "tessdata")
    return os.environ.get("TESSDATA_PREFIX")


def ocr_available() -> bool:
    return tessdata_dir() is not None


# Passwörter geschützter PDFs: nur im Arbeitsspeicher, nie gespeichert
PASSWORDS: dict[str, str] = {}


class PasswordRequired(Exception):
    """PDF ist passwortgeschützt und das (richtige) Passwort fehlt."""


def _key(path: str) -> str:
    return str(Path(path).resolve())


def set_password(path: str, password: str) -> None:
    PASSWORDS[_key(path)] = password


def forget_password(path: str) -> None:
    PASSWORDS.pop(_key(path), None)


def needs_password(path: str) -> bool:
    """True, wenn das PDF ein Passwort braucht und noch keines (richtig) hinterlegt ist."""
    if Path(path).suffix.lower() in IMAGE_EXT:
        return False
    try:
        open_doc(path).close()
        return False
    except PasswordRequired:
        return True


def open_doc(path: str, password: str | None = None, in_memory: bool = False):
    """PDF öffnen; Bilddateien (Scans/Fotos) werden in ein PDF umgewandelt.
    Geschützte PDFs werden mit dem hinterlegten Passwort entsperrt (sonst PasswordRequired).
    in_memory: Datei in den Arbeitsspeicher lesen – unter Windows bleibt das Original dann nicht gesperrt."""
    if Path(path).suffix.lower() in IMAGE_EXT:
        frames = _image_upright(path)
        if not frames:
            with fitz.open(path) as img:
                return fitz.open("pdf", img.convert_to_pdf())
        doc = fitz.open()
        for data in frames:  # mehrseitige TIFFs: jede Seite
            with fitz.open(stream=data, filetype="png") as img, fitz.open("pdf", img.convert_to_pdf()) as part:
                doc.insert_pdf(part)
        return fitz.open("pdf", doc.tobytes())
    doc = fitz.open(stream=Path(path).read_bytes(), filetype="pdf") if in_memory else fitz.open(path)
    if doc.needs_pass:
        pw = password if password is not None else PASSWORDS.get(_key(path))
        if not pw or not doc.authenticate(pw):
            doc.close()
            raise PasswordRequired(f"{Path(path).name} ist passwortgeschützt.")
    return doc


def _image_upright(path: str) -> list[bytes] | None:
    """Handy-Fotos: EXIF-Drehung anwenden (sonst liegt die Seite quer und die OCR scheitert).
    Liefert ein PNG je Bildseite oder None, wenn keine Drehung nötig ist."""
    try:
        from PySide6.QtCore import QBuffer, QIODevice
        from PySide6.QtGui import QImageReader
    except ImportError:
        return None

    def reader(i: int):
        r = QImageReader(path)  # je Seite neu: nach einem Sprung ist die Drehung sonst nicht verlässlich lesbar
        r.setAutoTransform(True)
        return r if i == 0 or r.jumpToImage(i) else None

    readers = [reader(i) for i in range(max(1, QImageReader(path).imageCount()))]
    if None in readers or all(r.transformation().value == 0 for r in readers):
        return None
    out = []
    for r in readers:
        img = r.read()
        if img.isNull():
            return None
        buf = QBuffer()
        buf.open(QIODevice.WriteOnly)
        img.save(buf, "PNG")
        out.append(bytes(buf.data()))
    return out


def _needs_ocr(page) -> bool:
    """Scan-Seite? Wenig Text, oder ein großes Bild mit nur wenig echtem Text darüber
    (z. B. gedruckte Kopfzeile + eingescannter Inhalt)."""
    n = len(page.get_text().strip())
    if not page.get_images():
        return n < MIN_TEXT_CHARS and _many_paths(page)
    if n < MIN_TEXT_CHARS:
        return True
    area = abs(page.rect)
    covered = 0.0
    for info in page.get_image_info():
        covered += abs(fitz.Rect(info["bbox"]) * page.rotation_matrix & page.rect)
    return area > 0 and covered / area > 0.6 and n < 300


def _many_paths(page, minimum: int = 10) -> bool:
    """Viele kleine Zeichenelemente ohne Text: Schrift, die als Kurven gespeichert ist."""
    n = 0
    for kind, box in page.get_bboxlog():
        if kind in ("fill-path", "stroke-path") and 0.5 < box[3] - box[1] < 60 and box[2] - box[0] < 400:
            n += 1
            if n >= minimum:
                return True
    return False


def norm(word: str) -> str:
    return word.strip(_EDGE).casefold()


@dataclass
class Word:
    rect: fitz.Rect
    text: str
    key: str  # normalisiert
    line: tuple  # (block, line) – für zeilenweise Boxen
    cont: int = -1  # Index des Wortteils in der nächsten Zeile (Silbentrennung "Muster-" + "mann")
    is_cont: bool = False
    colored: bool = False  # farbig gedruckt (nur Scans)


@dataclass
class PageInfo:
    words: list[Word]
    text: str
    ocr: bool
    blank: bool = False
    vector: bool = False  # Schrift als Kurven: Seite wird beim Schwärzen in ein Bild umgewandelt


@dataclass
class Box:
    page: int
    rect: fitz.Rect
    term: str
    color: str = "#000000"


_SPLIT = re.compile(r"\W+")


def _contains(word: str, tok: str) -> bool:
    return re.search(r"(?<!\w)" + re.escape(tok) + r"(?!\w)", word) is not None


def _upper_at(text: str, tok: str) -> bool:
    """Beginnt tok im Dokumentwort mit einem Großbuchstaben? Bei getrennten Wörtern zählt der erste Buchstabe."""
    hits = [m.start() for m in re.finditer(r"(?<!\w)" + re.escape(tok) + r"(?!\w)", text, re.IGNORECASE)]
    if hits:
        return any(text[i].isupper() for i in hits)
    return next((c.isupper() for c in text if c.isalpha()), True)


def _ends(word: str, tok: str) -> bool:
    """Wort endet mit tok, davor steht eine Wortgrenze („name:lukas“ – „lukas“)."""
    return word == tok or (word.endswith(tok) and _SPLIT.fullmatch(word[-len(tok) - 1]) is not None)


def _starts(word: str, tok: str) -> bool:
    return word == tok or (word.startswith(tok) and _SPLIT.fullmatch(word[len(tok)]) is not None)


SIG_MIN_W, SIG_MIN_H = 30.0, 6.0      # Punkte
SIG_MAX_W_FRAC, SIG_MAX_H_FRAC = 0.85, 0.15  # Anteil der Seite (Unterschriften können über die ganze Zeile gehen)


def _sig_shape_ok(w: float, h: float, pw: float, ph: float, aspect: float = 1.6) -> bool:
    if w < SIG_MIN_W or h < SIG_MIN_H:
        return False
    if w > SIG_MAX_W_FRAC * pw or h > SIG_MAX_H_FRAC * ph:
        return False
    return w / h >= aspect


def _dedupe(rects: list) -> list:
    out = []
    for r in rects:
        if all((r & o).get_area() <= 0.5 * min(r.get_area(), o.get_area()) for o in out):
            out.append(r)
    return out


def signature_rects(page, words: list, is_scan: bool, dpi: int = 150) -> list:
    """Unterschrifts-Kandidaten einer Seite (Rechtecke in Punkten):
    - eingebettete Bilder in Unterschriftsgröße (z. B. eingefügte Unterschriftsdatei),
    - bei Scans: Tintenflecken in Unterschriftsgröße, die kein Text sind."""
    from . import ocr
    pw, ph = page.rect.width, page.rect.height
    rects = []
    try:
        for info in page.get_image_info():
            r = fitz.Rect(info["bbox"]) * page.rotation_matrix & page.rect  # wie angezeigt (gedrehte Seiten)
            if not r.is_empty and _sig_shape_ok(r.width, r.height, pw, ph, aspect=1.3):
                rects.append(r)
    except Exception:
        pass
    if is_scan:
        colored = ocr.colored_ink_page(page, dpi)
        if colored is not None:
            # Farbige Unterschrift: nur die farbige Tinte zählt, schwarzer Text wird nie Teil einer Unterschrift
            comps = ocr.find_ink_components(np.zeros(colored.shape, np.uint8), dpi, ink=colored)
        else:
            pix = page.get_pixmap(dpi=dpi, colorspace=fitz.csGRAY, alpha=False)
            gray = ocr._to_array(pix)
            exclude = np.zeros(gray.shape, dtype=bool)
            k = dpi / 72.0
            for w in words:
                x0, y0 = max(0, int(w.rect.x0 * k) - 3), max(0, int(w.rect.y0 * k) - 3)
                x1, y1 = int(w.rect.x1 * k) + 3, int(w.rect.y1 * k) + 3
                exclude[y0:y1, x0:x1] = True
            comps = ocr.find_ink_components(gray, dpi, exclude)
        for x0, y0, x1, y1, n in comps:
            area = max(1, (x1 - x0) * (y1 - y0))
            r = fitz.Rect(x0, y0, x1, y1) * (72.0 / dpi)
            if _sig_shape_ok(r.width, r.height, pw, ph) and 0.03 <= n / area <= 0.5 and not _is_printed(r, words):
                rects.append(r)
    return _dedupe(sorted(rects, key=lambda r: (r.y0, r.x0)))


def _is_printed(r, words: list) -> bool:
    """Farbig gedruckter Text (z. B. blaue Schrift) ist keine Unterschrift."""
    parts = [w.rect & r for w in words if w.colored and w.rect.intersects(r)]
    return sum(p.get_area() for p in parts) > 0.5 * r.get_area()


SIG_PREFIX = "Unterschrift "


@dataclass
class Analysis:
    """Einmal gelesenes Dokument (inkl. OCR-Ergebnis) – Grundlage für Vorschau und Schwärzung."""
    path: str
    pages: list[PageInfo] = field(default_factory=list)
    cleanup: list[str] = field(default_factory=list)
    signatures: list[tuple[int, fitz.Rect]] = field(default_factory=list)  # Kandidaten: (Seite, Rechteck)

    sizes: list[tuple[float, float]] = field(default_factory=list)
    unread: list[int] = field(default_factory=list)  # Scan-Seiten, die mangels OCR-Sprachdaten nicht gelesen wurden

    def signature_terms(self) -> list[str]:
        return [f"{SIG_PREFIX}{k + 1}" for k in range(len(self.signatures))]

    # ---------- Zwischenstand (Weitermachen ohne erneute Texterkennung) ----------
    def to_dict(self) -> dict:
        def r(x):
            return [round(v, 3) for v in (x.x0, x.y0, x.x1, x.y1)]
        return {
            "pages": [{"text": p.text, "ocr": p.ocr, "blank": p.blank, "vector": p.vector,
                       "words": [[*r(w.rect), w.text, w.key, list(w.line), w.cont, w.is_cont] for w in p.words]}
                      for p in self.pages],
            "sizes": [list(s) for s in self.sizes],
            "signatures": [[pno, *r(rect)] for pno, rect in self.signatures],
            "unread": list(self.unread),
        }

    @classmethod
    def from_dict(cls, path: str, data: dict) -> "Analysis":
        an = cls(path)
        for p in data.get("pages", []):
            words = [Word(fitz.Rect(w[0], w[1], w[2], w[3]), w[4], w[5], tuple(w[6]), w[7], w[8])
                     for w in p.get("words", [])]
            an.pages.append(PageInfo(words, p.get("text", ""), bool(p.get("ocr")), bool(p.get("blank")),
                                     bool(p.get("vector"))))
        an.sizes = [tuple(s) for s in data.get("sizes", [])]
        an.signatures = [(int(s[0]), fitz.Rect(s[1], s[2], s[3], s[4])) for s in data.get("signatures", [])]
        an.unread = [int(p) for p in data.get("unread", [])]
        return an

    @property
    def text(self) -> str:
        return "\n".join(p.text for p in self.pages)

    @property
    def ocr_used(self) -> bool:
        return any(p.ocr for p in self.pages)

    def scan_spans(self) -> list[tuple[int, int]]:
        """Abschnitte von text, die aus der Texterkennung stammen."""
        out, pos = [], 0
        for p in self.pages:
            if p.ocr:
                out.append((pos, pos + len(p.text) + 1))
            pos += len(p.text) + 1
        return out

    # ---------- Fundstellen ----------
    def find_boxes(self, terms: list[str], color_of=None, cased=()) -> list[Box]:
        """Nur vollständige Wörter/Wortfolgen – niemals Buchstaben mitten in einem Wort.
        Ohne Leerzeichen Angehängtes („Name:Lukas Brenner“, „Tel:0171/123456“) zählt als Wortgrenze;
        geschwärzt wird dann das ganze zusammengeschriebene Wort.
        cased: Begriffe, die nur großgeschrieben zählen („Lang“, nicht „lang“)."""
        boxes: list[Box] = []
        terms = sorted({t.strip() for t in terms if t.strip()}, key=len, reverse=True)
        # Einzelne Satzzeichen („Müller & Söhne“) stehen nicht in der Wortliste und zählen nicht mit
        tok_terms = [(t, [k for k in (norm(x) for x in t.split()) if any(c.isalnum() for c in k)]) for t in terms]
        for pno, page in enumerate(self.pages):
            seq = [i for i, w in enumerate(page.words) if not w.is_cont]  # Trennungs-Reste überspringen
            keys = [page.words[i].key for i in seq]
            index: dict[str, list[int]] = {}   # ganzes Wort -> Positionen
            parts: dict[str, list[int]] = {}   # Teil eines zusammengeschriebenen Worts -> Positionen
            for pos, k in enumerate(keys):
                index.setdefault(k, []).append(pos)
                sub = _SPLIT.split(k)
                if len(sub) > 1:
                    for x in {x for x in sub if x}:
                        parts.setdefault(x, []).append(pos)
            used: set[int] = set()
            for term, toks in tok_terms:
                if not toks:
                    continue
                n = len(toks)
                hits: list[list[int]] = []
                first = [x for x in _SPLIT.split(toks[0]) if x]
                for pos in sorted({*index.get(toks[0], ()), *(parts.get(first[0], ()) if first else ())}):
                    span = keys[pos:pos + n]
                    if len(span) < n:
                        continue
                    if n == 1:
                        ok = span == toks or (len(toks[0]) >= 3 and _contains(span[0], toks[0]))
                    else:
                        ok = (span[1:-1] == toks[1:-1] and _ends(span[0], toks[0]) and _starts(span[-1], toks[-1]))
                    if ok and term in cased and not _upper_at(page.words[seq[pos]].text, toks[0]):
                        continue
                    # Teilweise Überlappung mit einem anderen Treffer ist erlaubt, sonst bliebe ein Rest stehen
                    if ok and not used.issuperset(range(pos, pos + n)):
                        hits.append(list(range(pos, pos + n)))
                for h in hits:
                    used.update(h)
                    idx = []
                    for pos in h:
                        i = seq[pos]
                        idx.append(i)
                        if page.words[i].cont >= 0:
                            idx.append(page.words[i].cont)
                    col = color_of(term) if color_of else "#000000"
                    boxes.extend(self._line_boxes(pno, page, idx, term, col))
        wanted = set(terms)
        for k, (pno, rect) in enumerate(self.signatures):
            term = f"{SIG_PREFIX}{k + 1}"
            if term in wanted:
                boxes.append(Box(pno, fitz.Rect(rect), term, color_of(term) if color_of else "#000000"))
        return boxes

    def _line_boxes(self, pno: int, page: PageInfo, idx: list[int], term: str, color: str = "#000000") -> list[Box]:
        out: dict[tuple, fitz.Rect] = {}
        for i in idx:
            w = page.words[i]
            r = fitz.Rect(w.rect)
            if page.ocr:
                r = fitz.Rect(r.x0 - PAD_X, r.y0 - PAD_Y, r.x1 + PAD_X, r.y1 + PAD_Y)
            out[w.line] = out[w.line] | r if w.line in out else r
        return [Box(pno, r, term, color) for r in out.values()]

    # ---------- Schwärzen ----------
    def redact(self, dst: str, terms: list[str], areas: list[tuple[int, fitz.Rect]] | None = None,
               color_of=None, area_color: str = "#000000", cased=()) -> int:
        boxes = self.find_boxes(terms, color_of, cased)
        for pno, rect in areas or []:
            boxes.append(Box(pno, fitz.Rect(rect), "Bereich", area_color))
        area_pages: dict[int, list] = {}
        for pno, rect in areas or []:
            area_pages.setdefault(pno, []).append(fitz.Rect(rect))
        with open_doc(self.path) as doc:
            flat = []
            for pno in sorted({b.page for b in boxes}):
                # Kurven (Schrift als Zeichnung, digitale Unterschrift) lassen sich nicht teilweise löschen und lägen
                # sonst unter dem Balken weiter im PDF: Seite vorher in ein Bild umwandeln
                if self.pages[pno].vector if pno < len(self.pages) else False:
                    flat.append(pno)
                elif pno in area_pages and _curves_cut(doc[pno], area_pages[pno]):
                    flat.append(pno)
            packed = {pno: _jpeg_images(doc, pno) for pno in {b.page for b in boxes} if pno not in flat}
            for pno in flat:
                packed[pno] = _flatten(doc, pno)
            for b in boxes:
                page = doc[b.page]
                # Balken liegen in Anzeige-Koordinaten; die Schwärzung erwartet sie ohne Seitendrehung
                page.add_redact_annot(b.rect * page.derotation_matrix, fill=hex_rgb(b.color))
            for page in doc:
                # Text darunter wird gelöscht, Bildpixel werden überschrieben (wichtig bei Scans)
                page.apply_redactions(images=fitz.PDF_REDACT_IMAGE_PIXELS)
            self.cleanup = clean_hidden(doc, terms)
            if flat:
                self.cleanup.append(f"In ein Bild umgewandelte Seite(n): {', '.join(str(p + 1) for p in flat)}")
            doc.set_metadata({})
            try:
                doc.del_xml_metadata()
            except Exception:
                pass
            # Erst in eine temporäre Datei im Zielordner, dann ersetzen: bei einem Fehler bleibt das Ziel unberührt.
            # Ergebnis immer ohne Passwortschutz (die Schwärzung ist die Weitergabe-Fassung).
            tmp = str(dst) + ".sw-tmp"
            try:
                doc.save(tmp, garbage=4, deflate=True, clean=True, encryption=fitz.PDF_ENCRYPT_NONE)
                os.replace(tmp + "2" if _recompress(tmp, tmp + "2", packed) else tmp, dst)
            finally:
                for f in (tmp, tmp + "2"):
                    if os.path.exists(f):
                        os.remove(f)
        return len(boxes)


def _curves_cut(page, rects: list) -> bool:
    """Ragt gezeichneter Inhalt (Kurven, Freihandlinien) nur teilweise in einen der Bereiche?"""
    rects = [r * page.derotation_matrix for r in rects]
    for g in page.get_drawings():
        free = any(it[0] == "c" for it in g["items"]) or sum(it[0] == "l" for it in g["items"]) > 4
        box = fitz.Rect(g["rect"])
        box = fitz.Rect(box.x0 - 0.1, box.y0 - 0.1, box.x1 + 0.1, box.y1 + 0.1)  # auch exakt waagrechte Linien
        if free and any(r.intersects(box) and not r.contains(box) for r in rects):
            return True
    return False


def _jpeg_quality(data: bytes) -> int | None:
    """Qualitätsstufe (1–100) eines JPEG aus seiner Quantisierungstabelle."""
    i = 2
    while i + 4 <= len(data) and data[i] == 0xFF and data[i + 1] != 0xDA:
        if data[i + 1] == 0xDB:
            if data[i + 4] >> 4 or i + 69 > len(data):
                return None
            s = sum(data[i + 5:i + 69]) / 3681 * 100   # 3681 = Summe der Standardtabelle (Stufe 50)
            return round(max(20, min(95, (200 - s) / 2 if s <= 100 else 5000 / s)))
        i += 2 + int.from_bytes(data[i + 2:i + 4], "big")
    return None


def _jpeg_images(doc, pno: int) -> dict[tuple[int, int], tuple[int, float]]:
    """Komprimierte Bilder einer Seite: (Breite, Höhe) -> (Qualitätsstufe, höchstens so groß wie verlustfrei × …)."""
    out, other = {}, set()
    for im in doc[pno].get_images(full=True):
        size = im[2], im[3]
        if im[8] == "DCTDecode":
            q = _jpeg_quality(doc.xref_stream_raw(im[0])) or 85
            out[size] = max(q, out.get(size, (0, 1.0))[0]), 1.0
        elif im[8] == "JPXDecode":
            out.setdefault(size, (85, 1.0))
        else:
            other.add(size)
    return {k: v for k, v in out.items() if k not in other}


def _recompress(src: str, dst: str, packed: dict) -> bool:
    """Schwärzen entpackt Scan-Bilder; verlustfrei gespeichert wären sie ein Mehrfaches so groß. Hier werden die
    bereits geschwärzten Bilder wieder so stark komprimiert wie im Original. False = nichts geändert."""
    if not any(packed.values()):
        return False
    try:
        changed, seen = False, set()
        with fitz.open(src) as doc:
            for pno, sizes in packed.items():
                for im in doc[pno].get_images(full=True) if sizes else []:
                    xref, smask, w, h, bpc = im[:5]
                    if (w, h) not in sizes or xref in seen or smask or bpc != 8 or im[8] not in ("", "FlateDecode"):
                        continue
                    seen.add(xref)
                    pix = fitz.Pixmap(doc, xref)
                    # nur einfache Grau- und Farbbilder: Palette, CMYK, Transparenz und Umkehrung bleiben verlustfrei
                    if (pix.n not in (1, 3) or pix.alpha or len(doc.xref_stream(xref)) != w * h * pix.n
                            or any(doc.xref_get_key(xref, k)[0] != "null" for k in ("Decode", "Mask"))):
                        continue
                    quality, limit = sizes[w, h]
                    data = pix.tobytes("jpeg", jpg_quality=quality)
                    if len(data) >= limit * len(doc.xref_stream_raw(xref)):
                        continue
                    doc.update_stream(xref, data, new=False, compress=False)
                    doc.xref_set_key(xref, "Filter", "/DCTDecode")
                    doc.xref_set_key(xref, "DecodeParms", "null")
                    changed = True
            if changed:
                doc.save(dst, garbage=4, deflate=True, encryption=fitz.PDF_ENCRYPT_NONE)
        return changed
    except Exception:
        return False   # dann bleibt die größere, verlustfreie Fassung


def _flatten(doc, pno: int, dpi: int = 300) -> dict[tuple[int, int], tuple[int, float]]:
    """Seite durch ihr Bild ersetzen (gleiche Größe, wie angezeigt, ohne Drehung). Rückgabe wie _jpeg_images:
    JPEG nur, wenn es weniger als halb so groß wird – reine Schrift bleibt verlustfrei."""
    page = doc[pno]
    w, h = page.rect.width, page.rect.height
    pix = page.get_pixmap(dpi=dpi, alpha=False)
    new = doc.new_page(pno=pno, width=w, height=h)  # rückt die alte Seite um eins nach hinten
    new.insert_image(new.rect, pixmap=pix)
    doc.delete_page(pno + 1)
    return {(pix.width, pix.height): (90, 0.5)}


def clean_hidden(doc, terms: list[str]) -> list[str]:
    """Versteckte Stellen bereinigen, die nicht auf der Seite sichtbar sind. Gibt eine Liste der
    Maßnahmen zurück (für den Hinweis nach dem Speichern)."""
    from .docx_redact import build_pattern
    pat = build_pattern(terms)
    hit = (lambda s: bool(s) and bool(pat.search(s))) if pat else (lambda s: False)
    done: dict[str, int] = {}

    def note(k):
        done[k] = done.get(k, 0) + 1

    for page in doc:
        # Kommentare, Notizen, Markierungen usw. (enthalten oft Namen des Bearbeiters)
        for annot in list(page.annots() or []):
            page.delete_annot(annot)
            note("Kommentare/Anmerkungen entfernt")
        for link in page.get_links():
            if hit(link.get("uri", "")):
                page.delete_link(link)
                note("Links mit Treffern entfernt")
        for w in list(page.widgets() or []):
            if hit(str(w.field_value or "")) or hit(w.field_label or ""):
                w.field_value = " "  # leerer Text wird von MuPDF ignoriert
                w.update()
                note("Formularfelder geleert")
    toc = doc.get_toc(simple=False)
    if any(hit(e[1]) for e in toc):
        for e in toc:
            if hit(e[1]):
                e[1] = pat.sub(lambda m: "█" * len(m.group()), e[1])
                note("Lesezeichen bereinigt")
        doc.set_toc(toc)
    for name in list(doc.embfile_names()):
        doc.embfile_del(name)
        note("Dateianhänge entfernt")
    return [f"{k}: {v}" for k, v in done.items()]


def leftovers(path: str, terms: list[str], cased=()) -> list[tuple[str, str]]:
    """Kontrolle einer gespeicherten PDF: (Begriff, Fundort) für Begriffe, die noch im Text stehen. Sucht bewusst
    großzügiger als die Schwärzung selbst (Leerzeichen und Trennstriche am Zeilenende sind egal)."""
    pats = []
    for t in {t.strip() for t in terms if t.strip()}:
        words = [re.escape(w) for w in t.split()]
        pats.append((t, re.compile(r"(?<!\w)" + r"\s*".join(words) + r"(?!\w)", re.IGNORECASE)))
    found: dict[str, str] = {}

    def check(text, where):
        if text:
            for t, pat in pats:
                if t not in found and any(t not in cased or m.group()[0].isupper() for m in pat.finditer(text)):
                    found[t] = where

    with fitz.open(path) as doc:
        for page in doc:
            where = f"Seite {page.number + 1}"
            text = page.get_text()
            check(text, where)
            check(dehyphenate(text), where)
            for link in page.get_links():
                check(link.get("uri", ""), f"Link auf Seite {page.number + 1}")
            for w in page.widgets() or []:
                check(str(w.field_value or ""), f"Formularfeld auf Seite {page.number + 1}")
        for e in doc.get_toc():
            check(e[1], "Lesezeichen")
        for v in (doc.metadata or {}).values():
            check(str(v or ""), "Dateieigenschaften")
    return sorted(found.items())


class AnalysisCancelled(Exception):
    """Vom Benutzer abgebrochen."""


_SINGLE = re.compile(r"\d[.,;:)]?|[A-ZÄÖÜ]\.")


def _make_words(raw, is_ocr: bool = True) -> list[Word]:
    """Wortliste einer Seite. Der Rauschfilter gilt nur für gescannte Seiten – echter Text wird vollständig
    übernommen (auch „4“, „M.“ und sehr kleine Schrift)."""
    from .ocr import COLOR_BLOCK
    raw = [(*r[:5], r[5] % COLOR_BLOCK, r[6], r[5] >= COLOR_BLOCK) for r in raw]
    solid: set[tuple] = set()  # OCR-Zeilen mit mindestens einem richtigen Wort
    if is_ocr:
        solid = {(r[5], r[6]) for r in raw if sum(c.isalnum() for c in r[4]) >= 3 and r[3] - r[1] >= 4}
    words = []
    for x0, y0, x1, y1, txt, blk, ln, colored in raw:
        k = norm(txt)
        chars = sum(c.isalnum() for c in txt)
        if not k or not chars:
            continue
        if is_ocr and (y1 - y0) < 4:
            continue
        # einzelne Zeichen aus der OCR nur als Hausnummer („4“) oder Initiale („M.“) neben richtigem Text
        if is_ocr and chars < 2 and not ((blk, ln) in solid and _SINGLE.fullmatch(txt)):
            continue
        words.append(Word(fitz.Rect(x0, y0, x1, y1), txt, k, (blk, ln), colored=colored))
    # Silbentrennung am Zeilenende: "Muster-" + "mann" -> "Mustermann"
    for i in range(len(words) - 1):
        w, nx = words[i], words[i + 1]
        t = w.text.rstrip()
        if (w.line != nx.line and t.endswith("-") and len(t) > 2 and t[-2].isalpha()
                and nx.text[:1].isalpha() and not w.is_cont):
            joined = t[:-1] + nx.text if nx.text[0].islower() else t + nx.text
            w.key, w.cont = norm(joined), i + 1
            nx.is_cont = True
    return words


_HYPHEN = re.compile(r"(\w)-[ \t]*\n[ \t]*([a-zäöüß])")


def _words_text(words: list[Word]) -> str:
    lines, cur, last = [], [], None
    for w in words:
        if last is not None and w.line != last:
            lines.append(" ".join(cur))
            cur = []
        cur.append(w.text)
        last = w.line
    if cur:
        lines.append(" ".join(cur))
    return "\n".join(lines)


def dehyphenate(text: str) -> str:
    return _HYPHEN.sub(r"\1\2", text)


PARALLEL_FROM = 2  # gemessen: 2 Seiten 9 s -> 5,6 s


def _native_words(page) -> list:
    """Wörter der Textebene in Anzeige-Koordinaten (bei gedrehten Seiten umgerechnet, Lesereihenfolge bleibt)."""
    raw = page.get_text("words", sort=True)
    if not page.rotation:
        return raw
    m = page.rotation_matrix
    return [(*(fitz.Rect(w[:4]) * m), *w[4:]) for w in raw]


def _workers(n_pages: int) -> int:
    return max(1, min(n_pages, (os.cpu_count() or 2) - 1, 6))


def analyze(path: str, force_ocr: bool = False, progress=None, parallel: bool = True,
            preprocess: bool = True) -> Analysis:
    """progress(fertig, anzahl) -> False bricht die Analyse ab."""
    from . import ocr
    td = tessdata_dir()
    an = Analysis(path)
    raw: dict[int, tuple[list, bool]] = {}
    blank_pages: set[int] = set()
    ocr_pages: list[int] = []
    vector_pages: set[int] = set()
    with open_doc(path) as doc:
        total = len(doc)
        for page in doc:
            an.sizes.append((page.rect.width, page.rect.height))
            scan = _needs_ocr(page)
            if scan and not td:
                an.unread.append(page.number)
            if td and (force_ocr or scan):
                if scan and not page.get_images():
                    vector_pages.add(page.number)
                if ocr.page_is_blank(page):  # leer: keine OCR, sonst würde Papierrauschen gelesen
                    raw[page.number] = ([], False)
                    blank_pages.add(page.number)
                    continue
                ocr_pages.append(page.number)
            else:
                raw[page.number] = (_native_words(page), False)
        done = len(raw)
        if progress and progress(done, total) is False:
            raise AnalysisCancelled()

        def seq_ocr(pages):
            nonlocal done
            for pno in pages:
                raw[pno] = (ocr.ocr_page(doc[pno], td, OCR_LANG, preprocess)[0], True)
                done += 1
                if progress and progress(done, total) is False:
                    raise AnalysisCancelled()

        # Hilfsprozesse lohnen sich erst ab PARALLEL_FROM Scan-Seiten (ihr Start kostet unter Windows spürbar Zeit)
        if parallel and len(ocr_pages) >= PARALLEL_FROM and _workers(len(ocr_pages)) > 1:
            left = _ocr_parallel(path, ocr_pages, td, preprocess, raw, progress, done, total)
            done = total - len(left)
            seq_ocr(left)
        else:
            seq_ocr(ocr_pages)

    for pno in range(total):
        words_raw, used_ocr = raw[pno]
        words = _make_words(words_raw, used_ocr)
        an.pages.append(PageInfo(words, dehyphenate(_words_text(words)), used_ocr, pno in blank_pages,
                                 pno in vector_pages))
    # Unterschriften: Kandidaten je Seite (Bilder und Tintenflecken auf Scans, kein Text)
    with open_doc(path) as doc:
        for pno, info in enumerate(an.pages):
            if pno in blank_pages:
                continue
            page = doc[pno]
            if not (info.ocr or page.get_images()):
                continue
            for r in signature_rects(page, info.words, info.ocr):
                an.signatures.append((pno, r))
    return an


def _ocr_parallel(path, pages, td, preprocess, raw, progress, done, total) -> list[int]:
    """OCR mehrerer Seiten gleichzeitig in Hilfsprozessen. Gibt nicht erledigte Seiten zurück
    (z. B. wenn Hilfsprozesse nicht starten können) – diese werden danach seriell erkannt."""
    import multiprocessing as mp
    from concurrent.futures import ProcessPoolExecutor, as_completed

    from .ocr import ocr_worker
    left = set(pages)
    try:
        ex = ProcessPoolExecutor(max_workers=_workers(len(pages)), mp_context=mp.get_context("spawn"))
    except Exception:
        return sorted(left)
    try:
        pw = PASSWORDS.get(_key(path))
        futs = [ex.submit(ocr_worker, path, p, td, OCR_LANG, preprocess, pw) for p in pages]
        for f in as_completed(futs):
            pno, words = f.result()
            raw[pno] = (words, True)
            left.discard(pno)
            done += 1
            if progress and progress(done, total) is False:
                for x in futs:
                    x.cancel()
                raise AnalysisCancelled()
    except AnalysisCancelled:
        ex.shutdown(wait=False, cancel_futures=True)
        raise
    except Exception:
        ex.shutdown(wait=False, cancel_futures=True)
        return sorted(left)
    ex.shutdown(wait=True)
    return []


# ---------- einfache Schnittstelle (engine) ----------
def extract_text(path: str, force_ocr: bool = False) -> str:
    return analyze(path, force_ocr).text


def redact(src: str, dst: str, terms: list[str], force_ocr: bool = False, color_of=None) -> int:
    return analyze(src, force_ocr).redact(dst, terms, color_of=color_of)
