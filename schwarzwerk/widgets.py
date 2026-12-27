"""Bausteine der Oberfläche."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QEvent, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QIcon, QPixmap
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFormLayout, QFrame, QHBoxLayout, QHeaderView, QLabel,
    QListWidget, QListWidgetItem, QMenu, QProgressBar, QPushButton, QTreeWidget, QTreeWidgetItem,
    QVBoxLayout, QWidget,
)

from . import detect, theme

ROLE_TERM = Qt.UserRole
ROLE_GROUP = Qt.UserRole + 1
MANUAL_GROUP = "Eigene Begriffe"
GROUP_HINT = {
    "Name": "Personennamen",
    "Adresse": "Straße, Hausnummer, PLZ und Ort",
    "Organisation": "Firmen, Kliniken, Schulen, Behörden …",
    "Sonstiges": "Telefon, E-Mail, IBAN, Datum, Ausweis-/Steuernummern, Webadressen",
    "Unterschrift": "Erkannte handschriftliche Unterschriften – Vorschlag, bitte prüfen",
}


class Wordmark(QWidget):
    """Schriftzug „SchwärzWerk“: „Schwärz“ steht wie geschwärzt in einem Balken, „Werk“ immer in Markenrot #E1394F.
    Hell: schwarzer Balken, weiße Schrift. Dunkel: umgekehrt, damit der Balken sichtbar bleibt."""

    def __init__(self, px: int = 20, parent=None):
        super().__init__(parent)
        self.px = px
        self.setAccessibleName("SchwärzWerk")

    def _font(self):
        from PySide6.QtGui import QFont
        f = QFont()
        f.setFamilies(["Segoe UI Variable Display", "Segoe UI", "Inter", "DejaVu Sans"])
        f.setPixelSize(self.px)
        f.setWeight(QFont.Bold)
        return f

    def _layout(self):
        """(Schriftmaße, Balken, Grundlinie, Beginn von „Werk“, Gesamtbreite)"""
        from PySide6.QtCore import QRectF
        from PySide6.QtGui import QFontMetricsF
        fm = QFontMetricsF(self._font())
        pad_x, pad_y = self.px * 0.30, self.px * 0.30
        box = QRectF(1, 1, fm.horizontalAdvance("Schwärz") + 2 * pad_x, fm.capHeight() + 2 * pad_y)
        werk = box.right() + self.px * 0.14
        return fm, box, box.bottom() - pad_y, werk, werk + fm.horizontalAdvance("Werk") + 2

    def sizeHint(self):
        _, box, _, _, w = self._layout()
        return QSize(round(w + 0.5), round(box.bottom() + 1.5))

    def minimumSizeHint(self):
        return self.sizeHint()

    def paintEvent(self, _e):
        from PySide6.QtGui import QPainter, QPainterPath
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        _, box, y, werk, _ = self._layout()
        p.translate(0, max(0.0, (self.height() - box.bottom() - 1) / 2))
        p.setPen(Qt.NoPen)
        dark = theme.is_dark()
        p.setBrush(QColor("#ffffff" if dark else theme.BRAND_BLACK))
        p.drawRoundedRect(box, self.px * 0.16, self.px * 0.16)
        for text, x, color in (("Schwärz", box.left() + self.px * 0.30, theme.BRAND_BLACK if dark else "#ffffff"),
                               ("Werk", werk, theme.ACCENT)):
            path = QPainterPath()
            path.addText(x, y, self._font(), text)
            p.setBrush(QColor(color))
            p.drawPath(path)
        p.end()


def _esc(text: str) -> str:
    import html
    return html.escape(text)


def relative_time(iso: str | None) -> str:
    """„heute 14:32“, „gestern 09:10“, „vor 3 Tagen“, „12.03.2026“."""
    if not iso:
        return ""
    from datetime import datetime
    try:
        t = datetime.fromisoformat(iso)
    except ValueError:
        return ""
    now = datetime.now()
    days = (now.date() - t.date()).days
    if days == 0:
        return f"heute {t:%H:%M}"
    if days == 1:
        return f"gestern {t:%H:%M}"
    if 1 < days < 7:
        return f"vor {days} Tagen"
    return f"{t:%d.%m.%Y}"


def color_dot(color: str, size: int = 10) -> QIcon:
    from PySide6.QtGui import QPainter
    pm = QPixmap(size, size)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.setBrush(QColor(color))
    p.setPen(Qt.NoPen)
    p.drawEllipse(0, 0, size, size)
    p.end()
    return QIcon(pm)


# ---------------------------------------------------------------- Startbildschirm
class ElideLabel(QLabel):
    """Einzeilig; zu lange Texte werden mit … gekürzt."""

    def minimumSizeHint(self):
        return QSize(40, super().minimumSizeHint().height())

    def paintEvent(self, _e):
        from PySide6.QtGui import QPainter
        p = QPainter(self)
        p.setPen(self.palette().color(self.foregroundRole()))
        p.setFont(self.font())
        text = self.fontMetrics().elidedText(self.text(), Qt.ElideMiddle, self.width())
        p.drawText(self.rect(), Qt.AlignLeft | Qt.AlignVCenter, text)
        p.end()


class CompactBar(QWidget):
    """Werkzeugleiste, die bei wenig Platz verzichtbare Teile ausblendet, statt das Fenster zu verbreitern."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.optional: list[QWidget] = []     # in dieser Reihenfolge ausblenden

    def _base_width(self) -> int:
        """Breite, die ohne die verzichtbaren Teile nötig ist."""
        lay = self.layout()
        lay.invalidate()          # sonst zählt nach dem Aus-/Einblenden noch der alte Zwischenwert
        return lay.minimumSize().width() - sum(self._cost(w) for w in self.optional if not w.isHidden())

    def _cost(self, w: QWidget) -> int:
        return max(w.minimumSizeHint().width(), w.minimumWidth()) + self.layout().spacing()

    def minimumSizeHint(self):
        if self.layout() is None:
            return super().minimumSizeHint()
        return QSize(self._base_width(), self.layout().minimumSize().height())

    def fit(self):
        if self.layout() is None:
            return
        need = self._base_width() + sum(self._cost(w) for w in self.optional)
        for w in self.optional:
            hide = need > self.width()
            if hide:
                need -= self._cost(w)
            if w.isHidden() != hide:          # nur echte Änderungen, sonst entstünde eine Endlosschleife
                w.setVisible(not hide)

    def event(self, e):
        r = super().event(e)
        if e.type() in (QEvent.Resize, QEvent.LayoutRequest):   # auch wenn sich ein Text in der Leiste ändert
            self.fit()
        return r


