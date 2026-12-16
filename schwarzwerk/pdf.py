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
        data = _image_upright(path)
        with (fitz.open(stream=data, filetype="png") if data else fitz.open(path)) as img:
            return fitz.open("pdf", img.convert_to_pdf())
    doc = fitz.open(stream=Path(path).read_bytes(), filetype="pdf") if in_memory else fitz.open(path)
    if doc.needs_pass:
        pw = password if password is not None else PASSWORDS.get(_key(path))
        if not pw or not doc.authenticate(pw):
            doc.close()
            raise PasswordRequired(f"{Path(path).name} ist passwortgeschützt.")
    return doc


def _image_upright(path: str) -> bytes | None:
    """Handy-Fotos: EXIF-Drehung anwenden (sonst liegt die Seite quer und die OCR scheitert)."""
    try:
        from PySide6.QtCore import QBuffer, QIODevice
        from PySide6.QtGui import QImageReader
    except ImportError:
        return None
    r = QImageReader(path)
    r.setAutoTransform(True)
    if r.transformation().value == 0:  # keine Drehung nötig
        return None
    img = r.read()
    if img.isNull():
        return None
    buf = QBuffer()
    buf.open(QIODevice.WriteOnly)
    img.save(buf, "PNG")
    return bytes(buf.data())


def _needs_ocr(page) -> bool:
    """Scan-Seite? Wenig Text, oder ein großes Bild mit nur wenig echtem Text darüber
    (z. B. gedruckte Kopfzeile + eingescannter Inhalt)."""
    if not page.get_images():
        return False
    n = len(page.get_text().strip())
    if n < MIN_TEXT_CHARS:
        return True
    area = abs(page.rect)
    covered = 0.0
    for info in page.get_image_info():
        covered += abs(fitz.Rect(info["bbox"]) & page.rect)
    return area > 0 and covered / area > 0.6 and n < 300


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


@dataclass
class PageInfo:
    words: list[Word]
    text: str
    ocr: bool
    blank: bool = False


@dataclass
class Box:
    page: int
    rect: fitz.Rect
    term: str
    color: str = "#000000"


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
            r = fitz.Rect(info["bbox"]) & page.rect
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
            if _sig_shape_ok(r.width, r.height, pw, ph) and 0.03 <= n / area <= 0.5:
                rects.append(r)
    return _dedupe(sorted(rects, key=lambda r: (r.y0, r.x0)))


SIG_PREFIX = "Unterschrift "


@dataclass
class Analysis:
    """Einmal gelesenes Dokument (inkl. OCR-Ergebnis) – Grundlage für Vorschau und Schwärzung."""
    path: str
    pages: list[PageInfo] = field(default_factory=list)
    cleanup: list[str] = field(default_factory=list)
    signatures: list[tuple[int, fitz.Rect]] = field(default_factory=list)  # Kandidaten: (Seite, Rechteck)

    sizes: list[tuple[float, float]] = field(default_factory=list)

    def signature_terms(self) -> list[str]:
        return [f"{SIG_PREFIX}{k + 1}" for k in range(len(self.signatures))]

    # ---------- Zwischenstand (Weitermachen ohne erneute Texterkennung) ----------
    def to_dict(self) -> dict:
        def r(x):
            return [round(v, 3) for v in (x.x0, x.y0, x.x1, x.y1)]
        return {
            "pages": [{"text": p.text, "ocr": p.ocr, "blank": p.blank,
                       "words": [[*r(w.rect), w.text, w.key, list(w.line), w.cont, w.is_cont] for w in p.words]}
                      for p in self.pages],
            "sizes": [list(s) for s in self.sizes],
            "signatures": [[pno, *r(rect)] for pno, rect in self.signatures],
        }

    @classmethod
    def from_dict(cls, path: str, data: dict) -> "Analysis":
        an = cls(path)
        for p in data.get("pages", []):
            words = [Word(fitz.Rect(w[0], w[1], w[2], w[3]), w[4], w[5], tuple(w[6]), w[7], w[8])
                     for w in p.get("words", [])]
            an.pages.append(PageInfo(words, p.get("text", ""), bool(p.get("ocr")), bool(p.get("blank"))))
        an.sizes = [tuple(s) for s in data.get("sizes", [])]
        an.signatures = [(int(s[0]), fitz.Rect(s[1], s[2], s[3], s[4])) for s in data.get("signatures", [])]
        return an

    @property
    def text(self) -> str:
        return "\n".join(p.text for p in self.pages)

    @property
    def ocr_used(self) -> bool:
        return any(p.ocr for p in self.pages)

    # ---------- Fundstellen ----------
    def find_boxes(self, terms: list[str], color_of=None) -> list[Box]:
        """Nur vollständige Wörter/Wortfolgen – niemals Buchstaben mitten in einem Wort."""
        boxes: list[Box] = []
        terms = sorted({t.strip() for t in terms if t.strip()}, key=len, reverse=True)
        tok_terms = [(t, [k for k in (norm(x) for x in t.split()) if k]) for t in terms]
        for pno, page in enumerate(self.pages):
            seq = [i for i, w in enumerate(page.words) if not w.is_cont]  # Trennungs-Reste überspringen
            keys = [page.words[i].key for i in seq]
            index: dict[str, list[int]] = {}
            for pos, k in enumerate(keys):
                index.setdefault(k, []).append(pos)
            used: set[int] = set()
            for term, toks in tok_terms:
                if not toks:
                    continue
                n = len(toks)
                hits: list[list[int]] = []
                for pos in index.get(toks[0], ()):
                    if keys[pos:pos + n] == toks and not used.intersection(range(pos, pos + n)):
                        hits.append(list(range(pos, pos + n)))
                # Wort enthält den Begriff an Wortgrenzen (z. B. "Tel:0171/123456" oder "max@x.de,")
                if n == 1 and len(toks[0]) >= 5:
                    pat = re.compile(r"(?<!\w)" + re.escape(toks[0]) + r"(?!\w)")
                    for pos, k in enumerate(keys):
                        if pos not in used and k != toks[0] and toks[0] in k and pat.search(k):
                            hits.append([pos])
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
               color_of=None, area_color: str = "#000000") -> int:
        boxes = self.find_boxes(terms, color_of)
        for pno, rect in areas or []:
            boxes.append(Box(pno, fitz.Rect(rect), "Bereich", area_color))
        with open_doc(self.path) as doc:
            for b in boxes:
                doc[b.page].add_redact_annot(b.rect, fill=hex_rgb(b.color))
            for page in doc:
                # Text darunter wird gelöscht, Bildpixel werden überschrieben (wichtig bei Scans)
                page.apply_redactions(images=fitz.PDF_REDACT_IMAGE_PIXELS)
            self.cleanup = clean_hidden(doc, terms)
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
                os.replace(tmp, dst)
            finally:
                if os.path.exists(tmp):
                    os.remove(tmp)
        return len(boxes)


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


