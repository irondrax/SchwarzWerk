"""Gemeinsame Schnittstelle für alle Dateitypen."""
from __future__ import annotations

from pathlib import Path

from . import docx_redact, pdf

SUPPORTED = {".pdf": pdf, ".docx": docx_redact, **{e: pdf for e in pdf.IMAGE_EXT}}


def handler(path: str):
    ext = Path(path).suffix.lower()
    if ext not in SUPPORTED:
        raise ValueError(f"Dateityp {ext or '?'} wird nicht unterstützt (PDF, DOCX, JPG, PNG, TIFF).")
    return SUPPORTED[ext]


def output_suffix(path: str) -> str:
    """Bilder werden als PDF gespeichert."""
    ext = Path(path).suffix.lower()
    return ".pdf" if ext in pdf.IMAGE_EXT else ext


def extract_text(path: str, force_ocr: bool = False) -> str:
    h = handler(path)
    return h.extract_text(path, force_ocr=force_ocr) if h is pdf else h.extract_text(path)


def redact(src: str, dst: str, terms: list[str], force_ocr: bool = False) -> int:
    h = handler(src)
    return h.redact(src, dst, terms, force_ocr=force_ocr) if h is pdf else h.redact(src, dst, terms)
