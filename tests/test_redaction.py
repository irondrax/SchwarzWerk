import docx
import pymupdf as fitz
import pytest

from schwarzwerk import detect, engine
from schwarzwerk.offline import NetworkBlockedError, block_network

SAMPLE = (
    "Sehr geehrter Herr Max Mustermann,\n"
    "Anschrift: Hauptstraße 12, 10115 Berlin\n"
    "Telefon: +49 30 1234567, Mobil 0171/9876543\n"
    "E-Mail: max.mustermann@example.de\n"
    "IBAN: DE89 3704 0044 0532 0130 00\n"
    "Geboren am 01.02.1980\n"
)
SECRETS = ["Mustermann", "Hauptstraße 12", "10115 Berlin", "1234567", "9876543",
           "max.mustermann@example.de", "DE89 3704", "01.02.1980"]


def terms_of(text):
    return [f.text for f in detect.detect(text)]


def test_detect_finds_all():
    found = " | ".join(terms_of(SAMPLE))
    for s in SECRETS:
        assert s in found, (s, found)


def test_pdf_redaction_removes_text(tmp_path):
    src, dst = tmp_path / "a.pdf", tmp_path / "b.pdf"
    doc = fitz.open()
    page = doc.new_page()
    page.insert_text((50, 72), SAMPLE, fontsize=11)
    doc.set_metadata({"author": "Max Mustermann"})
    doc.save(src)
    text = engine.extract_text(str(src))
    n = engine.redact(str(src), str(dst), terms_of(text))
    assert n > 0
    out = engine.extract_text(str(dst))
    for s in SECRETS:
        assert s not in out
    assert "Telefon" in out
    with fitz.open(dst) as d:
        assert not d.metadata.get("author")


def test_docx_redaction(tmp_path):
    src, dst = tmp_path / "a.docx", tmp_path / "b.docx"
    d = docx.Document()
    for line in SAMPLE.splitlines():
        p = d.add_paragraph()
        half = len(line) // 2  # Text über mehrere Runs verteilt
        p.add_run(line[:half]).bold = True
        p.add_run(line[half:])
    d.add_table(rows=1, cols=1).cell(0, 0).text = "Kontakt: max.mustermann@example.de"
    d.core_properties.author = "Max Mustermann"
    d.save(src)
    engine.redact(str(src), str(dst), terms_of(engine.extract_text(str(src))))
    out = engine.extract_text(str(dst))
    for s in SECRETS:
        assert s not in out
    assert "Telefon" in out and "█" in out
    assert docx.Document(dst).core_properties.author == ""


def test_network_blocked():
    import socket
    block_network()
    with pytest.raises(NetworkBlockedError):
        socket.create_connection(("example.com", 80))


def _make_scan(path, dpi=200):
    """Simulierter Scan: Seite nur als Bild, ohne Textebene."""
    d = fitz.open()
    p = d.new_page()
    p.insert_text((50, 72), SAMPLE, fontsize=12)
    pix = p.get_pixmap(dpi=dpi)
    s = fitz.open()
    sp = s.new_page(width=p.rect.width, height=p.rect.height)
    sp.insert_image(sp.rect, pixmap=pix)
    s.save(path)
    return pix


def _ocr_check(src, dst):
    text = engine.extract_text(str(src))
    assert "Mustermann" in text  # OCR hat gelesen
    engine.redact(str(src), str(dst), terms_of(text))
    out = engine.extract_text(str(dst), force_ocr=True)  # Ergebnis erneut per OCR lesen
    for s in SECRETS:
        assert s not in out, s
    assert "Telefon" in out


def test_scanned_pdf_ocr(tmp_path):
    from schwarzwerk import pdf
    assert pdf.ocr_available()
    _make_scan(tmp_path / "scan.pdf")
    _ocr_check(tmp_path / "scan.pdf", tmp_path / "out.pdf")


def test_image_file_ocr(tmp_path):
    pix = _make_scan(tmp_path / "scan.pdf")
    pix.save(tmp_path / "scan.png")
    assert engine.output_suffix(str(tmp_path / "scan.png")) == ".pdf"
    _ocr_check(tmp_path / "scan.png", tmp_path / "out.pdf")