def file_chip(path: str, bg: str, fg: str) -> QLabel:
    """Blatt mit Dateityp (PDF, DOCX, JPG …) – bewusst keine Vorschau des Inhalts."""
    lab = QLabel(Path(path).suffix.lstrip(".").upper()[:4])
    lab.setFixedSize(38, 44)
    lab.setAlignment(Qt.AlignHCenter | Qt.AlignBottom)
    lab.setStyleSheet(f"background:{bg}; color:{fg}; font-size:8pt; font-weight:700; padding-bottom:5px;"
                      "border-radius:3px; border-top-right-radius:11px;")
    return lab


def _file_menu(parent, path: str, has_session: bool, remove, forget, pos, fresh=None):
    m = QMenu(parent)
    if fresh:
        m.addAction(theme.make_icon("refresh", 16), "Neu beginnen", lambda: fresh(path))
    m.addAction(theme.make_icon("close", 16), "Aus Liste entfernen", lambda: remove(path))
    if has_session:
        m.addAction(theme.make_icon("trash", 16), "Gemerkten Stand löschen", lambda: forget(path))
    m.exec(pos)


class RecentList(QListWidget):
    """Liste „Zuletzt geöffnet“: Entf oder Rechtsklick entfernt einen Eintrag."""
    removeRequested = Signal(str)
    sessionRemove = Signal(str)
    has_session: set = set()

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_Delete and self.currentItem() is not None:
            self.removeRequested.emit(self.currentItem().data(Qt.UserRole))
            return
        super().keyPressEvent(e)

    def contextMenuEvent(self, e):
        it = self.itemAt(e.pos())
        if it is not None:
            path = it.data(Qt.UserRole)
            _file_menu(self, path, path in self.has_session, self.removeRequested.emit, self.sessionRemove.emit,
                       e.globalPos())


class DropZone(QFrame):
    """Ablagefläche; ein Klick irgendwo darauf öffnet die Dateiauswahl."""
    clicked = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("DropZone")
        self.setCursor(Qt.PointingHandCursor)

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.LeftButton and self.rect().contains(e.position().toPoint()):
            self.clicked.emit()


class ContinueCard(QFrame):
    """Das zuletzt bearbeitete Dokument mit gemerktem Stand."""
    resumeRequested = Signal(str)
    freshRequested = Signal(str)
    removeRequested = Signal(str)
    sessionRemove = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("Continue")
        self.path = ""
        self.row = QHBoxLayout(self)
        self.row.setContentsMargins(18, 16, 18, 16)
        self.row.setSpacing(16)
        self.chip = QLabel()
        self.name = ElideLabel()
        self.name.setObjectName("ContinueName")
        self.note = ElideLabel()
        texts = QVBoxLayout()
        texts.setSpacing(3)
        texts.addWidget(self.name)
        texts.addWidget(self.note)
        self.btn = QPushButton("Fortsetzen")
        self.btn.setObjectName("Primary")
        self.btn.clicked.connect(lambda: self.resumeRequested.emit(self.path))
        self.row.addWidget(self.chip)
        self.row.addLayout(texts, 1)
        self.fresh_btn = QPushButton("Neu beginnen")
        self.fresh_btn.setObjectName("Link")
        self.fresh_btn.setToolTip("Dokument ohne den gemerkten Stand öffnen. Der Stand bleibt, bis Sie einen neuen merken.")
        self.fresh_btn.clicked.connect(lambda: self.freshRequested.emit(self.path))
        buttons = QVBoxLayout()
        buttons.setSpacing(2)
        buttons.addWidget(self.btn)
        buttons.addWidget(self.fresh_btn, 0, Qt.AlignHCenter)
        self.row.addLayout(buttons)

    def set_file(self, path: str, note: str):
        self.path = path
        chip = file_chip(path, "#ffffff", theme.BRAND_BLACK)
        self.row.replaceWidget(self.chip, chip)
        self.chip.hide()
        self.chip.deleteLater()
        self.chip = chip
        self.name.setText(Path(path).name)
        self.note.setText(note.replace(" · ", ", "))
        self.setToolTip(path)

    def contextMenuEvent(self, e):
        _file_menu(self, self.path, True, self.removeRequested.emit, self.sessionRemove.emit, e.globalPos(),
                   self.freshRequested.emit)


