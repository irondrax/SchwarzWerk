"""Erscheinungsbild: Windows-11-ähnliches Design, hell/dunkel, App-Icon."""
from __future__ import annotations

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPalette, QPixmap
from PySide6.QtWidgets import QApplication

ACCENT = "#E1394F"          # Markenrot (Logo „Werk“)
ACCENT_HOVER = "#c92f44"
ACCENT_PRESSED = "#b02a3c"
BRAND_BLACK = "#111111"     # Logo „Schwarz“
WARN = "#e67700"            # Warnhinweise (Bernstein, unterscheidbar vom Akzent)
GROUP_COLORS = {"Unterschrift": "#343a40", "Name": "#e8590c", "Adresse": "#1c7ed6", "Organisation": "#7950f2",
                "Sonstiges": "#2f9e44", None: "#868e96"}

LIGHT = dict(bg="#f3f4f6", surface="#ffffff", surface2="#f8f9fa", border="#dde1e6", text="#1f2328",
             muted="#6b7280", canvas="#e5e7eb", hover="#f1f2f4", sel="#fde4e7")
DARK = dict(bg="#1e1f22", surface="#2b2d31", surface2="#313338", border="#3f4248", text="#e6e7e9",
            muted="#9aa0a6", canvas="#17181a", hover="#35373c", sel="#4a2128")

# Schwärzungsfarben: deckend, gut voneinander unterscheidbar (auch für Rot-Grün-Schwäche:
# Blau/Orange/Violett/Grau als Kontrast). Eigene Farben werden in den Einstellungen gespeichert.
REDACT_DEFAULT = {
    "Name": "#c92a2a",
    "Adresse": "#1864ab",
    "Organisation": "#6741d9",
    "Sonstiges": "#2b8a3e",
    "Eigene Begriffe": "#495057",
    "Unterschrift": "#000000",
    "Bereich": "#000000",
}
REDACT_ORDER = ["Name", "Adresse", "Organisation", "Sonstiges", "Unterschrift", "Eigene Begriffe", "Bereich"]


def redact_color(term: str, group: str, term_colors: dict, cat_colors: dict) -> str:
    """Farbe eines Balkens: eigene Begriff-Farbe > Kategorie-Farbe > Standard."""
    return term_colors.get(term) or cat_colors.get(group) or REDACT_DEFAULT.get(group, "#000000")


def hex_rgb(color: str) -> tuple[float, float, float]:
    c = color.lstrip("#")
    return tuple(int(c[i:i + 2], 16) / 255.0 for i in (0, 2, 4))


_current = "light"


def is_dark() -> bool:
    return _current == "dark"


def colors() -> dict:
    return DARK if is_dark() else LIGHT


def system_dark() -> bool:
    try:
        return QApplication.styleHints().colorScheme() == Qt.ColorScheme.Dark
    except Exception:
        return False


