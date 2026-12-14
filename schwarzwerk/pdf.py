"""PDF: Text extrahieren (inkl. lokaler OCR für Scans), Fundstellen auf ganze Wörter abbilden,
echte Schwärzung (Text und Bildpixel werden entfernt)."""
from __future__ import annotations

import os
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

import pymupdf as fitz

OCR_LANG = "deu"
OCR_DPI = 300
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


def open_doc(path: str):
    """PDF öffnen; Bilddateien (Scans/Fotos) werden in ein PDF umgewandelt."""
    if Path(path).suffix.lower() in IMAGE_EXT:
        with fitz.open(path) as img:
            return fitz.open("pdf", img.convert_to_pdf())
    return fitz.open(path)


def _needs_ocr(page) -> bool:
    return len(page.get_text().strip()) < MIN_TEXT_CHARS and bool(page.get_images())


def norm(word: str) -> str:
    return word.strip(_EDGE).casefold()


@dataclass
class Word:
    rect: fitz.Rect
    text: str
    key: str  # normalisiert
    line: tuple  # (block, line) – für zeilenweise Boxen


@dataclass
class PageInfo:
    words: list[Word]
    text: str
    ocr: bool


@dataclass
class Box:
    page: int
    rect: fitz.Rect
    term: str


@dataclass
class Analysis:
    """Einmal gelesenes Dokument (inkl. OCR-Ergebnis) – Grundlage für Vorschau und Schwärzung."""
    path: str
    pages: list[PageInfo] = field(default_factory=list)
    sizes: list[tuple[float, float]] = field(default_factory=list)

    @property
    def text(self) -> str:
        return "\n".join(p.text for p in self.pages)

    @property
    def ocr_used(self) -> bool:
        return any(p.ocr for p in self.pages)

    # ---------- Fundstellen ----------
    def find_boxes(self, terms: list[str]) -> list[Box]:
        """Nur vollständige Wörter/Wortfolgen – niemals Buchstaben mitten in einem Wort."""
        boxes: list[Box] = []
        terms = sorted({t.strip() for t in terms if t.strip()}, key=len, reverse=True)
        for pno, page in enumerate(self.pages):
            used: set[int] = set()
            keys = [w.key for w in page.words]
            for term in terms:
                toks = [norm(t) for t in term.split()]
                toks = [t for t in toks if t]
                if not toks:
                    continue
                n = len(toks)
                hit_idx: list[list[int]] = []
                for i in range(len(keys) - n + 1):
                    if keys[i:i + n] == toks and not used.intersection(range(i, i + n)):
                        hit_idx.append(list(range(i, i + n)))
                # Wort enthält den Begriff an Wortgrenzen (z. B. "Tel:0171/123456" oder "max@x.de,")
                if n == 1 and len(toks[0]) >= 5:
                    pat = re.compile(r"(?<!\w)" + re.escape(toks[0]) + r"(?!\w)")
                    for i, k in enumerate(keys):
                        if i not in used and k != toks[0] and pat.search(k):
                            hit_idx.append([i])
                for idx in hit_idx:
                    used.update(idx)
                    boxes.extend(self._line_boxes(pno, page, idx, term))
        return boxes

    def _line_boxes(self, pno: int, page: PageInfo, idx: list[int], term: str) -> list[Box]:
        out: dict[tuple, fitz.Rect] = {}
        for i in idx:
            w = page.words[i]
            r = fitz.Rect(w.rect)
            if page.ocr:
                r = fitz.Rect(r.x0 - PAD_X, r.y0 - PAD_Y, r.x1 + PAD_X, r.y1 + PAD_Y)
            out[w.line] = out[w.line] | r if w.line in out else r
        return [Box(pno, r, term) for r in out.values()]

    # ---------- Schwärzen ----------
    def redact(self, dst: str, terms: list[str], areas: list[tuple[int, fitz.Rect]] | None = None) -> int:
        boxes = self.find_boxes(terms)
        for pno, rect in areas or []:
            boxes.append(Box(pno, fitz.Rect(rect), "Bereich"))
        with open_doc(self.path) as doc:
            for b in boxes:
                doc[b.page].add_redact_annot(b.rect, fill=(0, 0, 0))
            for page in doc:
                # Text darunter wird gelöscht, Bildpixel werden überschrieben (wichtig bei Scans)
                page.apply_redactions(images=fitz.PDF_REDACT_IMAGE_PIXELS)
            doc.set_metadata({})
            try:
                doc.del_xml_metadata()
            except Exception:
                pass
            doc.save(dst, garbage=4, deflate=True, clean=True)
        return len(boxes)


class AnalysisCancelled(Exception):
    """Vom Benutzer abgebrochen."""


def analyze(path: str, force_ocr: bool = False, progress=None) -> Analysis:
    """progress(seite, anzahl) -> False bricht die Analyse ab."""
    td = tessdata_dir()
    an = Analysis(path)
    with open_doc(path) as doc:
        for pno, page in enumerate(doc):
            if progress and progress(pno + 1, len(doc)) is False:
                raise AnalysisCancelled()
            use_ocr = bool(td) and (force_ocr or _needs_ocr(page))
            tp = (page.get_textpage_ocr(language=OCR_LANG, dpi=OCR_DPI, full=True, tessdata=td)
                  if use_ocr else page.get_textpage())
            words = []
            for x0, y0, x1, y1, txt, blk, ln, _wn in page.get_text("words", textpage=tp, sort=True):
                k = norm(txt)
                if k:
                    words.append(Word(fitz.Rect(x0, y0, x1, y1), txt, k, (blk, ln)))
            an.pages.append(PageInfo(words, page.get_text(textpage=tp), use_ocr))
            an.sizes.append((page.rect.width, page.rect.height))
    return an


# ---------- einfache Schnittstelle (engine) ----------
def extract_text(path: str, force_ocr: bool = False) -> str:
    return analyze(path, force_ocr).text


def redact(src: str, dst: str, terms: list[str], force_ocr: bool = False) -> int:
    return analyze(src, force_ocr).redact(dst, terms)
