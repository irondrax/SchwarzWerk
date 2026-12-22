"""Lecks aus der Code-Prüfung zu 0.8.4: Jeder Test stellt einen Fall nach, in dem Daten stehen blieben."""
import io
import os
import zipfile

import docx
import numpy as np
import pymupdf as fitz
import pytest
from docx.oxml import parse_xml
from docx.oxml.ns import nsdecls

from schwarzwerk import detect, docx_redact, engine, ocr, pdf

needs_ocr = pytest.mark.skipif(not pdf.ocr_available(), reason="keine OCR-Sprachdaten")
needs_nlp = pytest.mark.skipif(not detect.nlp_available(), reason="kein Sprachmodell")


def _pdf(path, text, rot=0, size=12.0, pos=(60, 120)):
    d = fitz.open()
    p = d.new_page(width=595, height=842)
    p.insert_text(pos, text, fontsize=size)
    if rot:
        p.set_rotation(rot)
    d.save(path)
    return str(path)


def _text(path):
    with fitz.open(path) as d:
        return " ".join(" ".join(p.get_text() for p in d).split())


def _scan(path, draw, dpi=200, rot=0):
    """Seite zeichnen und nur als Farbbild speichern."""
    d = fitz.open()
    p = d.new_page(width=595, height=842)
    draw(p)
    pix = p.get_pixmap(dpi=dpi)
    o = fitz.open()
    q = o.new_page(width=595, height=842)
    q.insert_image(q.rect, pixmap=pix)
    if rot:
        q.set_rotation(rot)
    o.save(path)
    return str(path)


# ------------------------------------------------------------------ A1 gedrehte Seiten
@pytest.mark.parametrize("rot", [0, 90, 180, 270])
def test_rotated_page_boxes_and_areas(tmp_path, rot):
    src, out = _pdf(tmp_path / "r.pdf", "Lukas Brenner kommt", rot), str(tmp_path / "o.pdf")
    an = pdf.analyze(src)
    box = an.find_boxes(["Lukas Brenner"])[0].rect
    with fitz.open(src) as d:
        page = d[0]
        shown = page.search_for("Lukas Brenner")[0] * page.rotation_matrix  # Lage im angezeigten Bild
        assert (box & shown).get_area() > 0.8 * shown.get_area()
        assert page.rect.contains(box)
    an.redact(out, ["Lukas Brenner"])
    assert _text(out) == "kommt"
    an.redact(out, [], areas=[(0, fitz.Rect(shown))])  # Bereich, den der Nutzer in der Ansicht zieht
    assert "Brenner" not in _text(out)