def _qss(c: dict) -> str:
    return f"""
* {{ font-family: "Segoe UI Variable Text", "Segoe UI", sans-serif; font-size: 10pt; }}
QMainWindow, QDialog {{ background: {c['bg']}; }}
QWidget#Header {{ background: {c['surface']}; border-bottom: 1px solid {c['border']}; }}
QWidget#SidePanel, QWidget#ViewBar, QFrame#Card {{ background: {c['surface']}; }}
QFrame#Card {{ border: 1px solid {c['border']}; border-radius: 10px; }}
QLabel {{ color: {c['text']}; }}
QLabel[muted="true"] {{ color: {c['muted']}; }}
QLabel#Title {{ font-size: 20pt; font-weight: 600; }}
QLabel#AppName {{ font-size: 13pt; font-weight: 600; }}
QLabel#Badge {{ background: rgba(47,158,68,0.12); color: #2f9e44; border-radius: 10px; padding: 3px 10px;
               font-weight: 600; }}
QPushButton, QToolButton {{ background: {c['surface']}; color: {c['text']}; border: 1px solid {c['border']};
    border-radius: 6px; padding: 5px 12px; }}
QPushButton:hover, QToolButton:hover {{ background: {c['hover']}; }}
QPushButton:pressed, QToolButton:pressed {{ background: {c['sel']}; }}
QPushButton:checked, QToolButton:checked {{ background: {c['sel']}; border-color: {ACCENT}; }}
QPushButton:disabled, QToolButton:disabled {{ color: {c['muted']}; background: {c['surface2']}; }}
QPushButton#Primary {{ background: {ACCENT}; color: white; border: none; font-weight: 600; padding: 7px 18px; }}
QPushButton#Primary:hover {{ background: {ACCENT_HOVER}; }}
QPushButton#Primary:pressed {{ background: {ACCENT_PRESSED}; }}
QToolButton#Segment {{ border-radius: 0; padding: 5px 14px; }}
QToolButton#SegmentLeft {{ border-top-right-radius: 0; border-bottom-right-radius: 0; padding: 5px 14px; }}
QToolButton#SegmentRight {{ border-top-left-radius: 0; border-bottom-left-radius: 0; border-left: none;
    padding: 5px 14px; }}
QToolButton#SegmentLeft:checked, QToolButton#SegmentRight:checked {{ background: {ACCENT}; color: white;
    border-color: {ACCENT}; }}
QFrame#DropZone {{ background: {c['surface']}; border: 2px dashed {c['muted']}; border-radius: 12px; }}
QFrame#DropZone:hover {{ border-color: {ACCENT}; }}
QLabel#DropTitle {{ font-size: 18pt; font-weight: 700; }}
QLabel#Section {{ font-size: 13pt; font-weight: 600; }}
QFrame#Continue {{ background: {'#0b0b0c' if c is DARK else BRAND_BLACK}; border: 1px solid {c['border'] if c is DARK
    else BRAND_BLACK}; border-radius: 10px; }}
QFrame#Continue QLabel {{ color: #c3c7cd; background: transparent; }}
QFrame#Continue QLabel#ContinueName {{ color: #ffffff; font-size: 12pt; font-weight: 600; }}
QPushButton#Link {{ background: transparent; border: none; padding: 5px 4px; }}
QPushButton#Link:hover, QPushButton#Link:focus {{ color: {ACCENT}; text-decoration: underline; }}
QFrame#Continue QPushButton#Link {{ color: #c3c7cd; }}
QFrame#Continue QPushButton#Link:hover, QFrame#Continue QPushButton#Link:focus {{ color: #ffffff; }}
QListWidget#Recent {{ background: transparent; border: none; }}
QListWidget#Recent::item {{ border-top: 1px solid {c['border']}; border-radius: 0; padding: 0; }}
QLabel#DialogTitle {{ font-size: 15pt; font-weight: 700; }}
QTextBrowser#Notes {{ background: {c['surface']}; padding: 8px 10px; }}
QLabel#StepNumber {{ background: {c['text']}; color: {c['bg']}; border-radius: 15px; font-weight: 700; }}
QToolButton#HeaderText {{ border: none; background: transparent; padding: 5px 10px; }}
QToolButton#HeaderText:hover {{ background: {c['hover']}; }}
QFrame#SuccessBar {{ background: rgba(47,158,68,0.12); border: 1px solid rgba(47,158,68,0.45); border-radius: 8px; }}
QLabel#Empty {{ color: {c['muted']}; padding: 18px; }}
QPushButton#Primary:disabled {{ background: {c['border']}; color: {c['muted']}; }}
QPushButton#Big {{ font-size: 11pt; padding: 9px 22px; }}
QToolButton {{ padding: 5px 8px; }}
QLineEdit, QComboBox {{ background: {c['surface']}; color: {c['text']}; border: 1px solid {c['border']};
    border-radius: 6px; padding: 5px 8px; selection-background-color: {ACCENT}; }}
QLineEdit:focus {{ border-color: {ACCENT}; }}
QTreeWidget, QListWidget, QTextBrowser {{ background: {c['surface']}; color: {c['text']};
    border: 1px solid {c['border']}; border-radius: 8px; outline: 0; }}
QTreeWidget::item, QListWidget::item {{ padding: 3px 2px; border-radius: 4px; }}
QTreeWidget::item:hover, QListWidget::item:hover {{ background: {c['hover']}; }}
QTreeWidget::item:selected, QListWidget::item:selected {{ background: {c['sel']}; color: {c['text']}; }}
QHeaderView::section {{ background: {c['surface2']}; color: {c['muted']}; border: none;
    border-bottom: 1px solid {c['border']}; padding: 4px; }}
QProgressBar {{ background: {c['surface2']}; border: none; border-radius: 4px; height: 8px; text-align: center;
    color: transparent; }}
QProgressBar::chunk {{ background: {ACCENT}; border-radius: 4px; }}
QSlider::groove:horizontal {{ height: 4px; background: {c['border']}; border-radius: 2px; }}
QSlider::handle:horizontal {{ background: {ACCENT}; width: 14px; margin: -6px 0; border-radius: 7px; }}
QSplitter::handle {{ background: {c['border']}; }}
QStatusBar {{ background: {c['surface']}; color: {c['muted']}; border-top: 1px solid {c['border']}; }}
QMenu {{ background: {c['surface']}; color: {c['text']}; border: 1px solid {c['border']}; padding: 4px; }}
QMenu::item {{ padding: 5px 20px; border-radius: 4px; }}
QMenu::item:selected {{ background: {c['sel']}; }}
QToolTip {{ background: {c['surface']}; color: {c['text']}; border: 1px solid {c['border']}; padding: 4px; }}
QScrollBar:vertical {{ width: 10px; background: transparent; }}
QScrollBar::handle:vertical {{ background: {c['border']}; border-radius: 5px; min-height: 30px; }}
QScrollBar:horizontal {{ height: 10px; background: transparent; }}
QScrollBar::handle:horizontal {{ background: {c['border']}; border-radius: 5px; min-width: 30px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QCheckBox {{ color: {c['text']}; spacing: 8px; }}
QCheckBox::indicator, QTreeWidget::indicator {{ width: 15px; height: 15px; border-radius: 4px;
    border: 1.5px solid {c['muted']}; background: {c['surface']}; }}
QCheckBox::indicator:checked, QTreeWidget::indicator:checked {{ background: {ACCENT}; border-color: {ACCENT};
    image: url(:/sw/check.svg); }}
QCheckBox::indicator:disabled, QTreeWidget::indicator:disabled {{ background: {c['surface2']};
    border-color: {c['border']}; }}
QCheckBox::indicator:checked:disabled, QTreeWidget::indicator:checked:disabled {{ background: {c['border']}; }}
"""


