"""OCR-Messung: alte vs. neue Texterkennung auf künstlich verschlechterten Scans.

Aufruf:  python tools/ocr_benchmark.py
Misst je Szenario: Anteil korrekt gelesener Wörter, gefundene personenbezogene Angaben, Laufzeit.
"""
import os
import re
import sys
import tempfile
import time

import numpy as np
import pymupdf as fitz

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from schwarzwerk import detect, ocr, pdf  # noqa: E402

TEXT = """Sehr geehrte Frau Albers,
anbei der Bericht zu Lukas Brenner, geboren am 12.03.2021 in Freiburg.
Die Familie wohnt in der Lindenstraße 14, 79098 Freiburg im Breisgau.
Rückfragen bitte an Herrn Dr. Martin Kessler, Telefon 0761/4455667
oder per E-Mail an m.kessler@praxis-kessler.de. Die Kostenübernahme
erfolgt über die Krankenkasse, IBAN DE89 3704 0044 0532 0130 00.
Der Vater berichtet von Schlafstörungen und einer verzögerten Sprachentwicklung.
Mit freundlichen Grüßen, Petra Albers, Kinder- und Jugendpsychiaterin"""
PII = ["Albers", "Lukas Brenner", "12.03.2021", "Lindenstraße 14", "79098 Freiburg", "Martin Kessler",
       "0761/4455667", "m.kessler@praxis-kessler.de", "DE89 3704 0044 0532 0130 00"]


def render(fontsize=11.0):
    d = fitz.open()
    p = d.new_page()
    p.insert_textbox(fitz.Rect(60, 70, 540, 760), TEXT, fontsize=fontsize, fontname="helv")
    return p


def to_gray(page, dpi):
    pix = page.get_pixmap(dpi=dpi, colorspace=fitz.csGRAY)
    return np.frombuffer(pix.samples, np.uint8).reshape(pix.height, pix.stride)[:, :pix.width].astype(np.float32)


def degrade(img, kind, rng):
    h, w = img.shape
    if "skew" in kind:
        img = ocr.rotate(img.astype(np.uint8), 3.0).astype(np.float32)
    if "shadow" in kind:  # ungleichmäßige Ausleuchtung wie bei Handy-Fotos
        yy, xx = np.mgrid[0:h, 0:w]
        light = 0.45 + 0.55 * (xx / w) * (0.6 + 0.4 * yy / h)
        img = img * light
    if "faint" in kind:  # blasser Ausdruck / schwacher Kontrast
        img = 150 + img * (100 / 255)
    if "noise" in kind:
        img = img + rng.normal(0, 28, img.shape)
    return np.clip(img, 0, 255).astype(np.uint8)


def make_scan(kind, path, dpi=200, fontsize=11.0):
    rng = np.random.default_rng(1)
    page = render(fontsize)
    img = degrade(to_gray(page, dpi), kind, rng)
    h, w = img.shape
    pix = fitz.Pixmap(fitz.csGRAY, w, h, img.tobytes(), 0)
    d = fitz.open()
    p = d.new_page(width=page.rect.width, height=page.rect.height)
    p.insert_image(p.rect, stream=pix.tobytes("jpeg", jpg_quality=60))
    d.save(path)


def old_ocr(path):
    with fitz.open(path) as d:
        p = d[0]
        tp = p.get_textpage_ocr(language="deu", dpi=300, full=True, tessdata=pdf.tessdata_dir())
        return p.get_text(textpage=tp)


def new_ocr(path):
    return pdf.analyze(path, force_ocr=True, parallel=False).text


def score(text):
    words = re.findall(r"\w+", TEXT)
    got = set(re.findall(r"\w+", text))
    word_acc = sum(w in got for w in words) / len(words)
    flat = " ".join(text.split())
    found = {f.text for f in detect.detect(text, use_ner=False)}
    pii = sum(1 for x in PII if x in flat or x in found) / len(PII)
    return word_acc, pii


def main():
    cases = [("sauber", ""), ("schief 3°", "skew"), ("Schatten", "shadow"), ("blass", "faint"),
             ("verrauscht", "noise"), ("schief+Schatten+Rauschen", "skew shadow noise"),
             ("kleine Schrift 7pt", "small")]
    tmp = tempfile.mkdtemp()
    print(f"{'Szenario':28} {'Wörter alt':>10} {'neu':>6} {'PII alt':>8} {'neu':>6} {'Zeit alt':>9} {'neu':>6}")
    tot = np.zeros(4)
    for name, kind in cases:
        path = os.path.join(tmp, f"{kind or 'clean'}.pdf".replace(" ", "_"))
        make_scan(kind, path, fontsize=7 if kind == "small" else 11)
        t0 = time.time(); a = score(old_ocr(path)); t1 = time.time(); b = score(new_ocr(path)); t2 = time.time()
        tot += [a[0], b[0], a[1], b[1]]
        print(f"{name:28} {a[0]:10.0%} {b[0]:6.0%} {a[1]:8.0%} {b[1]:6.0%} {t1 - t0:8.1f}s {t2 - t1:5.1f}s")
    tot /= len(cases)
    print(f"{'Durchschnitt':28} {tot[0]:10.0%} {tot[1]:6.0%} {tot[2]:8.0%} {tot[3]:6.0%}")


if __name__ == "__main__":
    main()
