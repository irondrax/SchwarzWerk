"""Texterkennung: Bildaufbereitung, Begradigen, Silbentrennung, OCR-Verwechsler."""
import os
import sys

import numpy as np
import pymupdf as fitz
import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "tools"))
from schwarzwerk import detect, ocr, pdf  # noqa: E402

pytestmark = pytest.mark.skipif(not pdf.ocr_available(), reason="keine OCR-Sprachdaten")


def _scan(tmp_path, kind):
    import ocr_benchmark as bench
    path = str(tmp_path / "scan.pdf")
    bench.make_scan(kind, path)
    return path, bench


def test_skewed_shadow_noise_scan_is_read_and_redacted(tmp_path):
    path, bench = _scan(tmp_path, "skew shadow noise")
    an = pdf.analyze(path)
    assert an.ocr_used
    for s in ("Lukas Brenner", "0761/4455667", "79098 Freiburg"):
        assert s in " ".join(an.text.split())
    out = str(tmp_path / "out.pdf")
    an.redact(out, ["Lukas Brenner", "0761/4455667"])
    again = " ".join(pdf.analyze(out).text.split())
    assert "Brenner" not in again and "4455667" not in again
    assert "Bericht" in again and "Kessler" in again and "Rückfragen" in again  # Nachbarwörter bleiben


def test_skew_estimate_and_rotation_roundtrip():
    img = np.full((800, 1000), 255, np.uint8)
    for y in range(100, 700, 40):
        img[y:y + 12, 100:900] = 0
    tilted = ocr.rotate(img, 4.0)
    est = ocr.estimate_skew(tilted)
    assert abs(abs(est) - 4.0) < 0.3
    assert abs(ocr.estimate_skew(ocr.rotate(tilted, est))) < 0.5


def test_hyphenation_join(tmp_path):
    d = fitz.open()
    p = d.new_page()
    p.insert_text((50, 72), "Ansprechpartner ist Herr Muster-", fontsize=12)
    p.insert_text((50, 90), "mann aus Berlin.", fontsize=12)
    d.save(tmp_path / "h.pdf")
    an = pdf.analyze(str(tmp_path / "h.pdf"))
    assert "Mustermann" in an.text
    boxes = an.find_boxes(["Mustermann"])
    assert len(boxes) == 2  # beide Zeilenteile werden geschwärzt
    an.redact(str(tmp_path / "o.pdf"), ["Mustermann"])
    out = pdf.extract_text(str(tmp_path / "o.pdf"))
    assert "Muster" not in out and "mann aus" not in out and "Berlin" in out


def test_ocr_digit_confusions():
    t = "Tel. O761/445S667, geb. 12.O3.2021 in 79O98 Freiburg. Sie lebt gut."
    cats = {f.category: f.text for f in detect.detect(t, use_ner=False)}
    assert cats["TELEFON"] == "O761/445S667"
    assert cats["DATUM"] == "12.O3.2021"
    assert cats["ORT"] == "79O98 Freiburg"
    assert detect.ocr_digit_fix("Sie lebt gut") == "Sie lebt gut"


def test_parallel_equals_serial(tmp_path):
    path, _ = _scan(tmp_path, "")
    src = fitz.open(path)
    d = fitz.open()
    for _ in range(3):
        d.insert_pdf(src)
    multi = str(tmp_path / "m.pdf")
    d.save(multi)
    a = pdf.analyze(multi, parallel=False).text
    b = pdf.analyze(multi, parallel=True).text
    assert a == b and "Albers" in a


def test_blank_noise_pages_produce_no_findings(tmp_path):
    """Leere Scan-Seiten (nur Papierrauschen) dürfen keine Treffer und keine Balken erzeugen."""
    rng = np.random.default_rng(3)
    d = fitz.open()
    for _ in range(3):
        img = np.clip(245 + rng.normal(0, 6, (1200, 900)), 0, 255).astype(np.uint8)
        p = d.new_page(width=595, height=842)
        p.insert_image(p.rect, stream=fitz.Pixmap(fitz.csGRAY, 900, 1200, img.tobytes(), 0).tobytes("png"))
    path = str(tmp_path / "leer.pdf")
    d.save(path)
    an = pdf.analyze(path, parallel=False)
    assert all(p.blank for p in an.pages)
    assert all(not p.words for p in an.pages)
    assert detect.detect(an.text, use_ner=False) == []


def test_entity_filter_rejects_noise():
    assert not detect._plausible_entity("EEE")
    assert not detect._plausible_entity("ADE Ka SON")
    assert not detect._plausible_entity("Sk\nen")
    assert detect._plausible_entity("Lukas Brenner")
    assert detect._plausible_entity("Uniklinik Freiburg")


