"""Erscheinungsbild: Windows-11-ähnliches Design, hell/dunkel, App-Icon."""
from __future__ import annotations

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPalette, QPixmap
from PySide6.QtWidgets import QApplication

ACCENT = "#2f6fde"
GROUP_COLORS = {"Name": "#e8590c", "Adresse": "#1c7ed6", "Organisation": "#7950f2",
                "Sonstiges": "#2f9e44", None: "#868e96"}

LIGHT = dict(bg="#f3f4f6", surface="#ffffff", surface2="#f8f9fa", border="#dde1e6", text="#1f2328",
             muted="#6b7280", canvas="#e5e7eb", hover="#eef2f7", sel="#dbe7fb")
DARK = dict(bg="#1e1f22", surface="#2b2d31", surface2="#313338", border="#3f4248", text="#e6e7e9",
            muted="#9aa0a6", canvas="#17181a", hover="#35373c", sel="#2c4a7a")

# Schwärzungsfarben: deckend, gut voneinander unterscheidbar (auch für Rot-Grün-Schwäche:
# Blau/Orange/Violett/Grau als Kontrast). Eigene Farben werden in den Einstellungen gespeichert.
REDACT_DEFAULT = {
    "Name": "#c92a2a",
    "Adresse": "#1864ab",
    "Organisation": "#6741d9",
    "Sonstiges": "#2b8a3e",
    "Eigene Begriffe": "#495057",
    "Bereich": "#000000",
}
REDACT_ORDER = ["Name", "Adresse", "Organisation", "Sonstiges", "Eigene Begriffe", "Bereich"]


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
QPushButton#Primary:hover {{ background: #255bc0; }}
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


def app_icon_pixmap(size: int = 256) -> QPixmap:
    """App-Icon: Dokument mit Schwärzungsbalken (selbst gezeichnet, keine externen Dateien)."""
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
