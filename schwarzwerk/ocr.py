"""Texterkennung (OCR) für gescannte Seiten – mit Bildaufbereitung.

Ablauf je Seite:
1. Auflösung an den eingebetteten Scan anpassen (300–450 dpi), in Graustufen rendern.
2. Ungleichmäßige Ausleuchtung ausgleichen (Schatten bei Handy-Fotos), Kontrast strecken.
3. Schräglage erkennen (±10°) und Seite begradigen.
4. OCR mit der in MuPDF eingebauten Tesseract-Engine (deutsche Sprachdaten, lokal).
5. Wortpositionen in die Koordinaten der Originalseite zurückrechnen.

Nur numpy + PyMuPDF; dieses Modul importiert absichtlich kein Qt (läuft auch in Hilfsprozessen).
"""
from __future__ import annotations

import math

import numpy as np
import pymupdf as fitz

MIN_DPI, MAX_DPI = 300, 450
MAX_SKEW = 10.0


# ------------------------------------------------------------------ Auflösung
def choose_dpi(page) -> int:
    """Native Auflösung des größten Bildes auf der Seite (begrenzt auf 300–450 dpi)."""
    best = 0.0
    try:
        for info in page.get_image_info():
            bbox = fitz.Rect(info["bbox"])
            if bbox.width > 10 and bbox.height > 10:
                best = max(best, info["width"] / (bbox.width / 72.0), info["height"] / (bbox.height / 72.0))
    except Exception:
        pass
    return int(min(MAX_DPI, max(MIN_DPI, best)))


# ------------------------------------------------------------------ Bildaufbereitung
def _to_array(pix: fitz.Pixmap) -> np.ndarray:
    a = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.stride)
    return a[:, :pix.width].copy()


