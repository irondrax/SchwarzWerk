"""Bausteine der Oberfläche."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QSize, Qt, QTimer, Signal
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
    """Logo-Schriftzug „SchwarzWerk“: „Werk“ immer in Markenrot #E1394F; „Schwarz“ schwarz im hellen Design,
    weiß im Dunkelmodus (lesbar auf dunklem Grund). Wird als Pfad gemalt (scharf in jeder Größe)."""

    def __init__(self, px: int = 20, subtitle: bool = False, align=Qt.AlignLeft, parent=None):
        super().__init__(parent)
        self.px, self.subtitle, self.align = px, subtitle, align
        self.setAccessibleName("SchwarzWerk")

    def _font(self):
        from PySide6.QtGui import QFont
        f = QFont()
        f.setFamilies(["Segoe UI Variable Display", "Segoe UI", "Inter", "DejaVu Sans"])
        f.setPixelSize(self.px)
        f.setWeight(QFont.Black if self.px >= 24 else QFont.Bold)
        return f

    def _sub_font(self):
        from PySide6.QtGui import QFont
        f = QFont()
        f.setFamilies(["Segoe UI Variable Text", "Segoe UI", "Inter", "DejaVu Sans"])
        f.setPixelSize(max(9, round(self.px * 0.32)))
        f.setLetterSpacing(QFont.AbsoluteSpacing, max(1.0, self.px * 0.08))
        f.setWeight(QFont.DemiBold)
        return f

    def sizeHint(self):
        from PySide6.QtGui import QFontMetrics
        fm = QFontMetrics(self._font())
        w = fm.horizontalAdvance("SchwarzWerk") + 6
        h = fm.height() + 4
        if self.subtitle:
            sfm = QFontMetrics(self._sub_font())
            w = max(w, sfm.horizontalAdvance("DOKUMENTENSCHWÄRZUNG") + 6)
            h += sfm.height() + 2
        return QSize(w, h)

    def minimumSizeHint(self):
        return self.sizeHint()

    def paintEvent(self, _e):
        from PySide6.QtGui import QFontMetrics, QPainter, QPainterPath
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        font = self._font()
        fm = QFontMetrics(font)
        total = fm.horizontalAdvance("SchwarzWerk")
        x = 3 if not (self.align & Qt.AlignHCenter) else (self.width() - total) / 2
        y = 2 + fm.ascent()
        black = QPainterPath()
        black.addText(x, y, font, "Schwarz")
        red = QPainterPath()
        red.addText(x + fm.horizontalAdvance("Schwarz"), y, font, "Werk")
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#ffffff" if theme.is_dark() else theme.BRAND_BLACK))
        p.drawPath(black)
        p.setBrush(QColor(theme.ACCENT))
        p.drawPath(red)
        if self.subtitle:
            sf = self._sub_font()
            sfm = QFontMetrics(sf)
            text = "DOKUMENTENSCHWÄRZUNG"
            sw = sfm.horizontalAdvance(text)
            sx = 3 if not (self.align & Qt.AlignHCenter) else (self.width() - sw) / 2
            p.setFont(sf)
            p.setPen(QColor(theme.colors()["muted"]))
            p.drawText(round(sx), round(y + fm.descent() + 2 + sfm.ascent()), text)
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
        if it is None:
            return
        m = QMenu(self)
        m.addAction(theme.make_icon("close", 16), "Aus Liste entfernen",
                    lambda: self.removeRequested.emit(it.data(Qt.UserRole)))
        if it.data(Qt.UserRole) in self.has_session:
            m.addAction(theme.make_icon("trash", 16), "Gemerkten Stand löschen",
                        lambda: self.sessionRemove.emit(it.data(Qt.UserRole)))
        m.exec(e.globalPos())


class WelcomePage(QWidget):
    openRequested = Signal()
    recentChosen = Signal(str)
    recentRemove = Signal(str)
    recentClear = Signal()
    sessionRemove = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        outer = QVBoxLayout(self)
        outer.addStretch(1)
        card = QFrame()
        card.setObjectName("Card")
        card.setMaximumWidth(620)
        lay = QVBoxLayout(card)
        lay.setContentsMargins(36, 32, 36, 28)
        lay.setSpacing(12)

        self.icon = QLabel()
        self.icon.setAlignment(Qt.AlignCenter)
        self.wordmark = Wordmark(40, subtitle=True, align=Qt.AlignHCenter)
        title = self.wordmark
        sub = QLabel("Ziehen Sie eine Datei in dieses Fenster oder wählen Sie sie aus.\n"
                     "PDF · Word (.docx) · Scans und Fotos (JPG, PNG, TIFF)")
        sub.setProperty("muted", True)
        sub.setAlignment(Qt.AlignCenter)
        btn = QPushButton("Datei auswählen …")
        btn.setObjectName("Primary")
        btn.setProperty("class", "Big")
        btn.setMinimumHeight(40)
        btn.clicked.connect(self.openRequested)
        badge = QLabel("🔒  100 % offline – keine Daten verlassen diesen PC")
        badge.setObjectName("Badge")
        badge.setAlignment(Qt.AlignCenter)

        for w in (self.icon, title, sub):
            lay.addWidget(w, 0, Qt.AlignHCenter)
        row = QHBoxLayout()
        row.addStretch()
        row.addWidget(btn)
        row.addStretch()
        lay.addLayout(row)
        brow = QHBoxLayout()
        brow.addStretch()
        brow.addWidget(badge)
        brow.addStretch()
        lay.addLayout(brow)

        self.recent_label = QLabel("Zuletzt geöffnet")
        self.recent_label.setStyleSheet("font-weight:600; margin-top:10px;")
        self.clear_btn = QPushButton("Liste leeren")
        self.clear_btn.setToolTip("Alle Einträge aus „Zuletzt geöffnet“ entfernen (die Dateien bleiben)")
        self.clear_btn.clicked.connect(self.recentClear)
        head = QHBoxLayout()
        head.addWidget(self.recent_label)
        head.addStretch()
        head.addWidget(self.clear_btn)
        self.recent = RecentList()
        self.recent.setMaximumHeight(200)
        self.recent.removeRequested.connect(self.recentRemove)
        self.recent.sessionRemove.connect(self.sessionRemove)
        self.recent.itemActivated.connect(lambda it: self.recentChosen.emit(it.data(Qt.UserRole)))
        self.recent.itemClicked.connect(lambda it: self.recentChosen.emit(it.data(Qt.UserRole)))
        lay.addLayout(head)
        lay.addWidget(self.recent)
        self.retheme()

        h = QHBoxLayout()
        h.addStretch()
        h.addWidget(card, 10)
        h.addStretch()
        outer.addLayout(h)
        outer.addStretch(2)

    def retheme(self):
        """Farbabhängige Teile neu zeichnen (nach Hell/Dunkel-Wechsel)."""
        pm = theme.app_icon_pixmap(88)
        self.icon.setPixmap(pm)
        self.clear_btn.setIcon(theme.make_icon("trash", 16))
        self.wordmark.update()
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
        muted = theme.colors()["muted"]
        for p in paths:
            when = relative_time(self._times.get(p))
            it = QListWidgetItem()
            it.setData(Qt.UserRole, p)
            it.setToolTip(p)
            it.setIcon(theme.make_icon("file", 18))
            self.recent.addItem(it)
            note = self._notes.get(p)
            badge = (f"&nbsp;&nbsp;<span style='color:{theme.ACCENT};font-weight:600'>● {_esc(note)}</span>"
                     if note else "")
            lab = QLabel(f"<b>{_esc(Path(p).name)}</b>{badge}<br><span style='color:{muted}; font-size:9pt'>"
                         f"{_esc(str(Path(p).parent))}{' · ' + when if when else ''}</span>")
            lab.setTextFormat(Qt.RichText)
            lab.setStyleSheet("background: transparent; padding-left: 4px;")
            lab.setAttribute(Qt.WA_TransparentForMouseEvents)
            it.setSizeHint(QSize(0, 44))
            self.recent.setItemWidget(it, lab)
        self.recent_label.setVisible(bool(paths))
        self.clear_btn.setVisible(bool(paths))
        self.recent.setVisible(bool(paths))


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
        self.label = QLabel()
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