def _register_check_icon():
    """Häkchen-Grafik für Checkboxen (als Datei im Temp-Ordner, Qt-Stylesheets brauchen eine URL)."""
    import tempfile
    from pathlib import Path
    f = Path(tempfile.gettempdir()) / "schwarzwerk_check.svg"
    if not f.exists():
        f.write_text('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 16 16"><path d="M3.5 8.5l3 3 6-7" '
                     'fill="none" stroke="white" stroke-width="2.2" stroke-linecap="round" '
                     'stroke-linejoin="round"/></svg>', encoding="utf-8")
    return f.as_posix()


def apply(app: QApplication, mode: str = "system") -> None:
    """mode: system | light | dark"""
    global _current
    _current = ("dark" if system_dark() else "light") if mode == "system" else mode
    c = colors()
    app.setStyle("Fusion")
    pal = QPalette()
    for role, key in ((QPalette.Window, "bg"), (QPalette.Base, "surface"), (QPalette.AlternateBase, "surface2"),
                      (QPalette.Button, "surface"), (QPalette.Text, "text"), (QPalette.WindowText, "text"),
                      (QPalette.ButtonText, "text"), (QPalette.ToolTipBase, "surface"),
                      (QPalette.ToolTipText, "text"), (QPalette.PlaceholderText, "muted")):
        pal.setColor(role, QColor(c[key]))
    pal.setColor(QPalette.Highlight, QColor(ACCENT))
    pal.setColor(QPalette.HighlightedText, QColor("white"))
    app.setPalette(pal)
    app.setStyleSheet(_qss(c).replace(":/sw/check.svg", _register_check_icon()))