class WelcomePage(QWidget):
    """Startseite: links ein neues Dokument, rechts weiterarbeiten. Ohne Verlauf stehen rechts die drei Schritte."""
    openRequested = Signal()
    projectRequested = Signal()
    recentChosen = Signal(str)
    resumeRequested = Signal(str)
    freshRequested = Signal(str)
    recentRemove = Signal(str)
    recentClear = Signal()
    sessionRemove = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        outer = QHBoxLayout(self)
        outer.setContentsMargins(32, 28, 32, 24)
        inner = QWidget()
        inner.setMaximumWidth(1240)
        outer.addStretch(1)
        outer.addWidget(inner, 100)
        outer.addStretch(1)
        cols = QHBoxLayout(inner)
        cols.setContentsMargins(0, 0, 0, 0)
        cols.setSpacing(40)

        # --- links: neues Dokument
        self.drop = DropZone()
        self.drop.setMinimumHeight(280)
        self.drop.setMaximumHeight(560)
        self.drop.clicked.connect(self.openRequested)
        d = QVBoxLayout(self.drop)
        d.setContentsMargins(24, 24, 24, 24)
        d.setSpacing(12)
        self.drop_icon = QLabel()
        title = QLabel("Neues Dokument schwärzen")
        title.setObjectName("DropTitle")
        title.setWordWrap(True)
        hint = QLabel("Datei hierher ziehen oder auswählen.\nPDF, Word, Scan oder Foto.")
        hint.setProperty("muted", True)
        self.open_btn = QPushButton("Datei auswählen")
        self.open_btn.setObjectName("Primary")
        self.open_btn.setMinimumHeight(42)
        self.open_btn.setMinimumWidth(170)
        self.open_btn.clicked.connect(self.openRequested)
        d.addStretch(1)
        for w in (self.drop_icon, title, hint):
            w.setAlignment(Qt.AlignCenter)
            d.addWidget(w)
        d.addSpacing(10)
        d.addWidget(self.open_btn, 0, Qt.AlignHCenter)
        d.addStretch(1)
        self.project_btn = QPushButton("Gespeicherten Arbeitsstand öffnen")
        self.project_btn.setObjectName("Link")
        self.project_btn.setToolTip("Projektdatei öffnen, die Sie mit „Stand speichern unter …“ angelegt haben")
        self.project_btn.clicked.connect(self.projectRequested)
        left = QVBoxLayout()
        left.setSpacing(12)
        left.addWidget(self.drop, 100)
        left.addWidget(self.project_btn, 0, Qt.AlignLeft)
        left.addStretch(1)
        cols.addLayout(left, 5)

        # --- rechts: weiterarbeiten / zuletzt geöffnet / erste Schritte
        self.continue_label = QLabel("Weiterarbeiten")
        self.continue_label.setObjectName("Section")
        self.card = ContinueCard()
        self.card.resumeRequested.connect(self.resumeRequested)
        self.card.freshRequested.connect(self.freshRequested)
        self.card.removeRequested.connect(self.recentRemove)
        self.card.sessionRemove.connect(self.sessionRemove)
        self.recent_label = QLabel("Zuletzt geöffnet")
        self.recent_label.setObjectName("Section")
        self.clear_btn = QPushButton("Liste leeren")
        self.clear_btn.setObjectName("Link")
        self.clear_btn.setToolTip("Alle Einträge aus „Zuletzt geöffnet“ entfernen (die Dateien bleiben)")
        self.clear_btn.clicked.connect(self.recentClear)
        self.recent = RecentList()
        self.recent.setObjectName("Recent")
        self.recent.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.recent.removeRequested.connect(self.recentRemove)
        self.recent.sessionRemove.connect(self.sessionRemove)
        self.recent.itemActivated.connect(lambda it: self.recentChosen.emit(it.data(Qt.UserRole)))
        self.recent.itemClicked.connect(lambda it: self.recentChosen.emit(it.data(Qt.UserRole)))
        head = QHBoxLayout()
        head.addWidget(self.recent_label)
        head.addStretch()
        head.addWidget(self.clear_btn)
        right = QVBoxLayout()
        right.setSpacing(12)
        right.addWidget(self.continue_label)
        right.addWidget(self.card)
        right.addSpacing(10)
        right.addLayout(head)
        right.addWidget(self.recent, 1)
        self.steps = self._first_steps()
        right.addWidget(self.steps)
        right.addStretch(0)
        cols.addLayout(right, 7)
        self.retheme()

    @staticmethod
    def _first_steps() -> QWidget:
        box = QWidget()
        lay = QVBoxLayout(box)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(26)
        head = QLabel("So geht es")
        head.setObjectName("Section")
        lay.addWidget(head)
        for n, (name, text) in enumerate((
                ("Öffnen", "SchwärzWerk liest das Dokument, auch eingescannte Seiten."),
                ("Prüfen", "Gefundene Namen, Adressen und andere Angaben an- oder abwählen."),
                ("Speichern", "Sie erhalten eine geschwärzte Kopie. Das Original bleibt unverändert.")), 1):
            num = QLabel(str(n))
            num.setObjectName("StepNumber")
            num.setFixedSize(30, 30)
            num.setAlignment(Qt.AlignCenter)
            title = QLabel(name)
            title.setObjectName("Section")
            desc = QLabel(text)
            desc.setProperty("muted", True)
            desc.setWordWrap(True)
            texts = QVBoxLayout()
            texts.setSpacing(3)
            texts.addWidget(title)
            texts.addWidget(desc)
            row = QHBoxLayout()
            row.setSpacing(16)
            row.addWidget(num, 0, Qt.AlignTop)
            row.addLayout(texts, 1)
            lay.addLayout(row)
        lay.addStretch(1)
        return box

    def retheme(self):
        """Farbabhängige Teile neu zeichnen (nach Hell/Dunkel-Wechsel)."""
        self.drop_icon.setPixmap(theme.make_icon("drop", 44, theme.ACCENT).pixmap(44, 44))
        self.project_btn.setIcon(theme.make_icon("bookmark", 18))
        self.set_recent(self._paths, self._times, self._notes)

    _paths: list = []
    _times: dict = {}
    _notes: dict = {}

    def set_recent(self, paths: list[str], times: dict | None = None, notes: dict | None = None):
        """notes: Pfad -> Hinweis auf einen gemerkten Bearbeitungsstand."""
        self._paths, self._times, self._notes = list(paths), dict(times or {}), dict(notes or {})
        self.recent.has_session = set(self._notes)
        self.recent.clear()
        paths = [p for p in paths if Path(p).exists()]
        self.steps.setVisible(not paths)
        current = next((p for p in paths if p in self._notes), None)   # jüngstes Dokument mit gemerktem Stand
        for w in (self.continue_label, self.card):
            w.setVisible(current is not None)
        if current:
            self.card.set_file(current, self._notes[current])
        rest = [p for p in paths if p != current]
        for p in rest:
            it = QListWidgetItem()
            it.setData(Qt.UserRole, p)
            it.setData(Qt.AccessibleTextRole, Path(p).name)
            it.setToolTip(p + (f"\n{self._notes[p]}" if p in self._notes else ""))
            it.setSizeHint(QSize(0, 64))
            self.recent.addItem(it)
            self.recent.setItemWidget(it, self._row(p))
        self.recent_label.setVisible(bool(rest))
        self.clear_btn.setVisible(bool(paths))
        self.recent.setVisible(bool(paths))

    def _row(self, path: str) -> QWidget:
        c = theme.colors()
        row = QWidget()
        row.setAttribute(Qt.WA_TransparentForMouseEvents)
        row.setStyleSheet("background: transparent;")
        lay = QHBoxLayout(row)
        lay.setContentsMargins(4, 8, 8, 8)
        lay.setSpacing(16)
        name = ElideLabel(Path(path).name)
        name.setStyleSheet("font-weight: 600;")
        folder = ElideLabel(str(Path(path).parent))
        folder.setProperty("muted", True)
        texts = QVBoxLayout()
        texts.setSpacing(1)
        texts.addWidget(name)
        texts.addWidget(folder)
        lay.addWidget(file_chip(path, c["border"], c["text"]))
        lay.addLayout(texts, 1)
        if path in self._notes:
            mark = QLabel("Stand gemerkt")
            mark.setStyleSheet(f"color: {'#ff7a8b' if theme.is_dark() else theme.ACCENT}; font-weight: 600;")
            lay.addWidget(mark)
        when = QLabel(relative_time(self._times.get(path)))
        when.setProperty("muted", True)
        when.setMinimumWidth(100)
        when.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        lay.addWidget(when)
        return row


