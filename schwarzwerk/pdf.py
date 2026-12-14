"""PDF: Text extrahieren und echte Schwärzung (Inhalt wird entfernt)."""
from __future__ import annotations

import pymupdf as fitz


def extract_text(path: str) -> str:
    with fitz.open(path) as doc:
        return "\n".join(page.get_text() for page in doc)


def _search(page, term: str):
    rects = page.search_for(term)
    # Mehrzeilige Treffer: Zeilenumbrüche/Mehrfach-Leerzeichen tolerieren
    if not rects and ("\n" in term or "  " in term):
        rects = page.search_for(" ".join(term.split()))
        if not rects:
            for part in term.splitlines():
                if part.strip():
                    rects += page.search_for(part.strip())
    return rects


def redact(src: str, dst: str, terms: list[str]) -> int:
    count = 0
    with fitz.open(src) as doc:
        for page in doc:
            for term in sorted(set(terms), key=len, reverse=True):
                for rect in _search(page, term):
                    page.add_redact_annot(rect, fill=(0, 0, 0))
                    count += 1
            page.apply_redactions(images=fitz.PDF_REDACT_IMAGE_PIXELS)
        doc.set_metadata({})
        try:
            doc.del_xml_metadata()
        except Exception:
            pass
        doc.save(dst, garbage=4, deflate=True, clean=True)
    return count
