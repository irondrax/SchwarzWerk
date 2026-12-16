import os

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
    assert "Sehr geehrter Herr" in out and "Geboren" in out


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


PARTIAL = "Der Vater berichtet. Behandlungsziele: Abklärung.\nMax Mustermann wohnt hier. Maxi bleibt."


def _pdf_with(path, text, scan=False):
    d = fitz.open()
    p = d.new_page()
    p.insert_text((50, 72), text, fontsize=12)
    if scan:
        pix = p.get_pixmap(dpi=200)
        d = fitz.open()
        sp = d.new_page(width=p.rect.width, height=p.rect.height)
        sp.insert_image(sp.rect, pixmap=pix)
    d.save(path)


@pytest.mark.parametrize("scan", [False, True])
def test_no_partial_word_redaction(tmp_path, scan):
    """Wortteile wie 'ter' oder 'Max' dürfen nie mitten in 'Vater'/'Maxi' geschwärzt werden."""
    from schwarzwerk import pdf
    src, dst = tmp_path / "a.pdf", tmp_path / "b.pdf"
    _pdf_with(src, PARTIAL, scan)
    an = pdf.analyze(str(src))
    boxes = an.find_boxes(["ter", "ehandlung", "Max Mustermann"])
    assert [b.term for b in boxes] == ["Max Mustermann"]
    an.redact(str(dst), ["ter", "ehandlung", "Max Mustermann"])
    out = pdf.analyze(str(dst), force_ocr=scan).text
    for w in ("Vater", "Behandlungsziele", "Maxi"):
        assert w in out
    assert "Mustermann" not in out


def test_docx_no_partial_words(tmp_path):
    src, dst = tmp_path / "a.docx", tmp_path / "b.docx"
    d = docx.Document()
    d.add_paragraph(PARTIAL)
    d.save(src)
    engine.redact(str(src), str(dst), ["ter", "Max Mustermann"])
    out = engine.extract_text(str(dst))
    assert "Vater" in out and "Maxi" in out and "Mustermann" not in out


def test_manual_area(tmp_path):
    from schwarzwerk import pdf
    src, dst = tmp_path / "a.pdf", tmp_path / "b.pdf"
    _pdf_with(src, PARTIAL)
    an = pdf.analyze(str(src))
    an.redact(str(dst), [], areas=[(0, fitz.Rect(0, 0, 600, 80))])
    assert "Vater" not in pdf.extract_text(str(dst))


def test_groups():
    assert detect.group_of("PERSON") == "Name"
    assert detect.group_of("ORT") == "Adresse"
    assert detect.group_of("IBAN") == "Sonstiges"
    assert detect.group_of("MANUELL") is None


def test_docx_hidden_places(tmp_path):
    """Textfeld, Hyperlink (Text + mailto-Ziel) und Kommentar dürfen nichts durchlassen."""
    from docx.opc.constants import RELATIONSHIP_TYPE as RT
    from docx.oxml import parse_xml
    from docx.oxml.ns import nsdecls

    d = docx.Document()
    p = d.add_paragraph("Kontakt: ")
    rid = p.part.relate_to("mailto:max.mustermann@example.de", RT.HYPERLINK, is_external=True)
    p._p.append(parse_xml(f'<w:hyperlink {nsdecls("w", "r")} r:id="{rid}"><w:r><w:t>max.mustermann@example.de'
                          '</w:t></w:r></w:hyperlink>'))
    box = parse_xml(
        f'<w:r {nsdecls("w")} xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006">'
        '<mc:AlternateContent><mc:Fallback><w:pict>'
        '<v:shape xmlns:v="urn:schemas-microsoft-com:vml"><v:textbox><w:txbxContent>'
        '<w:p><w:r><w:t>Textfeld: Max Mustermann</w:t></w:r></w:p>'
        '</w:txbxContent></v:textbox></v:shape></w:pict></mc:Fallback></mc:AlternateContent></w:r>')
    d.add_paragraph("Anlage")._p.append(box)
    para = d.add_paragraph("Bemerkung")
    d.add_comment(para.runs, text="Rückruf an Max Mustermann", author="Max Mustermann")
    src, dst = tmp_path / "a.docx", tmp_path / "b.docx"
    d.save(src)
    text = engine.extract_text(str(src))
    assert "Textfeld: Max Mustermann" in text and "Rückruf an Max Mustermann" in text
    engine.redact(str(src), str(dst), ["Max Mustermann", "max.mustermann@example.de"])
    import zipfile
    with zipfile.ZipFile(dst) as z:
        blob = " ".join(z.read(n).decode("utf-8", "ignore") for n in z.namelist() if n.endswith((".xml", ".rels")))
    assert "max.mustermann@example.de" not in blob and "Max Mustermann" not in blob