@needs_ocr
@pytest.mark.parametrize("rot", [90, 180])
def test_rotated_scan_is_redacted(tmp_path, rot):
    """Quer eingescannt und per Seitendrehung aufgerichtet."""
    d = fitz.open()
    p = d.new_page(width=595, height=842) if rot == 180 else d.new_page(width=842, height=595)
    p.insert_text((60, 120), "Herr Lukas Brenner wohnt in Freiburg", fontsize=14)
    pix = p.get_pixmap(dpi=200, colorspace=fitz.csGRAY)
    a = np.frombuffer(pix.samples, np.uint8).reshape(pix.height, pix.stride)[:, :pix.width]
    a = np.ascontiguousarray(np.rot90(a, rot // 90))
    o = fitz.open()
    q = o.new_page(width=595, height=842)
    q.insert_image(q.rect, pixmap=fitz.Pixmap(fitz.csGRAY, a.shape[1], a.shape[0], a.tobytes(), 0))
    q.set_rotation(rot)
    src, out = str(tmp_path / "s.pdf"), str(tmp_path / "o.pdf")
    o.save(src)
    an = pdf.analyze(src, parallel=False)
    assert "Lukas Brenner" in an.text
    an.redact(out, ["Lukas Brenner"])
    again = pdf.analyze(out, parallel=False).text
    assert "Brenner" not in again and "Freiburg" in again


# ------------------------------------------------------------------ A2 Original verändert
def test_changed_original_is_not_redacted_blindly(tmp_path):
    src, out = _pdf(tmp_path / "a.pdf", "Lukas Brenner"), tmp_path / "o.pdf"
    doc = engine.load(src)
    os.remove(src)
    _pdf(src, "Lukas Brenner", pos=(60, 400))
    with pytest.raises(engine.DocumentChanged):
        doc.redact(str(out), ["Lukas Brenner"])
    assert not out.exists()


# ------------------------------------------------------------------ A3 / A7 Muster
@pytest.mark.parametrize("addr", [
    "Hamburger Str. 165", "Hamburger Straße 165", "Dürger Str. 165", "Lindenweg 4", "Hauptstr. 12a",
    "Musterstraße 12-14", "Am Markt 5", "An der Alten Mühle 7", "Straße des 17. Juni 135", "Platz der Republik 1",
    "Karl-Marx-Allee 3", "Alte Landstraße 22 b", "HAUPTSTRASSE 12", "Unter den Linden 77", "Lange Straße 7/2"])
def test_addresses(addr):
    text = f"Der Patient ist wohnhaft {addr}, Tel. folgt."
    hits = [f.text for f in detect.detect(text, use_ner=False) if f.category == "ADRESSE"]
    assert hits == [addr]


@pytest.mark.parametrize("text", [
    "Im Jahr 2021 begann die Therapie.", "Am Montag 5 Stunden Schule.", "Im Alter von 5 Jahren.",
    "Auf Seite 4 steht mehr.", "Er war auf dem Weg 3 mal gestürzt.", "Am Ende 3 Punkte.", "Im Mai 2021 folgte",
    "Zum Zeitpunkt 3 war", "Das Risiko ist gering 5 von 10.", "Im Kapitel 3 wird", "Am Tag 3 der Aufnahme"])
def test_no_false_addresses(text):
    assert [f for f in detect.detect(text, use_ner=False) if f.category == "ADRESSE"] == []


@pytest.mark.parametrize("val", ["12. März 2021", "3. Jan. 1999", "2021-03-12", "12/03/2021", "A123456789",
                                 "B123456789", "12 120380 B 123", "12120380B123"])
def test_dates_and_insurance_numbers(val):
    hits = [f.text for f in detect.detect(f"Angabe {val} im Bericht", use_ner=False)]
    assert hits == [val]


# ------------------------------------------------------------------ A4 / A5 kurze Wörter und Namen
def test_single_digit_and_initial_survive_in_pdf(tmp_path):
    src = _pdf(tmp_path / "a.pdf", "Lindenweg 4 und Maria M. Schneider")
    an = pdf.analyze(src)
    assert "Lindenweg 4" in an.text and "M." in an.text
    out = str(tmp_path / "o.pdf")
    an.redact(out, ["Lindenweg 4", "Maria M. Schneider"])
    assert _text(out) == "und"


def test_small_print_is_read(tmp_path):
    an = pdf.analyze(_pdf(tmp_path / "k.pdf", "Lukas Brenner", size=2.5))
    assert "Brenner" in an.text


@needs_ocr
def test_single_digit_house_number_on_scan(tmp_path):
    src = _scan(tmp_path / "s.pdf", lambda p: p.insert_text((60, 120), "Anschrift Lindenweg 4 in Freiburg", fontsize=13))
    an = pdf.analyze(src, parallel=False)
    assert an.find_boxes(["Lindenweg 4"])


@needs_nlp
@pytest.mark.parametrize("text,name", [
    ("Der Bericht betrifft Herrn Lukas\nBrenner aus Freiburg.", "Lukas Brenner"),
    ("Name: LUKAS BRENNER, geboren in Freiburg.", "LUKAS BRENNER"),
    ("Behandelnder Arzt: Dr. A. Kessler aus Berlin.", "A. Kessler"),
    ("Es kam Frau Maria M. Schneider aus Berlin.", "Maria M. Schneider"),
    ("Wir danken Herrn von Bergen für den Besuch.", "von Bergen")])
def test_names(tmp_path, text, name):
    src, out = _pdf(tmp_path / "n.pdf", text), str(tmp_path / "o.pdf")
    an = pdf.analyze(src)
    an.redact(out, [f.text for f in detect.detect(an.text)])
    rest = _text(out)
    for w in name.split():
        assert w not in rest.split(), (w, rest)


def test_partial_overlap_keeps_both_findings(tmp_path):
    """Überlappen sich zwei Treffer nur teilweise, darf kein Rest stehen bleiben."""
    src, out = _pdf(tmp_path / "u.pdf", "Alpha Beta Gamma Delta"), str(tmp_path / "o.pdf")
    pdf.analyze(src).redact(out, ["Alpha Beta", "Beta Gamma"])
    assert _text(out) == "Delta"
    d = docx.Document()
    d.add_paragraph("Alpha Beta Gamma Delta")
    d.save(tmp_path / "u.docx")
    docx_redact.redact(str(tmp_path / "u.docx"), str(tmp_path / "o.docx"), ["Alpha Beta", "Beta Gamma"])
    assert "Gamma" not in docx_redact.extract_text(str(tmp_path / "o.docx"))


# ------------------------------------------------------------------ A6 ohne Leerzeichen geschrieben
def test_glued_label_is_redacted(tmp_path):
    src, out = _pdf(tmp_path / "g.pdf", "Name:Lukas Brenner, Kind:Lea Huber/Tim bleibt"), str(tmp_path / "o.pdf")
    an = pdf.analyze(src)
    an.redact(out, ["Lukas Brenner", "Lea Huber"])
    assert _text(out) == "bleibt"


def test_symbol_between_words_is_found(tmp_path):
    an = pdf.analyze(_pdf(tmp_path / "s.pdf", "Firma Müller & Söhne liefert"))
    assert len(an.find_boxes(["Müller & Söhne"])) == 1


# ------------------------------------------------------------------ A8 / A9 / B3 Word
def _blob(path):
    with zipfile.ZipFile(path) as z:
        return "\n".join(z.read(n).decode("utf-8", "ignore") for n in z.namelist() if n.endswith((".xml", ".rels")))


@pytest.mark.parametrize("color", [None, "#c92a2a"])
def test_word_tabs_and_breaks(tmp_path, color):
    d = docx.Document()
    r = d.add_paragraph().add_run("Name")
    r.add_tab()
    r.add_text("Lukas Brenner")
    r.add_tab()
    r.add_text("Rest")
    r = d.add_paragraph().add_run("Lukas Brenner")
    r.add_break()
    r.add_text("Lindenweg 4")
    r.add_break()
    r.add_text("Ende")
    src, out = str(tmp_path / "a.docx"), str(tmp_path / "o.docx")
    d.save(src)
    assert "Name\tLukas Brenner\tRest" in docx_redact.extract_text(src)
    docx_redact.redact(src, out, ["Lukas Brenner", "Lindenweg 4"], (lambda t: color) if color else None)
    xml = _blob(out)
    assert "Brenner" not in xml and "Lindenweg" not in xml
    o = docx.Document(out)
    assert o.paragraphs[0].text == "Name\t█████ ███████\tRest"  # Tabs weder verloren noch vervielfacht
    assert o.paragraphs[1].text == "█████ ███████\n█████████ █\nEnde"


def test_word_hidden_metadata(tmp_path):
    from docx.opc.constants import RELATIONSHIP_TYPE as RT
    from docx.opc.packuri import PackURI
    from docx.opc.part import Part
    d = docx.Document()
    p = d.add_paragraph("Lukas ")
    p._p.append(parse_xml(f'<w:del {nsdecls("w")} w:id="1" w:author="Petra Albers"><w:r><w:delText>Brenner'
                          '</w:delText></w:r></w:del>'))
    p._p.append(parse_xml(f'<w:ins {nsdecls("w")} w:id="2" w:author="Petra Albers"><w:r><w:t>Kessler</w:t></w:r>'
                          '</w:ins>'))
    png = fitz.Pixmap(fitz.csGRAY, 40, 40, bytes(1600), 0).tobytes("png")
    s = d.add_paragraph().add_run().add_picture(io.BytesIO(png))
    s._inline.docPr.set("descr", "Foto von Brenner")
    pkg = d.part.package

    def add(uri, ct, xml, rel, owner=d.part):
        owner.relate_to(Part(PackURI(uri), ct, xml.encode(), pkg), rel)
    add("/word/people.xml", "application/vnd.openxmlformats-officedocument.wordprocessingml.people+xml",
        '<w15:people xmlns:w15="http://schemas.microsoft.com/office/word/2012/wordml"><w15:person '
        'w15:author="Petra Albers"/></w15:people>', "http://schemas.microsoft.com/office/2011/relationships/people")
    add("/customXml/item9.xml", "application/xml", "<daten><kunde>Lukas Brenner</kunde></daten>", RT.CUSTOM_XML)
    add("/docProps/custom.xml", "application/vnd.openxmlformats-officedocument.custom-properties+xml",
        '<Properties xmlns="http://schemas.openxmlformats.org/officeDocument/2006/custom-properties"><property '
        'name="Akte"><v>Brenner</v></property></Properties>', RT.CUSTOM_PROPERTIES, pkg)
    app = next(x for x in pkg.iter_parts() if str(x.partname) == "/docProps/app.xml")
    app._blob = app.blob.replace(b"</Properties>", b"<Manager>Petra Albers</Manager></Properties>")
    src, out = str(tmp_path / "a.docx"), str(tmp_path / "o.docx")
    d.save(src)
    assert "Lukas Brenner" in docx_redact.extract_text(src)  # gelöschter Text wird mit durchsucht
    docx_redact.redact(src, out, ["Lukas Brenner"])
    xml = _blob(out)
    assert "Brenner" not in xml and "Albers" not in xml and "Kessler" in xml
    with zipfile.ZipFile(out) as z:
        assert not [n for n in z.namelist() if "thumbnail" in n]
    docx.Document(out)  # lässt sich weiter öffnen


# ------------------------------------------------------------------ A10 – A12 Scans
@needs_ocr
def test_nearly_empty_scan_is_read(tmp_path):
    src = _scan(tmp_path / "n.pdf", lambda p: p.insert_text((60, 120), "Lukas Brenner", fontsize=11))
    an = pdf.analyze(src, parallel=False)
    assert not an.pages[0].blank and "Brenner" in an.text


def test_dust_and_punch_holes_stay_blank(tmp_path):
    """Staub und Lochung sind keine Schrift: die Seite bleibt „leer“."""
    rng = np.random.default_rng(5)
    img = np.clip(243 + rng.normal(0, 6, (1754, 1240)), 0, 255).astype(np.uint8)
    for _ in range(60):
        y, x = rng.integers(20, 1700), rng.integers(20, 1200)
        img[y:y + 3, x:x + 3] = 60
    d = fitz.open()
    p = d.new_page(width=595, height=842)
    p.insert_image(p.rect, stream=fitz.Pixmap(fitz.csGRAY, 1240, 1754, img.tobytes(), 0).tobytes("png"))
    assert ocr.page_is_blank(p)


@needs_ocr
def test_blue_printed_text_is_read(tmp_path):
    def draw(p):
        p.insert_text((60, 120), "Patient:", fontsize=12)
        p.insert_text((115, 120), "Lukas Brenner, Lindenweg 14", fontsize=12, color=(0, 0.2, 0.8))
        p.insert_text((60, 150), "Telefon 0761/4455667", fontsize=12)
    an = pdf.analyze(_scan(tmp_path / "b.pdf", draw), parallel=False)
    lines = an.text.split("\n")
    assert lines[0].startswith("Patient: Lukas Brenner")  # blaue Wörter in der richtigen Zeile
    assert "0761/4455667" in an.text
    assert not an.signatures  # gedruckter blauer Text ist keine Unterschrift
    assert an.find_boxes(["Lukas Brenner"])


@needs_ocr
def test_text_as_curves_is_read_and_really_removed(tmp_path):
    d = fitz.open()
    p = d.new_page(width=595, height=842)
    p.insert_text((60, 120), "Herr Lukas Brenner wohnt hier", fontsize=14)
    svg = p.get_svg_image(text_as_path=True)
    with fitz.open(stream=svg.encode(), filetype="svg") as s:
        v = fitz.open("pdf", s.convert_to_pdf())
    src, out = str(tmp_path / "v.pdf"), str(tmp_path / "o.pdf")
    v.save(src)
    an = pdf.analyze(src, parallel=False)
    assert "Lukas Brenner" in an.text
    an.redact(out, ["Lukas Brenner"])
    with fitz.open(out) as o:
        box = an.find_boxes(["Lukas Brenner"])[0].rect
        assert not [g for g in o[0].get_drawings() if fitz.Rect(g["rect"]).intersects(box) and len(g["items"]) > 2]
    assert "Brenner" not in pdf.analyze(out, parallel=False).text


# ------------------------------------------------------------------ Kontrolle nach dem Speichern
def test_verify_reports_leftovers(tmp_path):
    src = _pdf(tmp_path / "v.pdf", "Herr Lukas Brenner kommt")
    assert engine.verify(src, ["Lukas Brenner"]) == [("Lukas Brenner", "Seite 1")]
    assert engine.verify(src, ["Kessler", "renner"]) == []
    d = docx.Document()
    d.add_paragraph("Herr Lukas Brenner kommt")
    d.save(tmp_path / "v.docx")
    left = engine.verify(str(tmp_path / "v.docx"), ["Lukas Brenner", "Kessler"])
    assert [t for t, _ in left] == ["Lukas Brenner"]
    out = str(tmp_path / "o.docx")
    docx_redact.redact(str(tmp_path / "v.docx"), out, ["Lukas Brenner"])
    assert engine.verify(out, ["Lukas Brenner"]) == []


# ------------------------------------------------------------------ weitere Funde
def test_multipage_tiff_with_rotation_keeps_all_pages(tmp_path):
    pytest.importorskip("PySide6.QtGui")
    Image = pytest.importorskip("PIL.Image")
    frames = [Image.new("L", (300, 200), 255 - i) for i in range(3)]
    path = str(tmp_path / "m.tif")
    frames[0].save(path, save_all=True, append_images=frames[1:], tiffinfo={274: 6})
    with pdf.open_doc(path) as d:
        assert len(d) == 3
        assert d[0].rect.height > d[0].rect.width


def test_word_signature_numbers_come_from_the_file(tmp_path):
    """Die Vorschau kann mehr oder andere Bilder zeigen als die Word-Datei; geschwärzt wird nach der Datei."""
    an = pdf.Analysis("x", signatures=[(0, fitz.Rect(0, 0, 100, 40)), (0, fitz.Rect(0, 50, 142, 92))])
    doc = engine.Document("a.docx", "", "v.pdf", an, sig_terms=["Unterschrift 1"])
    assert doc.signature_terms() == ["Unterschrift 1"]
    assert not engine._same_signatures(an, [(None, 5.0, 1.5)])
    an.signatures = an.signatures[1:]
    assert engine._same_signatures(an, [(None, 5.0, 1.5)])


def test_area_over_vector_signature_leaves_no_strokes(tmp_path):
    """Digitale Unterschrift aus Kurven, vom Bereich nur teilweise bedeckt: nichts davon bleibt unter dem Balken."""
    d = fitz.open()
    p = d.new_page(width=595, height=842)
    p.insert_text((60, 100), "Bericht mit genug Text auf der Seite", fontsize=12)
    p.draw_bezier((80, 400), (150, 300), (220, 500), (320, 380), width=2)
    src, out = str(tmp_path / "z.pdf"), str(tmp_path / "o.pdf")
    d.save(src)
    pdf.analyze(src).redact(out, [], areas=[(0, fitz.Rect(70, 340, 250, 460))])
    with fitz.open(out) as o:
        assert not [g for g in o[0].get_drawings() if any(i[0] == "c" for i in g["items"])]
        assert o[0].rect.width == 595


def test_long_text_is_never_cut_inside_a_name():
    text = "Wort " * 30 + "Lukas Brenner " + "Wort " * 30
    parts = list(detect._chunks(text, 160))
    assert "".join(t for _, t in parts) == text
    assert all(text[a:a + len(t)] == t for a, t in parts)
    assert all(t.endswith((" ", "\n")) for _, t in parts[:-1])
