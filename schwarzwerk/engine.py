"""Gemeinsame Schnittstelle für alle Dateitypen."""
from __future__ import annotations

import os
import tempfile
from dataclasses import dataclass
from dataclasses import field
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


TEMP_PREFIX = "schwarzwerk_"


def discard_view_pdf(view_pdf: str | None) -> None:
    """Die (ungeschwärzte!) Ansichts-Kopie einer Word-Datei samt Temp-Ordner löschen."""
    if not view_pdf:
        return
    import shutil
    folder = Path(view_pdf).parent
    if folder.name.startswith(TEMP_PREFIX) and Path(tempfile.gettempdir()) in folder.parents:
        shutil.rmtree(folder, ignore_errors=True)


def cleanup_stale_temp(max_age_hours: float = 12) -> int:
    """Reste früherer Sitzungen (z. B. nach Absturz) im Temp-Ordner entfernen. Gibt die Anzahl zurück."""
    import shutil
    import time
    n = 0
    limit = time.time() - max_age_hours * 3600
    for d in Path(tempfile.gettempdir()).glob(TEMP_PREFIX + "*"):
        try:
            if d.is_dir() and d.stat().st_mtime < limit:
                shutil.rmtree(d, ignore_errors=True)
                n += 1
        except OSError:
            continue
    return n


def docx_to_pdf(path: str) -> str | None:
    """Word-Datei mit lokal installiertem Microsoft Word in ein temporäres PDF umwandeln (nur Ansicht).
    Ohne Word (oder außerhalb von Windows) -> None."""
    if os.name != "nt":
        return None
    try:
        import pythoncom
        import win32com.client
    except ImportError:
        return None
    out = os.path.join(tempfile.mkdtemp(prefix=TEMP_PREFIX), Path(path).stem + ".pdf")
    pythoncom.CoInitialize()
    word = None
    try:
        word = win32com.client.DispatchEx("Word.Application")
        word.Visible = False
        word.DisplayAlerts = 0
        doc = word.Documents.Open(str(Path(path).resolve()), ReadOnly=True, AddToRecentFiles=False)
        doc.SaveAs2(out, FileFormat=17)  # wdFormatPDF
        doc.Close(False)
        return out
    except Exception:
        return None
    finally:
        if word is not None:
            try:
                word.Quit()
            except Exception:
                pass
        pythoncom.CoUninitialize()


@dataclass
class Document:
    path: str
    text: str
    view_pdf: str | None          # Datei für die Seitenansicht (None = nur Textansicht)
    analysis: pdf.Analysis | None  # Wortpositionen der Seitenansicht

    @property
    def is_pdf_like(self) -> bool:
        return handler(self.path) is pdf

    sig_terms: list = field(default_factory=list)  # Unterschrifts-Kandidaten bei Word-Dateien

    def signature_terms(self) -> list[str]:
        if self.analysis is not None:
            return self.analysis.signature_terms()
        return list(self.sig_terms)

    def boxes(self, terms: list[str]):
        return self.analysis.find_boxes(terms) if self.analysis else []

    def redact(self, dst: str, terms: list[str], areas=None, color_of=None, area_color: str = "#000000") -> int:
        if self.is_pdf_like:
            return self.analysis.redact(dst, terms, areas, color_of, area_color)
        return docx_redact.redact(self.path, dst, terms, color_of)


def load(path: str, force_ocr: bool = False, progress=None, cached: dict | None = None) -> Document:
    """Dokument lesen. cached = gespeichertes Analyse-Ergebnis (PDF/Scan): dann keine erneute Texterkennung."""
    h = handler(path)
    if h is pdf:
        if cached:
            an = pdf.Analysis.from_dict(path, cached)
        else:
            an = pdf.analyze(path, force_ocr, progress)
        return Document(path, an.text, path, an)
    text = docx_redact.extract_text(path)
    view = docx_to_pdf(path)
    an = pdf.analyze(view) if view else None
    import docx as _docx
    sig = docx_redact.signature_terms(_docx.Document(path))
    return Document(path, text, view, an, sig_terms=sig)


def extract_text(path: str, force_ocr: bool = False) -> str:
    h = handler(path)
    return h.extract_text(path, force_ocr=force_ocr) if h is pdf else h.extract_text(path)


def redact(src: str, dst: str, terms: list[str], force_ocr: bool = False, color_of=None) -> int:
    h = handler(src)
    if h is pdf:
        return h.redact(src, dst, terms, force_ocr=force_ocr, color_of=color_of)
    return h.redact(src, dst, terms, color_of=color_of)