# ---------------------------------------------------------------- Schrittanzeige
class StepIndicator(QWidget):
    STEPS = ("Öffnen", "Prüfen", "Speichern")

    def __init__(self, parent=None):
        super().__init__(parent)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)
        self.labels = []
        for i, s in enumerate(self.STEPS):
            lbl = QLabel()
            self.labels.append(lbl)
            lay.addWidget(lbl)
            if i < len(self.STEPS) - 1:
                sep = QLabel("›")
                sep.setProperty("muted", True)
                lay.addWidget(sep)
        self.set_step(0)

    def set_step(self, n: int):
        c = theme.colors()
        for i, (lbl, s) in enumerate(zip(self.labels, self.STEPS)):
            done, cur = i < n, i == n
            mark = "✓" if done else str(i + 1)
            bg = theme.ACCENT if cur else ("#2f9e44" if done else c["border"])
            fg = "white" if (cur or done) else c["muted"]
            lbl.setText(f"<span style='background:{bg};color:{fg};border-radius:9px;'>&nbsp;{mark}&nbsp;</span>"
                        f"&nbsp;<span style='color:{c['text'] if cur else c['muted']};"
                        f"font-weight:{600 if cur else 400}'>{s}</span>")


# ---------------------------------------------------------------- Fortschritt
class ProgressBanner(QFrame):
    cancelRequested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("Card")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(12, 8, 12, 8)
        self.label = ElideLabel()
        self.bar = QProgressBar()
        self.bar.setFixedHeight(8)
        self.bar.setMinimumWidth(200)
        self.cancel = QPushButton("Abbrechen")
        self.cancel.clicked.connect(self.cancelRequested)
        lay.addWidget(self.label, 1)
        lay.addWidget(self.bar, 1)
        lay.addWidget(self.cancel)
        self.hide()

    def start(self, text: str, cancellable: bool = True):
        self.label.setText(text)
        self.bar.setRange(0, 0)
        self.cancel.setVisible(cancellable)
        self.cancel.setEnabled(True)
        self.show()

    def update_progress(self, i: int, n: int, text: str):
        self.bar.setRange(0, n)
        self.bar.setValue(i)
        self.label.setText(text)