def test_pdf_hidden_content(tmp_path):
    """Kommentare, Formularfelder, Lesezeichen und Anhänge dürfen keine Daten behalten."""
    from schwarzwerk import pdf
    src, dst = tmp_path / "a.pdf", tmp_path / "b.pdf"
    d = fitz.open()
    p = d.new_page()
    p.insert_text((50, 72), "Akte Max Mustermann", fontsize=12)
    p.add_text_annot((300, 72), "Rückruf Max Mustermann").set_info(title="Erika Beispiel")
    w = fitz.Widget()
    w.field_name, w.field_type = "name", fitz.PDF_WIDGET_TYPE_TEXT
    w.rect, w.field_value = fitz.Rect(50, 100, 250, 120), "Max Mustermann"
    p.add_widget(w)
    p.insert_link({"kind": fitz.LINK_URI, "from": fitz.Rect(50, 130, 200, 145),
                   "uri": "mailto:max.mustermann@example.de"})
    d.set_toc([[1, "Bericht Max Mustermann", 1]])
    d.embfile_add("kontakt.txt", b"Max Mustermann, 0171 9876543")
    d.save(src)
    an = pdf.analyze(str(src))
    an.redact(str(dst), ["Max Mustermann", "max.mustermann@example.de"])
    assert an.cleanup
    raw = open(dst, "rb").read()
    with fitz.open(dst) as out:
        assert "Mustermann" not in out[0].get_text()
        assert not list(out[0].annots())
        assert all("Mustermann" not in str(x.field_value) for x in out[0].widgets())
        assert all("mustermann" not in (lk.get("uri") or "") for lk in out[0].get_links())
        assert all("Mustermann" not in e[1] for e in out.get_toc())
        assert out.embfile_count() == 0
    assert b"Erika Beispiel" not in raw


def _jpeg_with_orientation(path, orientation=6):
    """JPEG mit EXIF-Drehung erzeugen (wie ein hochkant fotografiertes Handy-Bild)."""
    import struct

    import numpy as np
    d = fitz.open()
    p = d.new_page(width=500, height=280)
    p.insert_text((20, 80), "Herr Max Mustermann", fontsize=24)
    p.insert_text((20, 140), "Telefon 0171 9876543", fontsize=24)
    pix = p.get_pixmap(dpi=200, colorspace=fitz.csGRAY)
    img = np.frombuffer(pix.samples, np.uint8).reshape(pix.height, pix.stride)[:, :pix.width]
    img = np.ascontiguousarray(np.rot90(img, 1))  # gespeichert gedreht, EXIF sagt "um 90° drehen"
    rot = fitz.Pixmap(fitz.csGRAY, img.shape[1], img.shape[0], img.tobytes(), 0)
    jpg = rot.tobytes("jpeg", jpg_quality=92)
    ifd = struct.pack(">HHHLHH", 1, 0x0112, 3, 1, orientation, 0) + b"\0\0\0\0"
    tiff = b"MM\0*" + struct.pack(">L", 8) + ifd
    app1 = b"Exif\0\0" + tiff
    seg = b"\xff\xe1" + struct.pack(">H", len(app1) + 2) + app1
    open(path, "wb").write(jpg[:2] + seg + jpg[2:])


def test_exif_rotated_photo(tmp_path):
    pytest.importorskip("PySide6.QtGui")
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from schwarzwerk import pdf
    f = tmp_path / "foto.jpg"
    _jpeg_with_orientation(f)
    with pdf.open_doc(str(f)) as d:
        assert d[0].rect.width > d[0].rect.height  # aufrecht (Querformat wie das Original)
    text = pdf.analyze(str(f)).text
    assert "Mustermann" in text


