"""Gemeinsame Schnittstelle für alle Dateitypen."""
from __future__ import annotations

import os
import tempfile
from dataclasses import dataclass
from dataclasses import field
from pathlib import Path

from . import docx_redact, pdf
from .session import file_sha256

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
    ok = False
    pythoncom.CoInitialize()
    word = None
    try:
        word = win32com.client.DispatchEx("Word.Application")
        word.Visible = False
        word.DisplayAlerts = 0
        doc = word.Documents.Open(str(Path(path).resolve()), ReadOnly=True, AddToRecentFiles=False)
        doc.SaveAs2(out, FileFormat=17)  # wdFormatPDF
        doc.Close(False)
        ok = os.path.isfile(out)
        return out if ok else None
    except Exception:
        return None
    finally:
        if word is not None:
            try:
                word.Quit()
            except Exception:
                pass
        pythoncom.CoUninitialize()
        if not ok:
            discard_view_pdf(out)  # auch nach einem Fehler nichts im Temp-Ordner zurücklassen


class DocumentChanged(Exception):
    """Das Original wurde nach der Analyse verändert: die gefundenen Positionen passen nicht mehr."""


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
    sha256: str = ""  # Prüfsumme des Originals zum Zeitpunkt der Analyse

    def signature_terms(self) -> list[str]:
        """Word: immer die Bilder der Datei selbst – nach deren Nummern wird auch geschwärzt."""
        if self.is_pdf_like and self.analysis is not None:
            return self.analysis.signature_terms()
        return list(self.sig_terms)

    def scan_spans(self) -> list[tuple[int, int]]:
        return self.analysis.scan_spans() if self.is_pdf_like and self.analysis else []

    def boxes(self, terms: list[str], cased=()):
        return self.analysis.find_boxes(terms, cased=cased) if self.analysis else []

    def redact(self, dst: str, terms: list[str], areas=None, color_of=None, area_color: str = "#000000",
               cased=()) -> int:
        if self.sha256 and file_sha256(self.path) != self.sha256:
            raise DocumentChanged(f"„{Path(self.path).name}“ wurde seit der Analyse verändert.")
        if self.is_pdf_like:
            return self.analysis.redact(dst, terms, areas, color_of, area_color, cased)
        return docx_redact.redact(self.path, dst, terms, color_of, cased)


def load(path: str, force_ocr: bool = False, progress=None, cached: dict | None = None) -> Document:
    """Dokument lesen. cached = gespeichertes Analyse-Ergebnis (PDF/Scan): dann keine erneute Texterkennung."""
    h = handler(path)
    sha = file_sha256(path)
    if h is pdf:
        if cached:
            an = pdf.Analysis.from_dict(path, cached)
        else:
            an = pdf.analyze(path, force_ocr, progress)
        return Document(path, an.text, path, an, sha256=sha)
    text = docx_redact.extract_text(path)
    import docx as _docx
    pics = docx_redact.signature_pictures(_docx.Document(path))
    view = docx_to_pdf(path)
    try:
        an = pdf.analyze(view) if view else None
    except BaseException:
        discard_view_pdf(view)
        raise
    if an is not None and not _same_signatures(an, pics):
        an.signatures = []  # Zuordnung unklar: lieber kein Balken in der Vorschau als einer an der falschen Stelle
    return Document(path, text, view, an, sig_terms=[f"{pdf.SIG_PREFIX}{k + 1}" for k in range(len(pics))],
                    sha256=sha)


def _same_signatures(an: pdf.Analysis, pics: list) -> bool:
    """Gehören die Bilder der Vorschau in gleicher Reihenfolge zu denen der Word-Datei? (Vergleich der Größen)"""
    if len(an.signatures) != len(pics):
        return False
    cm = 72 / 2.54
    return all(abs(r.width - w * cm) <= 0.15 * w * cm + 3 and abs(r.height - h * cm) <= 0.15 * h * cm + 3
               for (_p, r), (_part, w, h) in zip(an.signatures, pics))


def verify(path: str, terms: list[str], cased=()) -> list[tuple[str, str]]:
    """Kontrolle nach dem Speichern: (Begriff, Fundort) für alles, was in der Datei noch als Text steht.
    Grenze: Bei Scans wird nur die Textebene geprüft, nicht der Bildinhalt."""
    terms = [t for t in terms if not t.startswith(pdf.SIG_PREFIX)]
    if not terms:
        return []
    return (pdf if handler(path) is pdf else docx_redact).leftovers(path, terms, cased)


def extract_text(path: str, force_ocr: bool = False) -> str:
    h = handler(path)
    return h.extract_text(path, force_ocr=force_ocr) if h is pdf else h.extract_text(path)


def redact(src: str, dst: str, terms: list[str], force_ocr: bool = False, color_of=None) -> int:
    h = handler(src)
    if h is pdf:
        return h.redact(src, dst, terms, force_ocr=force_ocr, color_of=color_of)
    return h.redact(src, dst, terms, color_of=color_of)
