"""Geschwärzte Scans: etwa so groß wie das Original, und unter dem Balken bleibt nichts übrig."""
import os

import numpy as np
import pymupdf as fitz
import pytest

from schwarzwerk import pdf

TEXT = "Herr Lukas Brenner wohnt in der Lindenweg 14.\n" + "Der Bericht beschreibt den Verlauf der Behandlung.\n" * 30
BAR = fitz.Rect(40, 40, 300, 70)


def _pix(gray=False, dpi=150, seed=1):
    with fitz.open() as d:
        p = d.new_page(width=595, height=842)
        p.insert_textbox(fitz.Rect(50, 50, 545, 800), TEXT, fontsize=11)
        px = p.get_pixmap(dpi=dpi)
    a = np.frombuffer(px.samples, np.uint8).reshape(px.height, px.width, 3).astype(float)
    a = np.clip(a * .93 + np.random.default_rng(seed).normal(0, 5, a.shape), 0, 255).astype(np.uint8)
    out = fitz.Pixmap(fitz.csRGB, px.width, px.height, a.tobytes(), 0)
    return fitz.Pixmap(fitz.csGRAY, out) if gray else out


def _run(tmp_path, build, pages=(0,)):
    """Datei bauen und den Bereich BAR schwärzen, ohne Texterkennung (die spielt hier keine Rolle)."""
    src, dst = str(tmp_path / "s.pdf"), str(tmp_path / "d.pdf")
    with fitz.open() as d:
        build(d)
        d.save(src, deflate=True)
    an = pdf.Analysis.__new__(pdf.Analysis)
    an.path, an.pages = src, []
    an.find_boxes = lambda *a, **k: []
    an.redact(dst, [], areas=[(n, BAR) for n in pages], area_color="#1155CC")
    assert sorted(os.listdir(tmp_path)) == ["d.pdf", "s.pdf"]   # keine Zwischendateien
    return src, dst


def _bar_is_clean(dst, pno=0, tol=12):
    with fitz.open(dst) as d:
        px = d[pno].get_pixmap(dpi=150, clip=BAR + (3, 3, -3, -3))
    a = np.frombuffer(px.samples, np.uint8).reshape(-1, 3).astype(int)
    assert abs(a - (0x11, 0x55, 0xCC)).max() <= tol


def _image_page(d, stream, rot=0, rect=None):
    p = d.new_page(width=595, height=842)
    p.insert_image(rect or p.rect, stream=stream)
    p.set_rotation(rot)


@pytest.mark.parametrize("gray", [False, True])
@pytest.mark.parametrize("q", [30, 60, 85])
def test_jpeg_scan_keeps_its_size(tmp_path, gray, q):
    data = _pix(gray).tobytes("jpeg", jpg_quality=q)
    assert abs(pdf._jpeg_quality(data) - q) <= 1
    src, dst = _run(tmp_path, lambda d: _image_page(d, data))
    assert os.path.getsize(dst) <= 1.2 * os.path.getsize(src)
    _bar_is_clean(dst)
    with fitz.open(src) as a, fitz.open(dst) as b:
        old = [a.xref_stream_raw(i[0]) for i in a[0].get_images(full=True)]
        new = [b.xref_stream_raw(x) for x in range(1, b.xref_length()) if b.xref_is_stream(x)]
        assert not set(old) & set(new)                          # das Originalbild ist nirgends mehr enthalten
        assert b[0].get_images()[0][8] == "DCTDecode"
        clip = fitz.Rect(40, 100, 555, 800)                     # der Rest sieht aus wie vorher
        x, y = (np.frombuffer(d[0].get_pixmap(dpi=100, clip=clip).samples, np.uint8).astype(int) for d in (a, b))
        assert abs(x - y).mean() < 2


@pytest.mark.parametrize("rot", [90, 180, 270])
def test_rotated_scan(tmp_path, rot):
    data = _pix().tobytes("jpeg", jpg_quality=70)
    src, dst = _run(tmp_path, lambda d: _image_page(d, data, rot))
    assert os.path.getsize(dst) <= 1.2 * os.path.getsize(src)
    _bar_is_clean(dst)


def test_several_pages_and_images(tmp_path):
    a, b = _pix(seed=1).tobytes("jpeg", jpg_quality=60), _pix(True, 120, 2).tobytes("jpeg", jpg_quality=80)

    def build(d):
        _image_page(d, a)
        _image_page(d, a)                                       # dasselbe Bild, bleibt ungeschwärzt
        _image_page(d, a, rect=fitz.Rect(0, 0, 595, 400))
        d[2].insert_image(fitz.Rect(0, 420, 595, 842), stream=b)
    src, dst = _run(tmp_path, build, pages=(0, 2))
    _bar_is_clean(dst, 0)
    _bar_is_clean(dst, 2)
    with fitz.open(dst) as d:
        assert all(i[8] == "DCTDecode" for p in d for i in p.get_images(full=True))
        assert len(d[2].get_images()) == 2
        assert any(d.xref_stream_raw(i[0]) == a for i in d[1].get_images(full=True))   # unberührte Seite bitgleich
    # Seite 1 und 2 teilten sich ein Bild; nach dem Schwärzen braucht jede geschwärzte Seite ein eigenes
    assert os.path.getsize(dst) <= 1.2 * (3 * len(a) + len(b))


def test_special_images_stay_lossless(tmp_path):
    """Schwarz-Weiß, Transparenz und CMYK: Aussehen bleibt, kein Fehler."""
    rgb = _pix(dpi=100)
    cmyk = fitz.Pixmap(fitz.csCMYK, rgb).tobytes("jpeg", jpg_quality=80)
    alpha = fitz.Pixmap(rgb, 1)
    alpha.set_alpha(bytes([200]) * (rgb.width * rgb.height))
    for n, stream in enumerate((cmyk, alpha.tobytes("png"), rgb.tobytes("png"))):
        sub = tmp_path / str(n)
        sub.mkdir()
        src, dst = _run(sub, lambda d: _image_page(d, stream))
        clip = fitz.Rect(40, 100, 555, 800)
        with fitz.open(src) as a, fitz.open(dst) as b:
            x, y = (np.frombuffer(d[0].get_pixmap(dpi=100, clip=clip).samples, np.uint8).astype(int) for d in (a, b))
            assert b[0].get_images()[0][8] != "DCTDecode"
        assert abs(x - y).mean() < 2
        _bar_is_clean(dst)


def test_failure_keeps_lossless_version(tmp_path, monkeypatch):
    data = _pix().tobytes("jpeg", jpg_quality=60)
    monkeypatch.setattr(fitz.Pixmap, "tobytes", lambda *a, **k: 1 / 0)
    _, dst = _run(tmp_path, lambda d: _image_page(d, data))
    _bar_is_clean(dst, tol=2)
