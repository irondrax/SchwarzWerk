"""Gemeinsame Schnittstelle für alle Dateitypen."""
from __future__ import annotations

from pathlib import Path

from . import docx_redact, pdf

SUPPORTED = {".pdf": pdf, ".docx": docx_redact}


def handler(path: str):
    ext = Path(path).suffix.lower()
    if ext not in SUPPORTED:
        raise ValueError(f"Dateityp {ext or '?'} wird nicht unterstützt (PDF, DOCX).")
    return SUPPORTED[ext]


def extract_text(path: str) -> str:
    return handler(path).extract_text(path)


def redact(src: str, dst: str, terms: list[str]) -> int:
    return handler(src).redact(src, dst, terms)