# ---------------------------------------------------------------- Miniaturen
class ThumbList(QListWidget):
    pageChosen = Signal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setViewMode(QListWidget.IconMode)
        self.setFlow(QListWidget.TopToBottom)
        self.setWrapping(False)
        self.setMovement(QListWidget.Static)
        self.setIconSize(QSize(96, 130))
        self.setSpacing(6)
        self.setFixedWidth(128)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.currentRowChanged.connect(lambda r: r >= 0 and self.pageChosen.emit(r))

    def set_pages(self, pixmaps: list[QPixmap]):
        self.blockSignals(True)
        self.clear()
        for i, pm in enumerate(pixmaps):
            it = QListWidgetItem(QIcon(self._framed(pm if pm is not None else self._blank())), str(i + 1))
            it.setTextAlignment(Qt.AlignHCenter)
            self.addItem(it)
        self.blockSignals(False)

    def update_page(self, i: int, pm: QPixmap):
        """Miniatur nachreichen, sobald die Seite gerendert ist."""
        it = self.item(i)
        if it is not None and pm is not None:
            it.setIcon(QIcon(self._framed(pm)))

    @staticmethod
    def _blank() -> QPixmap:
        pm = QPixmap(92, 126)
        pm.fill(QColor("white"))
        return pm

    @staticmethod
    def _framed(pm: QPixmap) -> QPixmap:
        from PySide6.QtGui import QPainter
        sm = pm.scaled(92, 126, Qt.KeepAspectRatio, Qt.SmoothTransformation)
        out = QPixmap(sm.width() + 4, sm.height() + 4)
        out.fill(Qt.transparent)
        p = QPainter(out)
        p.fillRect(3, 3, sm.width(), sm.height(), QColor(0, 0, 0, 50))
        p.drawPixmap(1, 1, sm)
        p.setPen(QColor("#b8bec7"))
        p.drawRect(1, 1, sm.width() - 1, sm.height() - 1)
        p.end()
        return out

    def set_current(self, page: int):
        self.blockSignals(True)
        self.setCurrentRow(page)
        self.blockSignals(False)