def _dpr() -> float:
    app = QApplication.instance()
    try:
        return max(1.0, app.primaryScreen().devicePixelRatio()) if app else 1.0
    except Exception:
        return 1.0


def _asset(name: str):
    import sys
    from pathlib import Path
    for base in (Path(getattr(sys, "_MEIPASS", "")) / "schwarzwerk" / "assets",
                 Path(__file__).resolve().parent / "assets"):
        if (base / name).is_file():
            return base / name
    return None


def logo_symbol_pixmap(size: int) -> QPixmap | None:
    """Ausgeschnittenes Logo-Symbol (transparenter Hintergrund außen, weiße Seite innen),
    quadratisch zentriert und in Bildschirmauflösung. None, wenn die Datei fehlt."""
    f = _asset("symbol.png")
    if f is None:
        return None
    src = QPixmap(str(f))
    if src.isNull():
        return None
    dpr = _dpr()
    px = max(1, round(size * dpr))
    scaled = src.scaled(px, px, Qt.KeepAspectRatio, Qt.SmoothTransformation)
    out = QPixmap(px, px)
    out.fill(Qt.transparent)
    p = QPainter(out)
    p.setRenderHint(QPainter.SmoothPixmapTransform)
    p.drawPixmap((px - scaled.width()) // 2, (px - scaled.height()) // 2, scaled)
    p.end()
    out.setDevicePixelRatio(dpr)
    return out


def app_icon_pixmap(size: int = 256) -> QPixmap:
    """App-Icon: Symbol aus dem Logo; ohne Bilddatei das selbst gezeichnete Symbol."""
    logo = logo_symbol_pixmap(size)
    if logo is not None:
        return logo
    pm = QPixmap(size, size)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    s = size / 64.0
    page = QPainterPath()
    page.addRoundedRect(QRectF(12 * s, 6 * s, 40 * s, 52 * s), 5 * s, 5 * s)
    p.fillPath(page, QColor("#ffffff"))
    p.setPen(QColor("#c9ced6"))
    p.drawPath(page)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(ACCENT))
    p.drawRoundedRect(QRectF(12 * s, 6 * s, 40 * s, 8 * s), 4 * s, 4 * s)
    p.drawRect(QRectF(12 * s, 10 * s, 40 * s, 4 * s))
    for i, (w, black) in enumerate([(30, False), (22, True), (28, False), (16, True), (26, False)]):
        p.setBrush(QColor("#111111") if black else QColor("#c5cad3"))
        h = 5 if black else 3
        y = 20 + i * 7 - (1 if black else 0)
        p.drawRoundedRect(QRectF(18 * s, y * s, w * s, h * s), 1.2 * s, 1.2 * s)
    p.end()
    return pm


def app_icon() -> QIcon:
    icon = QIcon()
    for sz in (16, 24, 32, 48, 64, 128, 256):
        icon.addPixmap(app_icon_pixmap(sz))
    return icon


