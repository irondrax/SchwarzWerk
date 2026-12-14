"""PDF: Text extrahieren (inkl. lokaler OCR für Scans) und echte Schwärzung."""
from __future__ import annotations

import os
import sys
from pathlib import Path

import pymupdf as fitz

OCR_LANG = "deu"
OCR_DPI = 300
MIN_TEXT_CHARS = 25  # weniger Text auf einer Seite => als Scan behandeln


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


IMAGE_EXT = {".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp"}


def _open(path: str):
    """PDF öffnen; Bilddateien (Scans/Fotos) werden in ein PDF umgewandelt."""
    if Path(path).suffix.lower() in IMAGE_EXT:
        with fitz.open(path) as img:
            return fitz.open("pdf", img.convert_to_pdf())
    return fitz.open(path)


def _needs_ocr(page) -> bool:
    return len(page.get_text().strip()) < MIN_TEXT_CHARS and bool(page.get_images())


def _textpage(page, force_ocr: bool):
    """Normale Textebene oder – bei Scans – lokale OCR (in MuPDF eingebautes Tesseract)."""
    if (force_ocr or _needs_ocr(page)) and (td := tessdata_dir()):
        return page.get_textpage_ocr(language=OCR_LANG, dpi=OCR_DPI, full=True, tessdata=td), True
    return page.get_textpage(), False


def extract_text(path: str, force_ocr: bool = False) -> str:
    parts = []
    with _open(path) as doc:
        for page in doc:
            tp, _ = _textpage(page, force_ocr)
            parts.append(page.get_text(textpage=tp))
    return "\n".join(parts)


def _search(page, term: str, tp):
    rects = page.search_for(term, textpage=tp)
    if not rects and ("\n" in term or "  " in term):
        rects = page.search_for(" ".join(term.split()), textpage=tp)
        if not rects:
            for part in term.splitlines():
                if part.strip():
                    rects += page.search_for(part.strip(), textpage=tp)
    return rects


def redact(src: str, dst: str, terms: list[str], force_ocr: bool = False) -> int:
    count = 0
    terms = sorted({t for t in terms if t.strip()}, key=len, reverse=True)
    with _open(src) as doc:
        for page in doc:
            tp, ocr = _textpage(page, force_ocr)
            for term in terms:
                for rect in _search(page, term, tp):
                    if ocr:  # OCR-Boxen leicht vergrößern, damit nichts durchscheint
                        rect = fitz.Rect(rect.x0 - 2, rect.y0 - 2, rect.x1 + 2, rect.y1 + 2)
                    page.add_redact_annot(rect, fill=(0, 0, 0))
                    count += 1
            # Bildpixel unter Schwärzungen werden überschrieben (wichtig bei Scans)
            page.apply_redactions(images=fitz.PDF_REDACT_IMAGE_PIXELS)
        doc.set_metadata({})
        try:
            doc.del_xml_metadata()
        except Exception:
            pass
        doc.save(dst, garbage=4, deflate=True, clean=True)
    return count