# ---------------------------------------------------------------- Trefferbaum
class FindingsTree(QTreeWidget):
    """Gruppiert nach Kategorie. Haken an der Gruppe = Filter, Haken am Begriff = schwärzen."""
    termToggled = Signal(str, bool)
    groupToggled = Signal(str, bool)
    termClicked = Signal(str)
    termHovered = Signal(str)
    categoryChange = Signal(str, str)   # Begriff, neue Kategorie
    termRemove = Signal(str)
    termColor = Signal(str)             # Schwärzungsfarbe für Begriff wählen
    termColorReset = Signal(str)        # Begriff wieder in Kategorie-Farbe
    groupColor = Signal(str)            # Schwärzungsfarbe für Kategorie wählen

    CAT_FOR_GROUP = {"Name": "PERSON", "Adresse": "ADRESSE", "Organisation": "ORG", "Sonstiges": "SONSTIGES"}

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setColumnCount(2)
        self.setHeaderLabels(["Gefundene Daten", "Stellen"])
        self.header().setStretchLastSection(False)
        self.header().setSectionResizeMode(0, QHeaderView.Stretch)
        self.header().setSectionResizeMode(1, QHeaderView.ResizeToContents)
        self.setRootIsDecorated(True)
        self.setAnimated(True)
        self.setMouseTracking(True)
        self.setContextMenuPolicy(Qt.CustomContextMenu)
        self.customContextMenuRequested.connect(self._menu)
        self.itemChanged.connect(self._changed)
        self.itemClicked.connect(self._clicked)
        self.itemEntered.connect(lambda it, _c: self.termHovered.emit(it.data(0, ROLE_TERM) or ""))
        self._filter = ""
        self._collapsed: set[str] = set()
        self.itemCollapsed.connect(lambda it: self._collapsed.add(it.data(0, ROLE_GROUP)))
        self.itemExpanded.connect(lambda it: self._collapsed.discard(it.data(0, ROLE_GROUP)))
        self._empty = QLabel("Keine Treffer gefunden.\n\nEigenen Begriff unten hinzufügen\noder auf der Seite "
                             "einen Bereich schwärzen (B).", self.viewport())
        self._empty.setObjectName("Empty")
        self._empty.setAlignment(Qt.AlignCenter)
        self._empty.setWordWrap(True)
        self._empty.hide()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._empty.setGeometry(self.viewport().rect())

    def current_term(self) -> str | None:
        it = self.currentItem()
        return it.data(0, ROLE_TERM) if it is not None else None

    def keyPressEvent(self, e):
        """Leertaste = an/abwählen, Entf = Begriff entfernen (rückgängig mit Strg+Z)."""
        it = self.currentItem()
        if it is not None and e.key() in (Qt.Key_Space, Qt.Key_Delete):
            term, group = it.data(0, ROLE_TERM), it.data(0, ROLE_GROUP)
            if e.key() == Qt.Key_Space and (term or group) and it.flags() & Qt.ItemIsUserCheckable:
                it.setCheckState(0, Qt.Unchecked if it.checkState(0) == Qt.Checked else Qt.Checked)
                return
            if e.key() == Qt.Key_Delete and term:
                QTimer.singleShot(0, lambda: self.termRemove.emit(term))
                return
        super().keyPressEvent(e)

    def leaveEvent(self, e):
        self.termHovered.emit("")
        super().leaveEvent(e)

    def populate(self, findings: dict[str, str], checked: dict[str, bool], groups_on: dict[str, bool],
                 stats: dict[str, tuple[int, list[int]]], contexts: dict[str, str], unsure=()):
        self.blockSignals(True)
        scroll = self.verticalScrollBar().value()
        keep = self.current_term()  # Auswahl erhalten -> Tastatursteuerung bleibt an derselben Stelle
        self.clear()
        self._empty.setVisible(not findings)
        self._empty.setGeometry(self.viewport().rect())
        buckets: dict[str, list[str]] = {g: [] for g in list(detect.GROUPS) + [MANUAL_GROUP]}
        for term, cat in findings.items():
            buckets[detect.group_of(cat) or MANUAL_GROUP].append(term)
        f = self._filter.casefold()
        for g, terms in buckets.items():
            if g == MANUAL_GROUP and not terms:
                continue
            terms = sorted(terms, key=lambda t: (t in unsure, t.casefold()))  # unsichere ans Ende
            shown = [t for t in terms if f in t.casefold()]
            top = QTreeWidgetItem([f"{g}", str(len(terms))])
            top.setData(0, ROLE_GROUP, g)
            top.setIcon(0, color_dot(theme.GROUP_COLORS.get(g if g != MANUAL_GROUP else None)))
            font = top.font(0)
            font.setBold(True)
            top.setFont(0, font)
            top.setToolTip(0, GROUP_HINT.get(g, "Von Ihnen hinzugefügte Begriffe"))
            on = groups_on.get(g, True)
            if not terms:  # leere Kategorie: gedämpft, ohne Aufklapper
                top.setForeground(0, QColor(theme.colors()["muted"]))
                top.setText(1, "–")
                font.setBold(False)
                top.setFont(0, font)
            if g != MANUAL_GROUP:
                top.setFlags(top.flags() | Qt.ItemIsUserCheckable)
                top.setCheckState(0, Qt.Checked if on else Qt.Unchecked)
                if not on:
                    top.setText(0, f"{g}  · aus")
                    top.setToolTip(0, "Diese Kategorie wird nicht geschwärzt")
            self.addTopLevelItem(top)
            for t in shown:
                n, pages = stats.get(t, (0, []))
                ch = QTreeWidgetItem([f"{t}  ?" if t in unsure else t, str(n) if n else "–"])
                ch.setData(0, ROLE_TERM, t)
                ch.setFlags(ch.flags() | Qt.ItemIsUserCheckable)
                ch.setCheckState(0, Qt.Checked if checked.get(t) else Qt.Unchecked)
                if not on:
                    ch.setDisabled(True)
                cat = findings[t]
                tip = f"Kategorie: {detect.CATEGORIES.get(cat, cat)}"
                if pages:
                    tip += f"\nSeite(n): {', '.join(str(p + 1) for p in pages[:12])}"
                else:
                    tip += "\nNicht als ganzes Wort auf den Seiten gefunden"
                if t in unsure:
                    ch.setForeground(0, QColor(theme.colors()["muted"]))
                    tip += "\nUnsicher: wahrscheinlich kein Name. Haken setzen, um zu schwärzen."
                if t in contexts:
                    tip += f"\n\n… {contexts[t]} …"
                ch.setToolTip(0, tip)
                ch.setToolTip(1, f"{n} Stelle(n)")
                if not n:
                    ch.setForeground(1, QColor(theme.WARN))
                top.addChild(ch)
                if t == keep:
                    self.setCurrentItem(ch)
            top.setExpanded(g not in self._collapsed)
        self.verticalScrollBar().setValue(scroll)
        self.blockSignals(False)

    def set_filter_text(self, text: str):
        self._filter = text

    def _changed(self, it: QTreeWidgetItem, col: int):
        """Nicht direkt weiterreichen: der Empfänger baut den Baum neu auf und würde das Element löschen,
        während Qt noch dessen Signal verarbeitet (Absturz). Daher ans Ende der Ereignisschleife verschieben."""
        if col != 0:
            return
        on = it.checkState(0) == Qt.Checked
        term, group = it.data(0, ROLE_TERM), it.data(0, ROLE_GROUP)
        if term:
            QTimer.singleShot(0, lambda: self.termToggled.emit(term, on))
        elif group:
            QTimer.singleShot(0, lambda: self.groupToggled.emit(group, on))

    def _clicked(self, it: QTreeWidgetItem, _col: int):
        if it.data(0, ROLE_TERM):
            self.termClicked.emit(it.data(0, ROLE_TERM))

    def term_menu(self, term: str, cat: str, checked: bool, has_color: bool = False) -> QMenu:
        m = QMenu(self)
        m.addAction("Nicht schwärzen" if checked else "Schwärzen",
                    lambda: self.termToggled.emit(term, not checked))
        m.addAction("Schwärzungsfarbe …", lambda: self.termColor.emit(term))
        if has_color:
            m.addAction("Farbe der Kategorie verwenden", lambda: self.termColorReset.emit(term))
        sub = m.addMenu("Kategorie ändern")
        for g, c in self.CAT_FOR_GROUP.items():
            a = sub.addAction(color_dot(theme.GROUP_COLORS[g]), g, lambda c=c: self.categoryChange.emit(term, c))
            a.setEnabled(detect.group_of(cat) != g)
        m.addSeparator()
        m.addAction("Aus der Liste entfernen", lambda: self.termRemove.emit(term))
        return m

    def _menu(self, pos):
        it = self.itemAt(pos)
        if not it:
            return
        if it.data(0, ROLE_TERM):
            self.contextRequested(it.data(0, ROLE_TERM), self.viewport().mapToGlobal(pos))
        elif it.data(0, ROLE_GROUP) and it.parent() is None:
            m = QMenu(self)
            m.addAction("Schwärzungsfarbe der Kategorie …",
                        lambda: self.groupColor.emit(it.data(0, ROLE_GROUP)))
            m.exec(self.viewport().mapToGlobal(pos))

    def contextRequested(self, term: str, gpos):  # wird vom Hauptfenster ersetzt
        pass