def normalize(img: np.ndarray) -> np.ndarray:
    """Hintergrund ausgleichen (Schatten, vergilbtes Papier) und Kontrast strecken."""
    h, w = img.shape
    b = 48  # Blockgröße für die Hintergrundschätzung
    hb, wb = -(-h // b), -(-w // b)
    pad = np.pad(img, ((0, hb * b - h), (0, wb * b - w)), mode="edge")
    blocks = pad.reshape(hb, b, wb, b).swapaxes(1, 2).reshape(hb, wb, b * b)
    bg = np.percentile(blocks, 90, axis=2).astype(np.float32)       # Papierhelligkeit je Block
    # glätten (3x3-Mittel auf Blockebene) und auf Bildgröße bringen
    bgp = np.pad(bg, 1, mode="edge")
    bg = sum(bgp[i:i + hb, j:j + wb] for i in range(3) for j in range(3)) / 9.0
    bg = np.repeat(np.repeat(bg, b, axis=0), b, axis=1)[:h, :w]
    out = img.astype(np.float32) / np.maximum(bg, 1.0) * 255.0
    lo, hi = np.percentile(out, (0.5, 99.5))
    if hi - lo < 10:
        return img
    out = (out - lo) * (255.0 / (hi - lo))
    return np.clip(out, 0, 255).astype(np.uint8)


def noise_level(img: np.ndarray) -> float:
    """Streuung im hellen Hintergrund (0 = sauber, > 12 = deutlich verrauscht)."""
    sample = img[::3, ::3].astype(np.float32)
    bgv = sample[sample > _otsu(img[::3, ::3])]
    if bgv.size < 1000:
        return 0.0
    return float(np.std(bgv))


def denoise(img: np.ndarray) -> np.ndarray:
    """3x3-Mittelwertfilter (nur bei verrauschten Scans)."""
    p = np.pad(img.astype(np.uint16), 1, mode="edge")
    h, w = img.shape
    acc = sum(p[i:i + h, j:j + w] for i in range(3) for j in range(3))
    return (acc // 9).astype(np.uint8)


def _otsu(img: np.ndarray) -> int:
    hist = np.bincount(img.ravel(), minlength=256).astype(np.float64)
    p = hist / hist.sum()
    omega = np.cumsum(p)
    mu = np.cumsum(p * np.arange(256))
    sigma = (mu[-1] * omega - mu) ** 2 / np.maximum(omega * (1 - omega), 1e-12)
    return int(np.argmax(sigma))


def estimate_skew(img: np.ndarray) -> float:
    """Schräglage in Grad über das Projektionsprofil der Textzeilen (positiv = gegen den Uhrzeigersinn)."""
    h, w = img.shape
    h4, w4 = h // 4 * 4, w // 4 * 4
    small = img[:h4, :w4].reshape(h4 // 4, 4, w4 // 4, 4).mean(axis=(1, 3)).astype(np.uint8)  # mittelt Rauschen weg
    ys, xs = np.nonzero(small < _otsu(small))
    if len(ys) < 200:
        return 0.0
    if len(ys) > 40000:
        sel = np.random.default_rng(0).choice(len(ys), 40000, replace=False)
        ys, xs = ys[sel], xs[sel]
    ys = ys.astype(np.float64)
    xs = xs.astype(np.float64) - xs.mean()

    def score(deg: float) -> float:
        t = math.radians(deg)
        r = np.round(ys * math.cos(t) - xs * math.sin(t)).astype(np.int64)
        r -= r.min()
        return float(np.square(np.bincount(r)).sum())

    coarse = np.arange(-MAX_SKEW, MAX_SKEW + 0.01, 0.5)
    best = max(coarse, key=score)
    fine = np.arange(best - 0.5, best + 0.51, 0.1)
    best = max(fine, key=score)
    return float(best) if abs(best) >= 0.3 else 0.0


def rotate(img: np.ndarray, deg: float) -> np.ndarray:
    """Bild um deg Grad (gegen den Uhrzeigersinn) um die Mitte drehen, bilinear, weißer Rand."""
    h, w = img.shape
    t = math.radians(deg)
    c, s = math.cos(t), math.sin(t)
    cx, cy = (w - 1) / 2.0, (h - 1) / 2.0
    out = np.empty_like(img)
    xs = np.arange(w, dtype=np.float32) - cx
    src = img.astype(np.float32)
    for y0 in range(0, h, 256):  # zeilenweise in Blöcken -> wenig Speicher
        yy = (np.arange(y0, min(h, y0 + 256), dtype=np.float32) - cy)[:, None]
        sx = c * xs[None, :] - s * yy + cx
        sy = s * xs[None, :] + c * yy + cy
        x0 = np.floor(sx).astype(np.int32)
        y0i = np.floor(sy).astype(np.int32)
        fx, fy = sx - x0, sy - y0i
        valid = (x0 >= 0) & (y0i >= 0) & (x0 < w - 1) & (y0i < h - 1)
        x0c, y0c = np.clip(x0, 0, w - 2), np.clip(y0i, 0, h - 2)
        v = (src[y0c, x0c] * (1 - fx) * (1 - fy) + src[y0c, x0c + 1] * fx * (1 - fy)
             + src[y0c + 1, x0c] * (1 - fx) * fy + src[y0c + 1, x0c + 1] * fx * fy)
        out[y0:y0 + yy.shape[0]] = np.where(valid, v, 255).astype(np.uint8)
    return out


# ------------------------------------------------------------------ OCR
def colored_mask(rgb: np.ndarray) -> np.ndarray:
    """Farbige Tinte (Kugelschreiber, Stempel): deutlich gesättigte Pixel. Schwarzer/grauer Text bleibt außen vor."""
    mx = rgb.max(axis=2).astype(np.int16)
    mn = rgb.min(axis=2).astype(np.int16)
    core = ((mx - mn) >= 45) & (mx >= 50)
    # Randpixel des Strichs (Antialiasing) mit einbeziehen, damit kein Rest der Tinte stehen bleibt
    grown = core.copy()
    grown[1:, :] |= core[:-1, :]
    grown[:-1, :] |= core[1:, :]
    grown[:, 1:] |= core[:, :-1]
    grown[:, :-1] |= core[:, 1:]
    return grown


def _render_rgb(page, dpi: int) -> np.ndarray:
    pix = page.get_pixmap(dpi=dpi, colorspace=fitz.csRGB, alpha=False)
    a = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.stride)
    return a[:, :pix.width * 3].reshape(pix.height, pix.width, 3).copy()


def ocr_page(page, tessdata: str, language: str = "deu", preprocess: bool = True):
    """Gibt (Wörter, dpi, Winkel) zurück. Wörter: (x0, y0, x1, y1, text, block, zeile) in Seitenkoordinaten."""
    dpi = choose_dpi(page)
    rgb = _render_rgb(page, dpi)
    colored = colored_mask(rgb)
    lum = (rgb[..., 0] * 0.299 + rgb[..., 1] * 0.587 + rgb[..., 2] * 0.114).astype(np.uint8)
    if colored.sum() > 0.0002 * colored.size:
        # Farbige Unterschrift auf dem Text: Tinte auf Papierfarbe setzen, damit der Text wieder lesbar wird
        lum = lum.copy()
        lum[colored] = 255
    img = lum
    angle = 0.0
    if preprocess:
        img = normalize(img)
        if noise_level(img) > 12:
            img = normalize(denoise(img))
        angle = estimate_skew(img)
        if angle:
            img = rotate(img, angle)  # Schräglage ausgleichen
    h, w = img.shape
    gray = fitz.Pixmap(fitz.csGRAY, w, h, img.tobytes(), 0)
    clean = fitz.Pixmap(fitz.csRGB, gray)  # MuPDF-OCR liefert bei Graustufen-Pixmaps keinen Text
    clean.set_dpi(dpi, dpi)
    with fitz.open("pdf", clean.pdfocr_tobytes(language=language, tessdata=tessdata)) as od:
        opage = od[0]
        raw = opage.get_text("words", sort=True)
        sx, sy = w / opage.rect.width, h / opage.rect.height  # Punkte -> Pixel
    zoom = 72.0 / dpi
    t = math.radians(angle)
    c, s = math.cos(t), math.sin(t)
    cx, cy = (w - 1) / 2.0, (h - 1) / 2.0
    words = []
    for x0, y0, x1, y1, txt, blk, ln, _wn in raw:
        corners = [(x0 * sx, y0 * sy), (x1 * sx, y0 * sy), (x0 * sx, y1 * sy), (x1 * sx, y1 * sy)]
        if angle:  # Rückrechnung ins Originalbild: rotate() tastet src = R(angle) * ziel ab
            pts = []
            for px, py in corners:
                dx, dy = px - cx, py - cy
                pts.append((c * dx - s * dy + cx, s * dx + c * dy + cy))
            corners = pts
        xs = [p[0] for p in corners]
        ys = [p[1] for p in corners]
        words.append((min(xs) * zoom, min(ys) * zoom, max(xs) * zoom, max(ys) * zoom, txt, blk, ln))
    return words, dpi, angle


def ocr_worker(path: str, pno: int, tessdata: str, language: str, preprocess: bool, password: str | None = None):
    """Für Hilfsprozesse: Seite pno eines Dokuments erkennen (Passwort wird mitgegeben, da Prozesse getrennt sind)."""
    from .pdf import open_doc
    with open_doc(path, password) as doc:
        return pno, ocr_page(doc[pno], tessdata, language, preprocess)[0]


def page_is_blank(page, dpi: int = 150) -> bool:
    """Leere Seite (nur Papierstruktur/Rauschen, keine Tinte)? Auf dem Rohbild gemessen –
    vor der Kontrastanhebung, sonst würde Rauschen zu Schrift verstärkt."""
    pix = page.get_pixmap(dpi=dpi, colorspace=fitz.csGRAY, alpha=False)
    img = _to_array(pix).astype(np.float32)
    bg = float(np.median(img))
    ink = np.count_nonzero(img < bg - 45)
    return ink / img.size < 0.0015


def find_ink_components(gray: np.ndarray, dpi: int, exclude: np.ndarray | None = None,
                        ink: np.ndarray | None = None):
    """Zusammenhängende Tintenflecken (Handschrift, Zeichnungen). Liefert Rechtecke in Pixeln:
    (x0, y0, x1, y1, Tintenpixel). Text (exclude-Maske) wird vorher ausgeblendet.
    Arbeitet auf halber Auflösung; Striche einer Unterschrift werden per Dilatation verbunden."""
    h, w = gray.shape
    if ink is None:
        ink = gray < (np.median(gray) - 45)
    if exclude is not None:
        ink &= ~exclude
    h2, w2 = h // 2 * 2, w // 2 * 2
    ds = ink[:h2, :w2].reshape(h2 // 2, 2, w2 // 2, 2).max(axis=(1, 3))
    dil = np.zeros_like(ds)
    for dy in range(-2, 3):
        for dx in range(-2, 3):
            ys = slice(max(0, dy), ds.shape[0] + min(0, dy))
            yd = slice(max(0, -dy), ds.shape[0] + min(0, -dy))
            xs = slice(max(0, dx), ds.shape[1] + min(0, dx))
            xd = slice(max(0, -dx), ds.shape[1] + min(0, -dx))
            dil[yd, xd] |= ds[ys, xs]
    label = np.zeros(dil.shape, dtype=np.int32)
    out = []
    cur = 0
    H, W = dil.shape
    for y0, x0 in zip(*np.nonzero(dil)):
        if label[y0, x0]:
            continue
        cur += 1
        stack = [(y0, x0)]
        label[y0, x0] = cur
        ys, xs = [], []
        while stack:
            y, x = stack.pop()
            ys.append(y)
            xs.append(x)
            for ny, nx in ((y - 1, x), (y + 1, x), (y, x - 1), (y, x + 1)):
                if 0 <= ny < H and 0 <= nx < W and dil[ny, nx] and not label[ny, nx]:
                    label[ny, nx] = cur
                    stack.append((ny, nx))
        bx0, bx1 = min(xs) * 2, (max(xs) + 1) * 2
        by0, by1 = min(ys) * 2, (max(ys) + 1) * 2
        n_ink = int(np.count_nonzero(ink[by0:by1, bx0:bx1]))
        out.append((bx0, by0, min(bx1, w), min(by1, h), n_ink))
    return out


def colored_ink_page(page, dpi: int = 150):
    """Maske der farbigen Tinte einer Seite (Pixel), oder None wenn keine vorhanden ist."""
    rgb = _render_rgb(page, dpi)
    m = colored_mask(rgb)
    return m if m.sum() > 0.0002 * m.size else None