def _scan_with_signature(path):
    """Scan (nur Bild): Textzeile und eine geschwungene Unterschrift darunter."""
    import pymupdf as f
    img = np.full((1170, 827), 250, np.uint8)
    t = np.linspace(0, 1, 400)
    px, py = (120 + 500 * t).astype(int), (950 + 50 * np.sin(t * 9) - 30 * t).astype(int)
    for x, y in zip(px, py):
        img[max(0, y - 3):y + 3, max(0, x - 3):x + 3] = 25
    d = f.open()
    p = d.new_page(width=595, height=842)
    p.insert_image(p.rect, pixmap=f.Pixmap(f.csGRAY, 827, 1170, img.tobytes(), 0))
    d.save(path)


def test_signature_candidate_on_scan(tmp_path):
    path = str(tmp_path / "unterschrift.pdf")
    _scan_with_signature(path)
    an = pdf.analyze(path, parallel=False)
    assert an.signature_terms() == ["Unterschrift 1"]
    (pno, rect) = an.signatures[0]
    assert pno == 0 and 60 < rect.x0 < 120 and rect.height > 20  # Punkte, nicht Pixel
    out = str(tmp_path / "out.pdf")
    an.redact(out, ["Unterschrift 1"], color_of=lambda t: "#000000")
    with pdf.fitz.open(out) as d:
        pix = d[0].get_pixmap(dpi=72, clip=rect)
        dark = sum(1 for i in range(0, len(pix.samples), 3) if pix.samples[i] < 60)
        assert dark / (pix.width * pix.height) > 0.9  # Bereich ist geschwärzt, kein Strich mehr sichtbar


def test_word_signature_picture_is_replaced(tmp_path):
    import io
    import docx as dx
    from docx.shared import Cm
    from schwarzwerk import docx_redact
    png = io.BytesIO()
    img = np.full((120, 400), 255, np.uint8)
    for x in range(20, 380):
        img[60 + int(20 * np.sin(x / 30)), x] = 0
    png.write(fitz.Pixmap(fitz.csGRAY, 400, 120, img.tobytes(), 0).tobytes("png"))
    d = dx.Document()
    d.add_paragraph("Hallo")
    d.add_paragraph().add_run().add_picture(io.BytesIO(png.getvalue()), width=Cm(5), height=Cm(1.5))
    src, out = tmp_path / "s.docx", tmp_path / "o.docx"
    d.save(src)
    assert docx_redact.signature_terms(dx.Document(src)) == ["Unterschrift 1"]
    docx_redact.redact(str(src), str(out), ["Unterschrift 1"], lambda t: "#c92a2a")
    part = docx_redact.signature_pictures(dx.Document(out))[0][0]
    assert fitz.Pixmap(part.blob).pixel(3, 3)[:3] == (201, 42, 42)


def test_colored_signature_over_text(tmp_path):
    """Blaue Unterschrift über schwarzem Text: der Text wird wieder lesbar, die Unterschrift wird als
    Ganzes geschwärzt – auch der Datumsbereich darunter."""
    S = tmp_path
    d = fitz.open()
    p = d.new_page(width=595, height=842)
    p.insert_text((60, 120), "Dürger Str. 165", fontsize=16)
    p.insert_text((60, 150), "Hamburg, geb.: 12.03.1980", fontsize=16)
    pix = p.get_pixmap(dpi=200, alpha=False)
    a = np.frombuffer(pix.samples, np.uint8).reshape(pix.height, pix.stride)[:, :pix.width * 3]
    a = a.reshape(pix.height, pix.width, 3).copy()
    k = 200 / 72
    t = np.linspace(0, 1, 1400)
    xs = ((150 + 300 * t + 40 * np.cos(t * 40)) * k).astype(int)
    ys = ((140 + 14 * np.sin(t * 40) + 40 * t) * k).astype(int)
    for x, y in zip(xs, ys):
        a[max(0, y - 4):y + 4, max(0, x - 4):x + 4] = (30, 60, 200)
    o = fitz.open()
    q = o.new_page(width=595, height=842)
    q.insert_image(q.rect, pixmap=fitz.Pixmap(fitz.csRGB, pix.width, pix.height, a.tobytes(), 0))
    path = str(S / "blau.pdf")
    o.save(path)
    an = pdf.analyze(path, parallel=False)
    assert an.signatures, "blaue Unterschrift nicht erkannt"
    assert "Hamburg" in an.text  # Text unter der Tinte bleibt lesbar
    (pno, rect) = an.signatures[0]
    date_area = fitz.Rect(330, 135, 420, 155)  # "12.03.1980" ungefähr
    assert (rect & date_area).get_area() > 0.5 * date_area.get_area()