# ---------------------------------------------------------------- Dialoge
class SettingsDialog(QDialog):
    def __init__(self, parent, values: dict, nlp_ok: bool, ocr_ok: bool):
        super().__init__(parent)
        self.setWindowTitle("Einstellungen")
        self.setMinimumWidth(460)
        self._cc: dict[str, str] = dict(values.get("cat_colors", {}))
        form = QFormLayout()
        form.setVerticalSpacing(12)
        self.ner = QCheckBox("Namen, Orte und Organisationen per KI erkennen")
        self.ner.setChecked(values["ner"] and nlp_ok)
        self.ner.setEnabled(nlp_ok)
        self.ner.setToolTip("Lokales Sprachmodell (spaCy). Ohne: nur Muster wie Telefon, E-Mail, IBAN …")
        self.ocr = QCheckBox("Texterkennung (OCR) auf allen PDF-Seiten erzwingen")
        self.ocr.setChecked(values["ocr"])
        self.ocr.setEnabled(ocr_ok)
        self.ocr.setToolTip("Reine Scans werden immer automatisch erkannt. Nur für gemischte Seiten nötig "
                            "(Text + eingescannte Bereiche). Langsamer.")
        self.theme = QComboBox()
        self.theme.addItems(["Wie Windows", "Hell", "Dunkel"])
        self.theme.setCurrentIndex(["system", "light", "dark"].index(values["theme"]))
        self.recent = QCheckBox("Zuletzt geöffnete Dateien merken")
        self.recent.setChecked(values["recent"])
        self.recent.setToolTip("Nur Dateipfade, lokal auf diesem PC gespeichert.")
        form.addRow("Erkennung:", self.ner)
        form.addRow("", self.ocr)
        form.addRow("Design:", self.theme)
        form.addRow("Verlauf:", self.recent)
        self.update_requested = False
        upd = QPushButton("Nach Updates suchen …")
        upd.setToolTip("Speichert die Einstellungen und sucht nach einer neuen Version. Es werden keine "
                       "Dokumentdaten gesendet.")
        upd.clicked.connect(self._request_update)
        form.addRow("Version:", upd)
        self.color_buttons: dict[str, QPushButton] = {}
        from .theme import REDACT_DEFAULT, REDACT_ORDER
        self._defaults = REDACT_DEFAULT
        for g in REDACT_ORDER:
            b = QPushButton()
            b.setMinimumWidth(120)
            b.setToolTip("Klicken, um die Schwärzungsfarbe zu ändern")
            b.clicked.connect(lambda _=False, g=g: self._pick(g))
            self.color_buttons[g] = b
            form.addRow(f"Farbe „{g if g != 'Bereich' else 'Bereiche (Zeichnung)'}“:", b)
        reset = QPushButton("Standardfarben wiederherstellen")
        reset.clicked.connect(self._reset)
        form.addRow("", reset)
        self._refresh_buttons()
        note = QLabel("🔒 Alle Einstellungen und Verarbeitungen bleiben auf diesem PC.")
        note.setProperty("muted", True)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.button(QDialogButtonBox.Cancel).setText("Abbrechen")
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay = QVBoxLayout(self)
        lay.addLayout(form)
        lay.addSpacing(8)
        lay.addWidget(note)
        lay.addWidget(bb)

    def _request_update(self):
        self.update_requested = True
        self.accept()

    def _current(self, g: str) -> str:
        return self._cc.get(g, self._defaults[g])

    def _refresh_buttons(self):
        for g, b in self.color_buttons.items():
            c = self._current(g)
            b.setText(c.upper())
            b.setStyleSheet(f"background:{c}; color:{'#000' if QColor(c).lightness() > 140 else '#fff'};"
                            "border-radius:6px; padding:5px 12px;")

    def _pick(self, g: str):
        from PySide6.QtWidgets import QColorDialog
        c = QColorDialog.getColor(QColor(self._current(g)), self, f"Schwärzungsfarbe: {g}")
        if c.isValid():
            self._cc[g] = c.name()
            self._refresh_buttons()

    def _reset(self):
        self._cc.clear()
        self._refresh_buttons()

    def values(self) -> dict:
        return {"ner": self.ner.isChecked(), "ocr": self.ocr.isChecked(),
                "theme": ["system", "light", "dark"][self.theme.currentIndex()], "recent": self.recent.isChecked(),
                "cat_colors": {g: c for g, c in self._cc.items() if c != self._defaults.get(g)}}