# ---------------------------------------------------------------- Symbole (selbst gezeichnet, scharf auf jeder Größe)
def make_icon(name: str, size: int = 20, color: str | None = None) -> QIcon:
    """Einfache Liniensymbole. name: undo, redo, gear, help, refresh, folder, plus, minus, trash, close, file."""
    from PySide6.QtCore import QPointF
    from PySide6.QtGui import QPainterPath, QPen
    col = QColor(color or colors()["text"])
    dpr = _dpr()
    px = max(1, round(size * dpr))  # in Bildschirmauflösung zeichnen -> scharf auf HiDPI
    pm = QPixmap(px, px)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    s = px / 24.0
    pen = QPen(col, 2.0 * s, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
    p.setPen(pen)
    p.setBrush(Qt.NoBrush)

    def line(*pts):
        path = QPainterPath(QPointF(pts[0][0] * s, pts[0][1] * s))
        for x, y in pts[1:]:
            path.lineTo(x * s, y * s)
        p.drawPath(path)

    if name in ("undo", "redo"):
        flip = -1 if name == "redo" else 1
        cx = 12 * s
        def X(x):  # Spiegelung für "redo"
            return (24 - x) * s if flip < 0 else x * s
        path = QPainterPath(QPointF(X(7), 9 * s))
        path.cubicTo(QPointF(X(12), 2.5 * s), QPointF(X(20), 4 * s), QPointF(X(20), 13 * s))
        path.cubicTo(QPointF(X(20), 17.5 * s), QPointF(X(17), 19.5 * s), QPointF(X(13), 19.5 * s))
        p.drawPath(path)
        head = QPainterPath(QPointF(X(3), 9 * s))
        head.lineTo(X(7), 5 * s)
        head.lineTo(X(7), 13 * s)
        head.closeSubpath()
        p.setBrush(col)
        p.drawPath(head)
        p.setBrush(Qt.NoBrush)
    elif name == "drop":
        line((12, 3), (12, 15))
        line((7, 10.5), (12, 15.5), (17, 10.5))
        line((4.5, 20.5), (19.5, 20.5))
    elif name == "external":
        line((10, 5), (5, 5), (5, 19), (19, 19), (19, 14))
        line((14, 4.5), (19.5, 4.5), (19.5, 10))
        line((19, 5), (11, 13))
    elif name == "gear":
        import math
        for k in range(8):
            a = k * math.pi / 4
            cx, cy = 12 + 8.2 * math.cos(a), 12 + 8.2 * math.sin(a)
            p.save()
            p.translate(cx * s, cy * s)
            p.rotate(k * 45)
            p.setBrush(col)
            p.setPen(Qt.NoPen)
            p.drawRoundedRect(-2.2 * s, -2.2 * s, 4.4 * s, 4.4 * s, 1 * s, 1 * s)
            p.restore()
        p.setPen(pen)
        p.setBrush(Qt.NoBrush)
        p.drawEllipse(QPointF(12 * s, 12 * s), 6.5 * s, 6.5 * s)
        p.drawEllipse(QPointF(12 * s, 12 * s), 2.6 * s, 2.6 * s)
    elif name == "help":
        p.drawEllipse(QPointF(12 * s, 12 * s), 9.5 * s, 9.5 * s)
        path = QPainterPath(QPointF(9 * s, 9.3 * s))
        path.cubicTo(QPointF(9 * s, 6.5 * s), QPointF(15 * s, 6.5 * s), QPointF(15 * s, 9.3 * s))
        path.cubicTo(QPointF(15 * s, 11.2 * s), QPointF(12 * s, 11.2 * s), QPointF(12 * s, 13.8 * s))
        p.drawPath(path)
        p.setPen(Qt.NoPen)
        p.setBrush(col)
        p.drawEllipse(QPointF(12 * s, 17 * s), 1.3 * s, 1.3 * s)
    elif name == "refresh":
        path = QPainterPath(QPointF(19.5 * s, 12 * s))
        path.arcTo(4.5 * s, 4.5 * s, 15 * s, 15 * s, 0, -300)
        p.drawPath(path)
        p.setPen(Qt.NoPen)
        p.setBrush(col)
        head = QPainterPath(QPointF(20.5 * s, 4.5 * s))
        head.lineTo(20.5 * s, 10.5 * s)
        head.lineTo(14.5 * s, 9 * s)
        head.closeSubpath()
        p.drawPath(head)
    elif name == "folder":
        path = QPainterPath(QPointF(3 * s, 7 * s))
        path.lineTo(9 * s, 7 * s)
        path.lineTo(11 * s, 9.5 * s)
        path.lineTo(21 * s, 9.5 * s)
        path.lineTo(21 * s, 19 * s)
        path.lineTo(3 * s, 19 * s)
        path.closeSubpath()
        p.drawPath(path)
    elif name == "plus":
        line((12, 5), (12, 19))
        line((5, 12), (19, 12))
    elif name == "minus":
        line((5, 12), (19, 12))
    elif name == "close":
        line((6, 6), (18, 18))
        line((18, 6), (6, 18))
    elif name == "trash":
        line((4, 7), (20, 7))
        line((9, 7), (9, 4.5), (15, 4.5), (15, 7))
        path = QPainterPath(QPointF(6 * s, 7 * s))
        path.lineTo(7 * s, 19.5 * s)
        path.lineTo(17 * s, 19.5 * s)
        path.lineTo(18 * s, 7 * s)
        p.drawPath(path)
        line((10, 11), (10, 16))
        line((14, 11), (14, 16))
    elif name == "home":
        path = QPainterPath(QPointF(4 * s, 11 * s))
        path.lineTo(12 * s, 4 * s)
        path.lineTo(20 * s, 11 * s)
        p.drawPath(path)
        path = QPainterPath(QPointF(6.5 * s, 10 * s))
        path.lineTo(6.5 * s, 20 * s)
        path.lineTo(17.5 * s, 20 * s)
        path.lineTo(17.5 * s, 10 * s)
        p.drawPath(path)
        line((10, 20), (10, 15), (14, 15), (14, 20))
    elif name == "sun":
        import math
        p.drawEllipse(QPointF(12 * s, 12 * s), 4 * s, 4 * s)
        for k in range(8):
            a = k * math.pi / 4
            line((12 + 7 * math.cos(a), 12 + 7 * math.sin(a)), (12 + 9.5 * math.cos(a), 12 + 9.5 * math.sin(a)))
    elif name == "moon":
        path = QPainterPath()
        path.addEllipse(QPointF(12 * s, 12 * s), 8 * s, 8 * s)
        cut = QPainterPath()
        cut.addEllipse(QPointF(16.5 * s, 8.5 * s), 7 * s, 7 * s)
        p.setPen(Qt.NoPen)
        p.setBrush(col)
        p.drawPath(path.subtracted(cut))
    elif name == "open":
        path = QPainterPath(QPointF(3 * s, 18 * s))
        path.lineTo(3 * s, 6 * s)
        path.lineTo(9 * s, 6 * s)
        path.lineTo(11 * s, 8.5 * s)
        path.lineTo(19 * s, 8.5 * s)
        path.lineTo(19 * s, 11 * s)
        p.drawPath(path)
        path = QPainterPath(QPointF(3 * s, 18 * s))
        path.lineTo(6.5 * s, 11 * s)
        path.lineTo(22 * s, 11 * s)
        path.lineTo(18.5 * s, 18 * s)
        path.closeSubpath()
        p.drawPath(path)
    elif name == "bookmark":
        path = QPainterPath(QPointF(6.5 * s, 3.5 * s))
        path.lineTo(17.5 * s, 3.5 * s)
        path.lineTo(17.5 * s, 20.5 * s)
        path.lineTo(12 * s, 16 * s)
        path.lineTo(6.5 * s, 20.5 * s)
        path.closeSubpath()
        p.drawPath(path)
    elif name == "next":
        line((9, 5), (16, 12), (9, 19))
    elif name == "prev":
        line((15, 5), (8, 12), (15, 19))
    elif name == "file":
        path = QPainterPath(QPointF(6 * s, 3 * s))
        path.lineTo(14 * s, 3 * s)
        path.lineTo(19 * s, 8 * s)
        path.lineTo(19 * s, 21 * s)
        path.lineTo(6 * s, 21 * s)
        path.closeSubpath()
        p.drawPath(path)
    p.end()
    pm.setDevicePixelRatio(dpr)
    return QIcon(pm)
