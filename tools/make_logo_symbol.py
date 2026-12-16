"""Schneidet das Dokument-Symbol aus schwarzwerk/assets/logo.png aus.

- Eng auf das Symbol zugeschnitten (ohne Schriftzug).
- Weißer Hintergrund AUSSEN wird transparent (Flutfüllung vom Bildrand aus),
  die weiße Seite INNEN bleibt weiß.
- Kantenpixel (Antialiasing) werden halbtransparent statt grau, damit keine helle Kante bleibt.

Aufruf:  python tools/make_logo_symbol.py   ->  schwarzwerk/assets/symbol.png
"""
from collections import deque
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "schwarzwerk" / "assets" / "logo.png"
DST = ROOT / "schwarzwerk" / "assets" / "symbol.png"
BOX = (100, 14, 244, 157)   # Symbolbereich im Logo (x0, y0, x1, y1), Schriftzug liegt darunter
BG_MIN = 205                # heller als das (alle Kanäle) gilt als Hintergrund-Kandidat
GRAY_SAT = 40               # nur unbunte Pixel (Rot des Bandes bleibt unberührt)


def main() -> None:
    img = np.array(Image.open(SRC).convert("RGB")).astype(np.int16)
    x0, y0, x1, y1 = BOX
    crop = img[y0:y1, x0:x1]
    h, w, _ = crop.shape
    lum = crop.mean(axis=2)
    sat = crop.max(axis=2) - crop.min(axis=2)
    light = (crop.min(axis=2) >= BG_MIN) & (sat <= GRAY_SAT)

    # Flutfüllung vom Rand: alles helle, das mit dem Rand verbunden ist, ist Hintergrund
    bg = np.zeros((h, w), dtype=bool)
    q = deque((y, x) for y in range(h) for x in (0, w - 1) if light[y, x])
    q.extend((y, x) for x in range(w) for y in (0, h - 1) if light[y, x])
    for y, x in q:
        bg[y, x] = True
    while q:
        y, x = q.popleft()
        for ny, nx in ((y - 1, x), (y + 1, x), (y, x - 1), (y, x + 1)):
            if 0 <= ny < h and 0 <= nx < w and light[ny, nx] and not bg[ny, nx]:
                bg[ny, nx] = True
                q.append((ny, nx))

    alpha = np.full((h, w), 255, dtype=np.int16)
    alpha[bg] = 0
    # Kante: unbunte Pixel direkt am Hintergrund -> schwarz mit Deckkraft aus der Helligkeit
    edge = np.zeros_like(bg)
    edge[1:, :] |= bg[:-1, :]
    edge[:-1, :] |= bg[1:, :]
    edge[:, 1:] |= bg[:, :-1]
    edge[:, :-1] |= bg[:, 1:]
    edge &= ~bg & (sat <= GRAY_SAT)
    out = np.dstack([crop, alpha]).astype(np.int16)
    out[edge, 0:3] = 0
    out[edge, 3] = np.clip(255 - lum[edge], 0, 255)

    # eng zuschneiden auf sichtbare Pixel
    ys, xs = np.nonzero(out[:, :, 3] > 8)
    out = out[ys.min():ys.max() + 1, xs.min():xs.max() + 1]
    Image.fromarray(out.astype(np.uint8), "RGBA").save(DST)
    print(f"{DST.relative_to(ROOT)}: {out.shape[1]}x{out.shape[0]} px")


if __name__ == "__main__":
    main()