SHORTCUTS = [
    ("Strg+O", "Dokument öffnen"),
    ("Strg+S", "Geschwärzt speichern"),
    ("Strg+Z / Strg+Y", "Rückgängig / Wiederholen"),
    ("B", "Werkzeug „Bereich schwärzen“ ein/aus"),
    ("Esc", "Bereichs-Werkzeug beenden"),
    ("O", "Original / geschwärzte Ansicht umschalten"),
    ("Strg+Mausrad, Strg + / Strg −", "Zoomen"),
    ("Strg+0 / Strg+9 / Strg+1", "Seitenbreite / ganze Seite / 100 %"),
    ("F3 / Umschalt+F3", "Nächste / vorherige geschwärzte Stelle"),
    ("Strg+F, dann Enter", "Trefferliste durchsuchen, zum Treffer springen"),
    ("Leertaste / Entf (in der Liste)", "Begriff an-/abwählen / entfernen"),
    ("Strg+R", "Dokument erneut analysieren"),
    ("Strg+H", "Zur Startseite"),
    ("Strg+M", "Bearbeitungsstand merken (später weitermachen)"),
    ("Strg+Umschalt+S", "Bearbeitungsstand als Projektdatei (.swproj) speichern"),
    ("Bild ↑ / Bild ↓", "Vorherige / nächste Seite"),
    ("Klick auf Balken", "Stelle schwärzen / nicht schwärzen"),
    ("Rechtsklick auf Balken", "Optionen (Kategorie ändern, entfernen …)"),
    ("Rechtsklick auf Bereich", "Bereich entfernen"),
    ("F1", "Diese Übersicht"),
]


def shortcuts_html() -> str:
    rows = "".join(f"<tr><td style='padding:3px 16px 3px 0'><b>{k}</b></td><td>{v}</td></tr>" for k, v in SHORTCUTS)
    return f"<table>{rows}</table>"