def test_pdf_redaction_colors(tmp_path):
    """Jeder Balken bekommt seine Farbe; der Text darunter ist weg."""
    import pymupdf as f
    from schwarzwerk import pdf
    src, dst = tmp_path / "a.pdf", tmp_path / "b.pdf"
    d = f.open()
    d.new_page().insert_text((50, 72), "Max Mustermann wohnt in Berlin, Tel 0171 9876543", fontsize=12)
    d.save(src)
    an = pdf.analyze(str(src))
    colors = {"Max Mustermann": "#c92a2a", "0171 9876543": "#2b8a3e"}
    an.redact(str(dst), list(colors), color_of=lambda t: colors[t])
    with f.open(dst) as out:
        page = out[0]
        for term, col in colors.items():
            box = an.find_boxes([term], lambda t: col)[0].rect
            px = page.get_pixmap(dpi=72, clip=box)
            r, g, b = px.pixel(px.width // 2, px.height // 2)[:3]
            want = tuple(int(col[i:i + 2], 16) for i in (1, 3, 5))
            assert max(abs(a - c) for a, c in zip((r, g, b), want)) <= 6, (term, (r, g, b), want)
        assert "Mustermann" not in page.get_text()


def test_docx_redaction_colors_only_blocks(tmp_path):
    """Nur die Blöcke sind farbig; 'wohnt in Berlin' behält die Standardfarbe."""
    import docx as dx
    src, dst = tmp_path / "a.docx", tmp_path / "b.docx"
    d = dx.Document()
    d.add_paragraph("Herr Max Mustermann wohnt in Berlin.")
    d.save(src)
    engine.redact(str(src), str(dst), ["Max Mustermann"], color_of=lambda t: "#c92a2a")
    runs = dx.Document(dst).paragraphs[0].runs
    colored = [r.text for r in runs if r.font.color is not None and r.font.color.type is not None]
    assert colored and all("█" in t for t in colored)
    plain = "".join(r.text for r in runs if r.font.color is None or r.font.color.type is None)
    assert "wohnt in Berlin" in plain


def test_temp_view_copies_are_removed(tmp_path, monkeypatch):
    """Datenschutz: Word-Ansichtskopien (ungeschwärzt) dürfen nicht im Temp-Ordner liegen bleiben."""
    import tempfile
    import time
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    fresh = tmp_path / (engine.TEMP_PREFIX + "neu")
    fresh.mkdir()
    (fresh / "kopie.pdf").write_bytes(b"x")
    engine.discard_view_pdf(str(fresh / "kopie.pdf"))
    assert not fresh.exists()
    old = tmp_path / (engine.TEMP_PREFIX + "alt")
    old.mkdir()
    past = time.time() - 24 * 3600
    os.utime(old, (past, past))
    young = tmp_path / (engine.TEMP_PREFIX + "jung")
    young.mkdir()
    assert engine.cleanup_stale_temp() == 1
    assert not old.exists() and young.exists()


def test_password_protected_pdf(tmp_path):
    from schwarzwerk import pdf
    src, dst = tmp_path / "geheim.pdf", tmp_path / "out.pdf"
    d = fitz.open()
    d.new_page().insert_text((50, 72), "Herr Max Mustermann, Telefon 0171 9876543", fontsize=12)
    d.save(src, encryption=fitz.PDF_ENCRYPT_AES_256, user_pw="geheim", owner_pw="owner")
    assert pdf.needs_password(str(src))
    with pytest.raises(pdf.PasswordRequired):
        pdf.analyze(str(src))
    pdf.set_password(str(src), "falsch")
    assert pdf.needs_password(str(src))
    pdf.set_password(str(src), "geheim")
    assert not pdf.needs_password(str(src))
    an = pdf.analyze(str(src))
    assert "Mustermann" in an.text
    an.redact(str(dst), ["Max Mustermann"])
    with fitz.open(dst) as out:
        assert not out.needs_pass            # Weitergabe-Fassung ohne Passwort
        assert "Mustermann" not in out[0].get_text()
    pdf.forget_password(str(src))
    assert pdf.needs_password(str(src))


def test_failed_save_keeps_existing_target(tmp_path, monkeypatch):
    """Speicherfehler: vorhandene Zieldatei bleibt unverändert, keine halbe Datei."""
    from schwarzwerk import pdf
    src, dst = tmp_path / "a.pdf", tmp_path / "b.pdf"
    d = fitz.open()
    d.new_page().insert_text((50, 72), "Max Mustermann", fontsize=12)
    d.save(src)
    dst.write_bytes(b"ALT")
    an = pdf.analyze(str(src))

    def boom(self, *a, **k):
        open(a[0], "wb").write(b"halb")
        raise OSError("Datenträger voll")
    monkeypatch.setattr(fitz.Document, "save", boom)
    with pytest.raises(OSError):
        an.redact(str(dst), ["Max Mustermann"])
    assert dst.read_bytes() == b"ALT"
    assert not list(tmp_path.glob("*.sw-tmp"))