class AnalysisCancelled(Exception):
    """Vom Benutzer abgebrochen."""


def _make_words(raw) -> list[Word]:
    words = []
    for x0, y0, x1, y1, txt, blk, ln, *_ in raw:
        k = norm(txt)
        # Rauschfilter: Fetzen ohne echte Zeichen oder winzig verworfen
        if sum(c.isalnum() for c in txt) < 2 or (y1 - y0) < 4:
            continue
        if k:
            words.append(Word(fitz.Rect(x0, y0, x1, y1), txt, k, (blk, ln)))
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
    with open_doc(path) as doc:
        total = len(doc)
        for page in doc:
            an.sizes.append((page.rect.width, page.rect.height))
            if td and (force_ocr or _needs_ocr(page)):
                if ocr.page_is_blank(page):  # leer: keine OCR, sonst würde Papierrauschen gelesen
                    raw[page.number] = ([], False)
                    blank_pages.add(page.number)
                    continue
                ocr_pages.append(page.number)
            else:
                raw[page.number] = (page.get_text("words", sort=True), False)
        done = len(raw)
        if progress and progress(done, total) is False:
            raise AnalysisCancelled()

        def seq_ocr(pages):
            nonlocal done
            for pno in pages:
                page = doc[pno]
                if page.rotation:  # gedrehte Seiten: bewährter Weg ohne eigene Aufbereitung
                    tp = page.get_textpage_ocr(language=OCR_LANG, dpi=OCR_DPI, full=True, tessdata=td)
                    raw[pno] = (page.get_text("words", textpage=tp, sort=True), True)
                else:
                    raw[pno] = (ocr.ocr_page(page, td, OCR_LANG, preprocess)[0], True)
                done += 1
                if progress and progress(done, total) is False:
                    raise AnalysisCancelled()

        pool_pages = [p for p in ocr_pages if not doc[p].rotation]
        # Hilfsprozesse lohnen sich erst ab 3 Scan-Seiten (ihr Start kostet unter Windows spürbar Zeit)
        if parallel and len(pool_pages) >= 3 and _workers(len(pool_pages)) > 1:
            left = _ocr_parallel(path, pool_pages, td, preprocess, raw, progress, done, total)
            done = total - len(ocr_pages) + (len(pool_pages) - len(left)) + 0
            seq_ocr([p for p in ocr_pages if p not in pool_pages] + left)
        else:
            seq_ocr(ocr_pages)

    for pno in range(total):
        words_raw, used_ocr = raw[pno]
        words = _make_words(words_raw)
        an.pages.append(PageInfo(words, dehyphenate(_words_text(words)), used_ocr, pno in blank_pages))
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
