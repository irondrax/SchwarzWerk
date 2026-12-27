"""Grafische Oberfläche (PySide6)."""
from __future__ import annotations

import copy
import html
import json
import os
import re
import subprocess
import sys
from pathlib import Path

from PySide6.QtCore import QEvent, QSettings, QSize, Qt, QThread, QTimer, QUrl, Signal
from PySide6.QtGui import QAction, QColor, QCursor, QDesktopServices, QKeySequence
from PySide6.QtWidgets import (
    QApplication, QColorDialog, QDialog, QFrame, QProgressBar, QFileDialog, QHBoxLayout, QLabel, QLineEdit, QMainWindow, QMessageBox, QPushButton, QSlider,
    QSplitter, QStackedWidget, QTextBrowser, QToolButton, QVBoxLayout, QWidget,
)

from . import __version__, detect, engine, pdf, session, theme, updater
from .offline import block_network
from .preview import PageView
from .widgets import (
    MANUAL_GROUP, CompactBar, ElideLabel, FindingsTree, ProgressBanner, SettingsDialog, StepIndicator, ThumbList, WelcomePage, Wordmark,
    shortcuts_html,
)

FILTER = ("Dokumente und Projekte (*.pdf *.docx *.png *.jpg *.jpeg *.tif *.tiff *.bmp *.swproj);;PDF (*.pdf);;"
          "Word (*.docx);;Scans/Bilder (*.png *.jpg *.jpeg *.tif *.tiff *.bmp);;"
          "Gespeicherter Bearbeitungsstand (*.swproj)")
MAX_RECENT = 8


def plural(n: int, one: str, many: str) -> str:
    return one if n == 1 else many


def yes_no(parent, title: str, text: str, yes: str = "Ja", no: str = "Nein") -> bool:
    """Rückfrage mit deutschen Schaltflächen (Qt-Standardtexte sind englisch). Schließen = Nein."""
    box = QMessageBox(parent)
    box.setWindowTitle(title)
    box.setText(text)
    box.setIcon(QMessageBox.Question)
    yes_btn = box.addButton(yes, QMessageBox.YesRole)
    box.addButton(no, QMessageBox.NoRole)
    box.setDefaultButton(box.buttons()[-1])
    box.exec()
    return box.clickedButton() is yes_btn


def save_discard_cancel(parent, title: str, text: str) -> str:
    """'save' | 'remember' | 'discard' | 'cancel' mit deutschen Schaltflächen."""
    box = QMessageBox(parent)
    box.setWindowTitle(title)
    box.setText(text)
    box.setIcon(QMessageBox.Question)
    btns = {box.addButton("Geschwärzt speichern", QMessageBox.AcceptRole): "save",
            box.addButton("Stand merken", QMessageBox.ActionRole): "remember",
            box.addButton("Verwerfen", QMessageBox.DestructiveRole): "discard",
            box.addButton("Abbrechen", QMessageBox.RejectRole): "cancel"}
    box.setDefaultButton(next(b for b, k in btns.items() if k == "save"))
    box.exec()
    return btns.get(box.clickedButton(), "cancel")


class Analyzer(QThread):
    done = Signal(object, list)
    progress = Signal(int, int)
    failed = Signal(str)
    cancelled = Signal()

    def __init__(self, path: str, use_ner: bool, force_ocr: bool, cached: dict | None = None):
        super().__init__()
        self.path, self.use_ner, self.force_ocr = path, use_ner, force_ocr
        self.cached = cached  # gespeichertes Analyse-Ergebnis -> keine erneute Texterkennung
        self.stop = False

    def _progress(self, i, n):
        self.progress.emit(i, n)
        return not self.stop

    def run(self):
        try:
            doc = engine.load(self.path, self.force_ocr, self._progress, cached=self.cached)
            if self.stop:
                raise pdf.AnalysisCancelled()
            # beim Weitermachen kommen die Treffer aus dem gespeicherten Stand
            self.done.emit(doc, [] if self.cached else detect.detect(
                doc.text, self.use_ner, scans=doc.scan_spans()))
        except pdf.AnalysisCancelled:
            self.cancelled.emit()
        except Exception as e:  # noqa: BLE001
            self.failed.emit(str(e))


class Saver(QThread):
    done = Signal(int, list)     # Anzahl Stellen, noch lesbare Begriffe [(Begriff, Fundort)]
    failed = Signal(str)
    changed = Signal()           # Original seit der Analyse verändert

    def __init__(self, doc, dst, terms, areas, colors: dict, area_color: str, cased=()):
        super().__init__()
        self.args = (doc, dst, terms, areas, colors, area_color, cased)

    def run(self):
        doc, dst, terms, areas, colors, area_color, cased = self.args
        try:
            n = doc.redact(dst, terms, areas, lambda t: colors.get(t, "#000000"), area_color, cased)
            self.done.emit(n, engine.verify(dst, terms, cased))  # Kontrolle an der fertigen Datei
        except engine.DocumentChanged:
            self.changed.emit()
        except Exception as e:  # noqa: BLE001
            self.failed.emit(str(e))


class UpdateChecker(QThread):
    result = Signal(object)
    failed = Signal(str)

    def run(self):
        try:
            self.result.emit(updater.check())
        except Exception as e:  # noqa: BLE001
            self.failed.emit(updater.explain(e))


class UpdateInstaller(QThread):
    ok = Signal()
    failed = Signal(str)
    status = Signal(str, object, str)   # Phase, Anteil (0..1 oder None), Text

    def __init__(self, info):
        super().__init__()
        self.info = info
        self.cancel = False

    def _status(self, phase, frac, text):
        self.status.emit(phase, frac, text)
        return not self.cancel

    def run(self):
        try:
            updater.download_and_install(self.info, self._status)
            self.ok.emit()
        except Exception as e:  # noqa: BLE001
            self.failed.emit(updater.explain(e))


class UpdateDialog(QDialog):
    """Ein Fenster für den ganzen Ablauf: suchen, Neuerungen zeigen, installieren, neu starten."""
    restartRequested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Updates")
        self.setModal(True)
        self.setFixedWidth(520)
        self.state = ""
        self._info = None
        self._check: UpdateChecker | None = None
        self._inst: UpdateInstaller | None = None
        self._old: list = []          # noch laufende Prüfungen nicht vorzeitig freigeben
        lay = QVBoxLayout(self)
        lay.setContentsMargins(28, 26, 28, 20)
        lay.setSpacing(16)
        icon = QLabel()
        icon.setPixmap(theme.app_icon_pixmap(48))
        self.title = QLabel()
        self.title.setObjectName("DialogTitle")
        self.title.setWordWrap(True)
        self.text = QLabel()
        self.text.setWordWrap(True)
        self.text.setProperty("muted", True)
        texts = QVBoxLayout()
        texts.setSpacing(5)
        texts.addWidget(self.title)
        texts.addWidget(self.text)
        head = QHBoxLayout()
        head.setSpacing(18)
        head.addWidget(icon, 0, Qt.AlignTop)
        head.addLayout(texts, 1)
        lay.addLayout(head)
        self.notes = QTextBrowser()
        self.notes.setObjectName("Notes")
        self.notes.setOpenLinks(False)
        self.notes.setFixedHeight(210)
        lay.addWidget(self.notes)
        self.bar = QProgressBar()
        self.bar.setTextVisible(False)
        lay.addWidget(self.bar)
        self.privacy = QLabel("Es werden nur Programmdateien geladen. Ihre Dokumente bleiben auf diesem PC.")
        self.privacy.setProperty("muted", True)
        self.privacy.setWordWrap(True)
        lay.addWidget(self.privacy)
        lay.addSpacing(4)
        self.link = QPushButton("Auf GitHub ansehen")
        self.link.setObjectName("Link")
        self.link.setIcon(theme.make_icon("external", 16))
        self.link.setToolTip("Öffnet die Seite mit den Veröffentlichungen im Browser")
        self.link.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(updater.RELEASE_PAGE)))
        self.no = QPushButton()
        self.no.clicked.connect(self.reject)
        self.yes = QPushButton()
        self.yes.setObjectName("Primary")
        self.yes.setDefault(True)
        self.yes.clicked.connect(self._primary)
        row = QHBoxLayout()
        row.addWidget(self.link)
        row.addStretch()
        row.addWidget(self.no)
        row.addWidget(self.yes)
        lay.addLayout(row)
        self._show("start")

    def _show(self, state: str, detail: str = ""):
        self.state = state
        new = self._info.version if self._info else ""
        title, text, no, yes = {
            "start": ("Nach Updates suchen", f"Installiert ist Version {__version__}. SchwärzWerk fragt einmal bei "
                      "GitHub nach, ob es eine neuere gibt.", "Abbrechen", "Jetzt suchen"),
            "search": ("Suche nach Updates …", f"Installiert ist Version {__version__}.", "Abbrechen", ""),
            "current": ("SchwärzWerk ist aktuell", f"Version {__version__} ist die neueste Version.", "Schließen", ""),
            "found": (f"Version {new} ist verfügbar", f"Installiert ist Version {__version__}. Das Update ist klein und "
                      "in wenigen Sekunden fertig.", "Später", "Installieren"),
            "manual": (f"Version {new} ist verfügbar", "Diese Version ersetzt das ganze Programm und wird nicht von "
                       "selbst installiert. Laden Sie das ZIP herunter und entpacken Sie es.", "Später",
                       "Download-Seite öffnen"),
            "install": (f"Version {new} wird installiert", "", "Abbrechen", ""),
            "done": ("Update installiert", f"Version {new} ist nach einem Neustart von SchwärzWerk aktiv.", "Später",
                     "Neu starten"),
            "error": ("Das Update hat nicht geklappt", detail, "Schließen", "Erneut versuchen"),
        }[state]
        self.title.setText(title)
        self.text.setText(text)
        self.no.setText(no)
        self.no.setEnabled(True)
        self.yes.setText(yes)
        self.yes.setVisible(bool(yes))
        notes = (self._info.notes if self._info else "").strip()
        self.notes.setVisible(state in ("found", "manual") and bool(notes))
        if notes:
            self.notes.setMarkdown(notes)
        self.bar.setVisible(state in ("search", "install"))
        self.bar.setRange(0, 0)
        self.privacy.setVisible(state in ("start", "search", "install"))
        self.layout().activate()
        self.adjustSize()
        (self.yes if yes else self.no).setFocus()

    def _primary(self):
        if self.state in ("start", "error"):
            self.search()
        elif self.state == "found":
            self.install()
        elif self.state == "manual":
            QDesktopServices.openUrl(QUrl(updater.RELEASE_PAGE))
            self.accept()
        elif self.state == "done":
            self.restartRequested.emit()

    def search(self):
        self._info = None
        self._show("search")
        c = self._check = UpdateChecker()
        self._old.append(c)
        c.result.connect(lambda info, c=c: self._found(info) if c is self._check else None)
        c.failed.connect(lambda m, c=c: self._show("error", m) if c is self._check else None)
        c.start()

    def _found(self, info):
        self._info = info
        self._show("current" if info is None else "manual" if info.manual or not updater.is_frozen() else "found")

    def install(self):
        self._show("install")
        self._inst = UpdateInstaller(self._info)
        self._old.append(self._inst)
        self._inst.status.connect(self._status)
        self._inst.ok.connect(lambda: self._show("done"))
        self._inst.failed.connect(self._failed)
        self._inst.start()

    def _status(self, phase: str, frac, text: str):
        if self.state != "install":
            return
        self.bar.setRange(0, 0 if frac is None else 1000)
        if frac is not None:
            self.bar.setValue(int(frac * 1000))
        self.text.setText({"download": f"Wird heruntergeladen: {text}", "verify": "Der Download wird geprüft …",
                           "install": "Die neuen Dateien werden übernommen …"}.get(phase, text))

    def _failed(self, msg: str):
        if self._inst.cancel:         # selbst abgebrochen: kein Fehler
            super().reject()
        else:
            self._show("error", msg)

    def reject(self):
        """Abbrechen, Schließen, Esc. Eine laufende Installation wird erst sauber beendet."""
        if self.state == "install":
            self._inst.cancel = True
            self.no.setEnabled(False)
            self.text.setText("Wird abgebrochen …")
            return
        self._check = None            # Ergebnis einer laufenden Suche nicht mehr anzeigen
        super().reject()

    def busy(self) -> bool:
        return any(t.isRunning() for t in self._old)


def tool(text: str, tip: str, slot=None, checkable=False, icon: str | None = None) -> QToolButton:
    """Werkzeug-Schaltfläche. Mit icon: nur Symbol (größer, klar), sonst Text."""
    b = QToolButton()
    b.setToolTip(tip)
    b.setCheckable(checkable)
    if icon:
        b.setProperty("sw_icon", icon)
        b.setIcon(theme.make_icon(icon, 20))
        b.setIconSize(QSize(20, 20))
        b.setToolButtonStyle(Qt.ToolButtonIconOnly)
        b.setFixedSize(38, 34)
        b.setAccessibleName(text or tip)
    else:
        b.setText(text)
        b.setToolButtonStyle(Qt.ToolButtonTextOnly)
    if slot:
        (b.toggled if checkable else b.clicked).connect(slot)
    return b


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.settings = QSettings("SchwarzWerk", "SchwarzWerk")   # alter Name: sonst wären die Einstellungen weg
        self.opts = {
            "ner": self.settings.value("ner", True, type=bool),
            "ocr": self.settings.value("ocr", False, type=bool),
            "theme": self.settings.value("theme", "system", type=str),
            "recent": self.settings.value("remember_recent", True, type=bool),
        }
        self.setWindowTitle("SchwärzWerk")
        self.setWindowIcon(theme.app_icon())
        self.resize(1360, 860)
        self.setAcceptDrops(True)
        QApplication.instance().installEventFilter(self)
        self.drop_hint = QLabel("Dokument hier ablegen", self)
        self.drop_hint.setAlignment(Qt.AlignCenter)
        self.drop_hint.setStyleSheet(f"border:3px dashed {theme.ACCENT}; border-radius:14px; "
                                     f"background:{theme.colors()['bg']}cc; color:{theme.ACCENT};"
                                     "font-size:20pt; font-weight:600;")
        self.drop_hint.hide()

        self.path: str | None = None
        self.doc: engine.Document | None = None
        self.findings: dict[str, str] = {}
        self.checked: dict[str, bool] = {}
        self.groups_on: dict[str, bool] = {g: True for g in detect.GROUPS}
        self.unsure: set[str] = set()     # Vorschläge des Sprachmodells, die nicht von selbst geschwärzt werden
        self._unsure_seen = False         # Rückfrage dazu wurde für dieses Dokument schon gezeigt
        self.areas: list[tuple[int, object]] = []
        self.term_colors: dict[str, str] = {}   # Begriff -> eigene Schwärzungsfarbe
        self.cat_colors: dict[str, str] = json.loads(self.settings.value("cat_colors", "{}", type=str) or "{}")
        self._legend: list[tuple[str, str]] = []
        self.boxes_all = []
        self.undo_stack: list[dict] = []
        self.redo_stack: list[dict] = []
        self.dirty = False
        self.remembered = False          # aktueller Stand ist gemerkt -> keine Rückfrage beim Schließen
        self._resume: dict | None = None  # gespeicherter Stand, der nach der Analyse angewendet wird
        self._resume_exact = False        # Dokument unverändert -> auch Analyse/Bereiche übernehmen
        self._resume_areas = True
        self.worker: Analyzer | None = None
        self._old_workers: list[Analyzer] = []
        self._ctx_cache: tuple = (None, {})
        self._stats_cache: tuple = (None, {})
        self._flat_text: tuple = (None, "")
        self.saver: Saver | None = None
        self._force_close = False
        self._width_before = 0           # Fensterbreite vor dem Wechsel zur Arbeitsansicht

        self._build_header()
        self._build_workspace()
        self.welcome = WelcomePage()
        self.welcome.openRequested.connect(self.open_dialog)
        self.welcome.recentChosen.connect(self.load)
        self.welcome.resumeRequested.connect(self.resume_recent)
        self.welcome.freshRequested.connect(lambda p: self.load(p, fresh=True))
        self.welcome.projectRequested.connect(self.open_project_dialog)
        self.welcome.recentRemove.connect(self._remove_recent)
        self.welcome.recentClear.connect(self._clear_recent)
        self.welcome.sessionRemove.connect(self._delete_session)
        self.pages = QStackedWidget()
        self.pages.addWidget(self.welcome)
        self.pages.addWidget(self.workspace)
        self.pages.currentChanged.connect(lambda _: self._header_mode())
        self.pages.currentChanged.connect(lambda _: QTimer.singleShot(50, self._keep_on_screen))

        central = QWidget()
        lay = QVBoxLayout(central)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        lay.addWidget(self.header)
        lay.addWidget(self.pages)
        self.setCentralWidget(central)
        self.status = self.statusBar()
        self.status.showMessage("Bereit – alle Daten bleiben auf diesem PC.")
        self._shortcuts()
        try:  # „Wie Windows“: Wechsel des System-Designs live übernehmen
            QApplication.styleHints().colorSchemeChanged.connect(self._system_scheme_changed)
        except Exception:
            pass
        self.apply_theme()
        self._restore_geometry()
        self._refresh_recent()
        self._update_actions()
        self._header_mode()

    # ================================================================ Aufbau
    def _build_header(self):
        self.header = QWidget()
        self.header.setObjectName("Header")
        h = QHBoxLayout(self.header)
        h.setContentsMargins(14, 8, 14, 8)
        self.header_icon = QLabel()
        self.header_icon.setPixmap(theme.app_icon_pixmap(30))
        self.wordmark = Wordmark(20)
        self.steps = StepIndicator()
        self.file_label = ElideLabel()   # lange Dateinamen dürfen das Fenster nicht verbreitern
        self.file_label.setProperty("muted", True)
        self.home_btn = tool("Startseite", "Zur Startseite – die aktuelle Bearbeitung wird beendet (Strg+H)",
                             self.go_home, icon="home")
        self.home_btn.setEnabled(False)
        self.open_btn = tool("Öffnen", "Dokument öffnen (Strg+O)", self.open_dialog, icon="open")
        self.state_btn = tool("Bearbeitungsstand", "Bearbeitungsstand merken oder als Datei speichern, um später "
                              "weiterzumachen (enthält die gefundenen Daten unverschlüsselt)", icon="bookmark")
        from PySide6.QtWidgets import QMenu
        m = QMenu(self.state_btn)
        m.addAction("Stand merken\tStrg+M", self.remember_state)
        m.addAction("Stand speichern unter …\tStrg+Umschalt+S", self.save_state_as)
        self.state_btn.setMenu(m)
        self.state_btn.setPopupMode(QToolButton.InstantPopup)
        self.state_btn.setEnabled(False)
        self.theme_btn = tool("Hell/Dunkel", "Zwischen hellem und dunklem Design wechseln", self.toggle_theme,
                              icon="moon")
        self.settings_btn = tool("Einstellungen", "Einstellungen", self.open_settings, icon="gear")
        self.help_btn = tool("Hilfe", "Tastenkürzel und Hilfe (F1)", self.show_help, icon="help")
        self.github_btn = tool("GitHub", "Projektseite auf GitHub im Browser öffnen", self.open_github, icon="external")
        self.upd_btn = tool("Updates", "Nach Updates suchen – es werden keine Dokumentdaten gesendet",
                            self.check_updates, icon="refresh")
        self.save_btn = QPushButton("Geschwärzt speichern …")
        self.save_btn.setObjectName("Primary")
        self.save_btn.setToolTip("Geschwärzte Kopie speichern (Strg+S) – das Original bleibt unverändert")
        self.save_btn.clicked.connect(self.save)
        h.addWidget(self.header_icon)
        h.addWidget(self.wordmark)
        h.addSpacing(24)
        h.addWidget(self.steps)
        h.addStretch()
        h.addWidget(self.file_label)
        h.addSpacing(12)
        h.addWidget(self.home_btn)
        for w in (self.open_btn, self.state_btn, self.theme_btn, self.settings_btn, self.help_btn, self.github_btn,
                  self.upd_btn):
            h.addWidget(w)
        h.addSpacing(8)
        h.addWidget(self.save_btn)

    def _header_mode(self):
        """Startseite: nur das Nötige, mit Beschriftung. Mit Dokument: alle Werkzeuge als Symbole."""
        start = self.pages.currentWidget() is self.welcome
        for w in (self.steps, self.file_label, self.home_btn, self.open_btn, self.state_btn, self.upd_btn, self.save_btn):
            w.setVisible(not start)
        # die gerade nicht sichtbare Seite soll die Mindestbreite des Fensters nicht bestimmen
        from PySide6.QtWidgets import QSizePolicy
        for page in (self.welcome, self.workspace):
            pol = QSizePolicy.Expanding if page is self.pages.currentWidget() else QSizePolicy.Ignored
            page.setSizePolicy(pol, pol)
        self.github_btn.setVisible(start)
        self.github_btn.setText("GitHub")
        self.theme_btn.setText("Hell" if theme.is_dark() else "Dunkel")
        self.settings_btn.setText("Einstellungen")
        self.help_btn.setText("Hilfe")
        for b in (self.theme_btn, self.settings_btn, self.help_btn, self.github_btn):
            b.setToolButtonStyle(Qt.ToolButtonTextBesideIcon if start else Qt.ToolButtonIconOnly)
            b.setObjectName("HeaderText" if start else "")
            b.setMinimumSize(0 if start else 38, 34)
            b.setMaximumSize(16777215 if start else 38, 34)
            b.style().unpolish(b)
            b.style().polish(b)

    def _keep_on_screen(self):
        """Die Arbeitsansicht braucht mehr Breite als die Startseite: Wächst das Fenster dadurch über den
        Bildschirmrand, wird es zurückgeschoben."""
        if self.isMaximized() or self.isFullScreen() or not self.isVisible():
            return
        # Beim ersten Anzeigen verlangt Qt kurz mehr Breite als nötig: nur so breit bleiben, wie es sein muss
        # erst alle noch ausstehenden Layout-Berechnungen, dann gilt die tatsächliche Mindestbreite
        QApplication.sendPostedEvents(None, QEvent.LayoutRequest.value)
        self.layout().invalidate()
        self.layout().activate()         # übernimmt die tatsächliche Mindestbreite
        need = max(self._width_before, self.minimumSizeHint().width())
        if self._width_before and self.width() > need:
            self.resize(need, self.height())
        self._width_before = 0
        area, frame = self.screen().availableGeometry(), self.frameGeometry()
        x = max(area.left(), min(frame.left(), area.right() + 1 - frame.width()))
        if x != frame.left():
            self.move(x, frame.top())

    def _build_workspace(self):
        # --- Ansicht ---
        self.view = PageView()
        self.view.boxClicked.connect(lambda t: self.set_term(t, not self.checked.get(t, False)))
        self.view.boxContext.connect(self.term_context)
        self.view.boxHovered.connect(self.set_highlight)
        self.view.areaAdded.connect(lambda p, r: self._mutate(lambda: self.areas.append((p, r)), "Bereich hinzugefügt"))
        self.view.areaChanged.connect(self._area_changed)
        self.view.areaRemoved.connect(lambda i: self._mutate(lambda: self.areas.pop(i), "Bereich entfernt"))
        self.view.pageChanged.connect(self._page_changed)
        self.view.zoomChanged.connect(self._zoom_changed)
        self.view.areaModeExited.connect(lambda: self.area_btn.setChecked(False))
        self.view.pageRendered.connect(lambda i, pm: self.thumbs.update_page(i, pm))
        self.textview = QTextBrowser()
        self.view_stack = QStackedWidget()
        self.view_stack.addWidget(self.view)
        self.view_stack.addWidget(self.textview)

        self.undo_btn = tool("Rückgängig", "Rückgängig (Strg+Z)", self.undo, icon="undo")
        self.redo_btn = tool("Wiederholen", "Wiederholen (Strg+Y)", self.redo, icon="redo")
        self.red_btn = tool("Geschwärzt", "So wird das Dokument gespeichert (O wechselt)", checkable=True)
        self.red_btn.setObjectName("SegmentLeft")
        self.red_btn.setChecked(True)
        self.mode_btn = tool("Original", "Original zeigen, Fundstellen nur markieren (O wechselt)",
                             self.toggle_view_mode, checkable=True)
        self.mode_btn.setObjectName("SegmentRight")
        from PySide6.QtWidgets import QButtonGroup
        self._mode_group = QButtonGroup(self)
        self._mode_group.setExclusive(True)
        self._mode_group.addButton(self.red_btn)
        self._mode_group.addButton(self.mode_btn)
        self.prev_btn = tool("Vorherige Stelle", "Vorherige geschwärzte Stelle (Umschalt+F3)",
                             lambda: self.goto_box(-1), icon="prev")
        self.next_btn = tool("Nächste Stelle", "Nächste geschwärzte Stelle (F3)", lambda: self.goto_box(1),
                             icon="next")
        self.nav_label = QLabel()
        self.nav_label.setProperty("muted", True)
        self.area_btn = tool("▭  Bereich schwärzen", "Rechteck mit der Maus ziehen – z. B. Unterschrift, Stempel, "
                             "Foto oder nicht erkannter Text (B, Esc beendet)", self._area_mode, checkable=True)
        self.page_label = QLabel()
        self.page_label.setProperty("muted", True)
        zoom_out = tool("Verkleinern", "Verkleinern (Strg −)", lambda: self.view.zoom(1 / 1.15), icon="minus")
        zoom_in = tool("Vergrößern", "Vergrößern (Strg +)", lambda: self.view.zoom(1.15), icon="plus")
        self.zoom_slider = QSlider(Qt.Horizontal)
        self.zoom_slider.setRange(25, 400)
        self.zoom_slider.setFixedWidth(120)
        self.zoom_slider.valueChanged.connect(
            lambda v: self.view.set_zoom(self.view.zoom_percent_to_factor(v)) if self.zoom_slider.isSliderDown() else None)
        self.zoom_label = QLabel("100 %")
        self.zoom_label.setFixedWidth(48)
        fit = tool("Breite", "An Fensterbreite anpassen (Strg+0)", self.view.fit_width)
        fit_page = tool("Seite", "Ganze Seite anzeigen (Strg+9)", self.view.fit_page)

        self.view_bar = CompactBar()
        self.view_bar.optional = [fit_page, fit, self.page_label, self.zoom_label]
        self.view_bar.setObjectName("ViewBar")
        vb = QHBoxLayout(self.view_bar)
        vb.setContentsMargins(8, 6, 8, 6)
        for w in (self.undo_btn, self.redo_btn):
            vb.addWidget(w)
        vb.addSpacing(10)
        seg = QHBoxLayout()
        seg.setSpacing(0)
        seg.addWidget(self.red_btn)
        seg.addWidget(self.mode_btn)
        vb.addLayout(seg)
        vb.addWidget(self.area_btn)
        vb.addSpacing(10)
        for w in (self.prev_btn, self.nav_label, self.next_btn):
            vb.addWidget(w)
        vb.addStretch()
        vb.addWidget(self.page_label)
        vb.addSpacing(14)
        self.zoom_slider.hide()  # schlanker: Zoom über −/+ , Strg+Mausrad und Breite/Seite
        self.zoom_label.setAlignment(Qt.AlignCenter)
        for w in (zoom_out, self.zoom_label, zoom_in, fit, fit_page):
            vb.addWidget(w)

        self.area_hint = QLabel("  ▭  Bereich schwärzen aktiv: Rechteck mit der Maus aufziehen. "
                                "Esc oder erneuter Klick beendet.")
        self.area_hint.setStyleSheet(f"background:{theme.ACCENT}; color:white; padding:5px;")
        self.area_hint.hide()
        self.banner = ProgressBanner()
        self.banner.cancelRequested.connect(self.cancel_analysis)
        self.success = QFrame()
        self.success.setObjectName("SuccessBar")
        sb = QHBoxLayout(self.success)
        sb.setContentsMargins(12, 6, 8, 6)
        self.success_text = QLabel()
        self.success_text.setTextFormat(Qt.RichText)
        self.success_text.setWordWrap(True)
        self._saved_path = ""
        open_file = tool("Datei öffnen", "Gespeicherte Datei öffnen",
                         lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(self._saved_path)))
        open_dir = tool("Ordner öffnen", "Speicherort im Explorer zeigen", lambda: self._show_in_folder(self._saved_path))
        close_ok = tool("Schließen", "Hinweis schließen", self.success.hide, icon="close")
        sb.addWidget(self.success_text, 1)
        for w in (open_file, open_dir, close_ok):
            sb.addWidget(w)
        self.success.hide()

        center = QWidget()
        cl = QVBoxLayout(center)
        cl.setContentsMargins(0, 0, 0, 0)
        cl.setSpacing(0)
        cl.addWidget(self.view_bar)
        cl.addWidget(self.area_hint)
        cl.addWidget(self.banner)
        cl.addWidget(self.success)
        cl.addWidget(self.view_stack)

        self.thumbs = ThumbList()
        self.thumbs.pageChosen.connect(lambda p: self.view.scroll_to(p))

        # --- Seitenleiste ---
        self.search = QLineEdit()
        self.search.setPlaceholderText("Treffer durchsuchen …  (Strg+F)")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self._search_changed)
        self.search.returnPressed.connect(self._search_jump)
        self.tree = FindingsTree()
        self.tree.termToggled.connect(self.set_term)
        self.tree.groupToggled.connect(self.set_group)
        self.tree.termClicked.connect(self.jump_to)
        self.tree.termHovered.connect(self.set_highlight)
        self.tree.categoryChange.connect(self.change_category)
        self.tree.termRemove.connect(self.remove_term)
        self.tree.termColor.connect(self.pick_term_color)
        self.tree.termColorReset.connect(self.reset_term_color)
        self.tree.groupColor.connect(self.pick_group_color)
        self.tree.contextRequested = self.term_context
        all_btn = tool("Alle", "Alle sichtbaren Treffer schwärzen", lambda: self.check_all(True))
        none_btn = tool("Keine", "Keinen Treffer schwärzen", lambda: self.check_all(False))
        self.add_edit = QLineEdit()
        self.add_edit.setPlaceholderText("Eigenen Begriff hinzufügen … (Enter)")
        self.add_edit.returnPressed.connect(self.add_term)
        add_btn = tool("Begriff hinzufügen", "Begriff hinzufügen", self.add_term, icon="plus")
        self.summary = QLabel()
        self.summary.setWordWrap(True)
        self.summary.setTextFormat(Qt.RichText)
        self.summary.setMinimumHeight(44)
        self.summary.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        self.summary.linkActivated.connect(lambda _: self.reanalyze())
        self.unsure_hint = QLabel()
        self.unsure_hint.setWordWrap(True)
        self.unsure_hint.setTextFormat(Qt.RichText)
        self.unsure_hint.linkActivated.connect(lambda _: self.accept_unsure())
        self.unsure_hint.hide()

        side = QWidget()
        side.setObjectName("SidePanel")
        side.setMinimumWidth(330)
        sl = QVBoxLayout(side)
        sl.setContentsMargins(10, 10, 10, 10)
        sl.setSpacing(8)
        self.tree.setToolTip("Haken an der Kategorie = Filter · Haken am Begriff = schwärzen\n"
                             "Leertaste: an/abwählen · Entf: entfernen · Rechtsklick: Farbe, Kategorie")
        sl.addWidget(self.search)
        sl.addWidget(self.tree, 1)
        r1 = QHBoxLayout()
        r1.addWidget(all_btn)
        r1.addWidget(none_btn)
        r1.addStretch()
        sl.addLayout(r1)
        r2 = QHBoxLayout()
        r2.addWidget(self.add_edit, 1)
        r2.addWidget(add_btn)
        sl.addLayout(r2)
        sl.addWidget(self.unsure_hint)
        sl.addWidget(self.summary)

        self.splitter = QSplitter()
        self.splitter.addWidget(self.thumbs)
        self.splitter.addWidget(center)
        self.splitter.addWidget(side)
        self.splitter.setStretchFactor(1, 1)
        self.splitter.setSizes([128, 860, 360])
        self.splitter.setCollapsible(1, False)
        self.workspace = self.splitter

    def _shortcuts(self):
        def act(seq, slot):
            a = QAction(self)
            a.setShortcut(QKeySequence(seq))
            a.triggered.connect(slot)
            self.addAction(a)
        act("Ctrl+O", self.open_dialog)
        act("Ctrl+S", self.save)
        act("Ctrl+H", self.go_home)
        act("Ctrl+M", lambda: self.doc and self.remember_state())
        act("Ctrl+Shift+S", self.save_state_as)
        act("Ctrl+Z", self.undo)
        act("Ctrl+Y", self.redo)
        act("Ctrl+Shift+Z", self.redo)
        act("Ctrl+F", lambda: (self.search.setFocus(), self.search.selectAll()))
        act("Ctrl+0", self.view.fit_width)
        act("Ctrl++", lambda: self.view.zoom(1.15))
        act("Ctrl+=", lambda: self.view.zoom(1.15))
        act("Ctrl+-", lambda: self.view.zoom(1 / 1.15))
        act("F1", self.show_help)
        act("B", lambda: self._plain_key_ok() and self.doc and self.area_btn.isEnabled() and self.area_btn.toggle())
        act("O", lambda: self._plain_key_ok() and self.doc and self._toggle_mode())
        act("F3", lambda: self.goto_box(1))
        act("Shift+F3", lambda: self.goto_box(-1))
        act("Ctrl+R", lambda: self.path and self.reanalyze())
        act("Ctrl+1", lambda: self.view.set_zoom(self.view.zoom_percent_to_factor(100)))
        act("Ctrl+9", self.view.fit_page)
        act("PgDown", lambda: self.view.scroll_to(min(self.view._page + 1, len(self.view.offsets) - 1)))
        act("PgUp", lambda: self.view.scroll_to(max(self.view._page - 1, 0)))

    # ================================================================ Updates
    def check_updates(self):
        old = getattr(self, "_udlg", None)
        self._udlg = UpdateDialog(self)
        if old is not None and old.busy():      # abgebrochene Suche läuft im Hintergrund noch aus
            self._udlg._old.extend(old._old)
        self._udlg.restartRequested.connect(self._restart_after_update)
        self._udlg.open()

    def threads_running(self) -> bool:
        """Läuft noch ein Hintergrund-Thread, z. B. eine abgebrochene Update-Suche, die auf GitHub wartet?"""
        dlg = getattr(self, "_udlg", None)
        return any(w and w.isRunning() for w in [self.worker, *self._old_workers]) or bool(dlg and dlg.busy())

    def _restart_after_update(self):
        if not self._confirm_discard():         # offene Bearbeitung: Update wirkt dann beim nächsten Start
            return
        self._udlg.accept()
        self._force_close = True
        if updater.is_frozen():
            subprocess.Popen([sys.executable, *sys.argv[1:]])
        QApplication.quit()

    def open_github(self):
        """Projektseite im Browser öffnen (SchwärzWerk selbst überträgt dabei nichts)."""
        QDesktopServices.openUrl(QUrl(updater.PROJECT_PAGE))

    # ================================================================ Einstellungen / Hilfe
    def open_settings(self):
        dlg = SettingsDialog(self, {**self.opts, "cat_colors": self.cat_colors}, detect.nlp_available(),
                             pdf.ocr_available())
        if not dlg.exec():
            return
        old, self.opts = self.opts, dlg.values()
        self.cat_colors = self.opts.pop("cat_colors")
        self._save_cat_colors()
        self.refresh()
        self.settings.setValue("ner", self.opts["ner"])
        self.settings.setValue("ocr", self.opts["ocr"])
        self.settings.setValue("theme", self.opts["theme"])
        self.settings.setValue("remember_recent", self.opts["recent"])
        if not self.opts["recent"]:
            self._forget_recent()
        if old["theme"] != self.opts["theme"]:
            self.apply_theme()
        if self.path and old["ocr"] != self.opts["ocr"]:
            self.reanalyze()
        elif self.doc and old["ner"] != self.opts["ner"]:
            self.redetect()
        if dlg.update_requested:
            self.check_updates()

    def apply_theme(self):
        """Design anwenden und ALLES Farbabhängige neu zeichnen (Symbole, Logo, Schriftzug, Hinweise)."""
        theme.apply(QApplication.instance(), self.opts["theme"])
        self.view.apply_theme()
        self._style_hints()
        for b in self.findChildren(QToolButton):
            name = b.property("sw_icon")
            if name:
                b.setIcon(theme.make_icon(name, 20))
        self.theme_btn.setIcon(theme.make_icon("sun" if theme.is_dark() else "moon", 20))
        self.theme_btn.setProperty("sw_icon", "sun" if theme.is_dark() else "moon")
        self.theme_btn.setToolTip("Zu hellem Design wechseln" if theme.is_dark() else "Zu dunklem Design wechseln")
        self.header_icon.setPixmap(theme.app_icon_pixmap(30))
        self.setWindowIcon(theme.app_icon())
        self.wordmark.update()
        self.welcome.retheme()
        self._header_mode()
        if self.view.page_pixmaps:
            self.thumbs.set_pages(self.view.page_pixmaps)
        self.steps.set_step(self._step)
        self.refresh()

    def _style_hints(self):
        self.area_hint.setStyleSheet(f"background:{theme.ACCENT}; color:white; padding:5px;")
        self.drop_hint.setStyleSheet(f"border:3px dashed {theme.ACCENT}; border-radius:14px; "
                                     f"background:{theme.colors()['bg']}e6; color:{theme.ACCENT};"
                                     "font-size:20pt; font-weight:600;")

    def toggle_theme(self):
        """Schnellschalter Hell/Dunkel in der Kopfleiste (wird gespeichert)."""
        self.opts["theme"] = "light" if theme.is_dark() else "dark"
        self.settings.setValue("theme", self.opts["theme"])
        self.apply_theme()

    def _system_scheme_changed(self, *_):
        if self.opts["theme"] == "system":
            self.apply_theme()

    def show_help(self):
        QMessageBox.about(self, "SchwärzWerk – Hilfe",
                          f"<h3>SchwärzWerk {__version__}</h3>"
                          "<p><b>So geht's:</b> 1. Dokument öffnen · 2. Treffer prüfen – Balken anklicken, "
                          "Kategorien filtern, eigene Begriffe oder Bereiche ergänzen · 3. Geschwärzt speichern.</p>"
                          "<p>Geschwärzt werden immer nur ganze Wörter. Text und Bildinhalt unter den Balken "
                          "werden dauerhaft entfernt.</p>"
                          f"<p><b>Tastenkürzel</b></p>{shortcuts_html()}"
                          "<p style='color:#2f9e44'>🔒 Alles läuft lokal – keine Daten verlassen diesen PC.</p>"
                          f"<p><a href='{updater.PROJECT_PAGE}'>SchwärzWerk auf GitHub</a> (öffnet den Browser)</p>")

    # ================================================================ Zustand / Rückgängig
    @property
    def _step(self) -> int:
        if not self.doc:
            return 0
        return 1 if self.dirty else 2

    def _snapshot(self) -> dict:
        return copy.deepcopy({"findings": self.findings, "checked": self.checked,
                              "groups_on": self.groups_on, "areas": self.areas, "term_colors": self.term_colors,
                              "unsure": self.unsure})

    def _restore(self, s: dict):
        self.findings, self.checked = s["findings"], s["checked"]
        self.groups_on, self.areas = s["groups_on"], s["areas"]
        self.term_colors, self.unsure = s["term_colors"], s["unsure"]
        self._recompute_boxes()
        self.refresh()

    def _mutate(self, fn, label: str = "", recompute: bool = False):
        self.undo_stack.append(self._snapshot())
        del self.undo_stack[:-100]
        self.redo_stack.clear()
        fn()
        self.dirty = True
        self.remembered = False
        if recompute:
            self._recompute_boxes()
        self.refresh()
        if label:
            self.status.showMessage(f"{label} – Rückgängig mit Strg+Z", 4000)

    def undo(self):
        if self.undo_stack:
            self.redo_stack.append(self._snapshot())
            self._restore(self.undo_stack.pop())
            self.dirty = True
            self.remembered = False
            self.status.showMessage("Rückgängig gemacht", 2500)

    def redo(self):
        if self.redo_stack:
            self.undo_stack.append(self._snapshot())
            self._restore(self.redo_stack.pop())
            self.dirty = True
            self.remembered = False
            self.status.showMessage("Wiederholt", 2500)

    def _update_actions(self):
        has = self.doc is not None
        busy = bool(self.worker and self.worker.isRunning()) or bool(self.saver and self.saver.isRunning())
        self.save_btn.setEnabled(has and not busy)
        self.state_btn.setEnabled(has and not busy)
        self.undo_btn.setEnabled(bool(self.undo_stack))
        self.redo_btn.setEnabled(bool(self.redo_stack))
        self.steps.set_step(self._step)

    def go_home(self):
        """Zur Startseite. Bei offenem Dokument wird zuerst gefragt, weil die Bearbeitung dann endet."""
        if not self.path:
            return
        if self.dirty:
            if not self._confirm_discard():
                return
        elif not yes_no(self, "Zur Startseite",
                        f"Die Bearbeitung von „{Path(self.path).name}“ wird beendet.\n\n"
                        "Wirklich zur Startseite zurückkehren?"):
            return
        self._stop_worker()
        self._reset_document()
        self.pages.setCurrentWidget(self.welcome)
        self.status.showMessage("Bereit – alle Daten bleiben auf diesem PC.")

    def _reset_document(self):
        self._resume = None
        self.remembered = False
        self._discard_doc()
        if self.path:
            pdf.forget_password(self.path)
        self.path, self.doc = None, None
        self.findings, self.checked, self.areas, self.boxes_all = {}, {}, [], []
        self.unsure, self._unsure_seen = set(), False
        self.term_colors = {}
        self.groups_on = {g: True for g in detect.GROUPS}
        self.undo_stack.clear()
        self.redo_stack.clear()
        self.dirty = False
        self.search.clear()
        self.area_btn.setChecked(False)
        self.mode_btn.setChecked(False)
        self.tree.clear()
        self.summary.clear()
        self.view.clear_document()
        self.thumbs.clear()
        self.file_label.clear()
        self.home_btn.setEnabled(False)
        self.setWindowTitle("SchwärzWerk")
        self._refresh_recent()
        self._update_actions()

    # ================================================================ Bearbeitungsstand
    def remember_state(self) -> bool:
        """Stand automatisch je Dokument merken (Strg+M)."""
        if not self.doc or not self.path:
            return False
        try:
            session.save_file(session.auto_path(self.path), session.build(self))
        except OSError as e:
            QMessageBox.warning(self, "Stand konnte nicht gemerkt werden", str(e))
            return False
        self.remembered = True
        self._refresh_recent()
        self.status.showMessage(f"Stand gemerkt – beim nächsten Öffnen von „{Path(self.path).name}“ können Sie "
                                "weitermachen.", 8000)
        return True

    def save_state_as(self):
        """Stand als Projektdatei speichern (Strg+Umschalt+S)."""
        if not self.doc or not self.path:
            return
        default = str(Path(self.path).with_suffix(session.PROJECT_EXT))
        dst, _ = QFileDialog.getSaveFileName(self, "Stand speichern unter … (enthält die gefundenen Daten "
                                             "unverschlüsselt)", default, "Bearbeitungsstand (*.swproj)")
        if not dst:
            return
        if not dst.lower().endswith(session.PROJECT_EXT):
            dst += session.PROJECT_EXT
        try:
            session.save_file(dst, session.build(self))
        except OSError as e:
            QMessageBox.warning(self, "Stand konnte nicht gespeichert werden", str(e))
            return
        self.remembered = True
        self.status.showMessage(f"Stand gespeichert: {dst} – Hinweis: enthält die gefundenen Daten unverschlüsselt.",
                                10000)

    def _confirm_discard(self) -> bool:
        if not self.doc or not self.dirty or self.remembered:
            return True
        r = save_discard_cancel(self, "Nicht gespeichert",
                                f"Die Schwärzung von „{Path(self.path).name}“ wurde noch nicht gespeichert.\n\n"
                                "Geschwärzt speichern, oder den Stand merken und später weitermachen?")
        if r == "save":
            return self.save(wait=True)
        if r == "remember":
            return self.remember_state()
        return r == "discard"

    def closeEvent(self, e):
        if not self._force_close and not self._confirm_discard():
            e.ignore()
            return
        if self.saver and self.saver.isRunning():  # Speichern nicht abwürgen (sonst defekte Datei)
            self.status.showMessage("Speichern wird abgeschlossen …")
            QApplication.setOverrideCursor(QCursor(Qt.WaitCursor))
            try:
                while self.saver.isRunning():
                    QApplication.processEvents()
                    self.saver.wait(50)
            finally:
                QApplication.restoreOverrideCursor()
        for w in [self.worker, *self._old_workers]:
            if w and w.isRunning():
                w.stop = True
                w.wait(5000)
        self._discard_doc()
        self.settings.setValue("geometry", self.saveGeometry())
        self.settings.setValue("splitter", self.splitter.saveState())
        super().closeEvent(e)

    def _restore_geometry(self):
        g = self.settings.value("geometry")
        if g is not None:
            self.restoreGeometry(g)
        s = self.settings.value("splitter")
        if s is not None:
            self.splitter.restoreState(s)

    def _recent_times(self) -> dict:
        try:
            return json.loads(self.settings.value("recent_times", "{}", type=str) or "{}")
        except ValueError:
            return {}

    def _refresh_recent(self):
        rec = self.settings.value("recent", [], type=list) if self.opts["recent"] else []
        notes = {}
        for p in rec:
            data = session.load_auto(p)
            if data:
                notes[p] = session.summary(data)
        self.welcome.set_recent(rec, self._recent_times(), notes)

    def _delete_session(self, path: str):
        if yes_no(self, "Gemerkten Stand löschen", f"Den gemerkten Bearbeitungsstand für „{Path(path).name}“ "
                  "löschen?\nDas Dokument selbst bleibt unverändert."):
            session.delete_auto(path)
            self._refresh_recent()

    def _remove_recent(self, path: str):
        rec = [p for p in self.settings.value("recent", [], type=list) if p != path]
        self.settings.setValue("recent", rec)
        self.settings.setValue("recent_times", json.dumps({p: t for p, t in self._recent_times().items() if p in rec}))
        self._refresh_recent()

    def _clear_recent(self):
        if yes_no(self, "Liste leeren", "Die Liste „Zuletzt geöffnet“ wirklich leeren?\n"
                  "Die Dateien selbst bleiben unverändert."):
            self._forget_recent()

    def _forget_recent(self):
        """Liste samt Zeitstempeln löschen – auch dort stehen die Dateipfade."""
        self.settings.setValue("recent", [])
        self.settings.remove("recent_times")
        self._refresh_recent()

    def _remember(self, path: str):
        if not self.opts["recent"]:
            return
        from datetime import datetime
        rec = [p for p in self.settings.value("recent", [], type=list) if p != path]
        rec = [path] + rec[:MAX_RECENT - 1]
        self.settings.setValue("recent", rec)
        times = {p: t for p, t in self._recent_times().items() if p in rec}
        times[path] = datetime.now().isoformat(timespec="minutes")
        self.settings.setValue("recent_times", json.dumps(times))
        self._refresh_recent()

    # ================================================================ Drag & Drop
    # Ereignisse werden an der Anwendung abgefangen, bevor Unterelemente (Ansicht, Textfeld, Liste) sie
    # verschlucken. So funktioniert Ablegen überall im Fenster.
    def _drop_targets_here(self, obj) -> bool:
        return obj is self or (isinstance(obj, QWidget) and self.isAncestorOf(obj))

    def eventFilter(self, obj, ev):
        t = ev.type()
        if t in (QEvent.DragEnter, QEvent.DragMove, QEvent.Drop, QEvent.DragLeave) \
                and self._drop_targets_here(obj):
            if t == QEvent.DragLeave:
                self._set_drop_hint(False)
                return False
            if not ev.mimeData().hasUrls():
                return False
            if t in (QEvent.DragEnter, QEvent.DragMove):
                ev.acceptProposedAction()
                self._set_drop_hint(True)
                return True
            # Drop
            self._set_drop_hint(False)
            ev.acceptProposedAction()
            urls = [u.toLocalFile() for u in ev.mimeData().urls() if u.isLocalFile()]
            if urls:
                self.load(urls[0])
                if len(urls) > 1:
                    QMessageBox.information(self, "Mehrere Dateien",
                                            f"Es wird nur die erste Datei geöffnet:\n{Path(urls[0]).name}\n\n"
                                            f"Die übrigen {len(urls) - 1} Datei(en) bitte einzeln öffnen.")
            return True
        return super().eventFilter(obj, ev)

    def _set_drop_hint(self, on: bool):
        if on and self.pages.currentWidget() is not None:
            from PySide6.QtCore import QPoint, QRect
            origin = self.pages.mapTo(self, QPoint(0, 0))
            self.drop_hint.setGeometry(QRect(origin, self.pages.size()).adjusted(6, 6, -6, -6))
            self.drop_hint.raise_()
            self.drop_hint.show()
        else:
            self.drop_hint.hide()

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dropEvent(self, e):
        urls = e.mimeData().urls()
        if urls:
            self.load(urls[0].toLocalFile())

    # ================================================================ Laden & Analyse
    def _ask_password(self, path: str) -> bool:
        """Passwortgeschützte PDFs: Passwort abfragen (nur im Arbeitsspeicher). False = abgebrochen."""
        from PySide6.QtWidgets import QInputDialog
        if not pdf.needs_password(path):
            return True
        prompt = f"„{Path(path).name}“ ist passwortgeschützt.\nBitte das Passwort eingeben:"
        while True:
            pw, ok = QInputDialog.getText(self, "Passwort erforderlich", prompt, QLineEdit.Password)
            if not ok:
                return False
            pdf.set_password(path, pw)
            if not pdf.needs_password(path):
                return True
            pdf.forget_password(path)
            prompt = "Das Passwort ist falsch. Bitte erneut versuchen:"

    def _discard_doc(self):
        """Aktuelles Dokument freigeben: Ansicht schließen, ungeschwärzte Word-Vorschau löschen."""
        self.view.clear_document()
        if self.doc is not None and not self.doc.is_pdf_like:
            engine.discard_view_pdf(self.doc.view_pdf)

    def _on_analysis_done(self, w, doc, findings):
        if w is not self.worker:  # veraltete Analyse: Ergebnis verwerfen, Word-Vorschau löschen
            if doc is not None and hasattr(doc, "view_pdf") and not doc.is_pdf_like:
                engine.discard_view_pdf(doc.view_pdf)
            return
        self.show_results(doc, findings)

    def open_dialog(self):
        start = str(Path(self.path).parent) if self.path else ""
        path, _ = QFileDialog.getOpenFileName(self, "Dokument öffnen", start, FILTER)
        if path:
            self.load(path)

    def open_project_dialog(self):
        path, _ = QFileDialog.getOpenFileName(self, "Gespeicherten Arbeitsstand öffnen", "",
                                              f"Arbeitsstand (*{session.PROJECT_EXT})")
        if path:
            self.load(path)

    def resume_recent(self, path: str):
        """„Fortsetzen“ auf der Startseite: gemerkten Stand ohne weitere Rückfrage laden."""
        self.load(path, resume=session.load_auto(path))

    def _open_project(self, proj: str):
        """Projektdatei (*.swproj): zugehöriges Dokument laden und den Stand anwenden."""
        try:
            data = session.load_file(proj)
        except (OSError, ValueError) as e:
            QMessageBox.warning(self, "Projekt kann nicht geöffnet werden", str(e))
            return
        doc_path = data["doc"].get("path", "")
        if not Path(doc_path).exists():
            QMessageBox.information(self, "Dokument nicht gefunden",
                                    f"Das Dokument „{data['doc'].get('name', '')}“ liegt nicht mehr unter\n"
                                    f"{doc_path}\n\nBitte das Dokument auswählen.")
            doc_path, _ = QFileDialog.getOpenFileName(self, "Dokument zum Projekt suchen", str(Path(proj).parent),
                                                      FILTER.split(";;")[0])
            if not doc_path:
                return
        self.load(doc_path, resume=data)

    def load(self, path: str, resume: dict | None = None, fresh: bool = False):
        """resume: diesen Stand anwenden. fresh: einen gemerkten Stand ohne Rückfrage übergehen (er bleibt gemerkt)."""
        if path.lower().endswith(session.PROJECT_EXT):
            self._open_project(path)
            return
        if not Path(path).exists():
            QMessageBox.warning(self, "Datei nicht gefunden", f"Die Datei existiert nicht mehr:\n{path}")
            return
        try:
            h = engine.handler(path)
        except ValueError as e:
            QMessageBox.warning(self, "Dateityp nicht unterstützt", str(e))
            return
        if not self._confirm_discard():
            return
        if h is pdf and not self._ask_password(path):
            return
        if resume is None and not fresh:  # automatisch gemerkter Stand für dieses Dokument?
            auto = session.load_auto(path)
            if auto and yes_no(self, "Weitermachen?",
                               f"Für „{Path(path).name}“ gibt es einen gemerkten Bearbeitungsstand\n"
                               f"({session.summary(auto)}).\n\nWeitermachen, wo Sie aufgehört haben?",
                               yes="Weitermachen", no="Neu beginnen"):
                resume = auto
        exact = True
        if resume is not None and not session.matches(resume, path):
            exact = False
            if not yes_no(self, "Dokument verändert",
                          f"„{Path(path).name}“ wurde seit dem gespeicherten Stand verändert.\n\n"
                          "Treffer, Haken und Farben trotzdem übernehmen? Das Dokument wird neu gelesen; "
                          "selbst gezogene Bereiche werden nicht übernommen, weil ihre Lage nicht mehr passen muss.",
                          yes="Übernehmen", no="Neu beginnen"):
                resume = None
        self._stop_worker()
        self._discard_doc()
        if self.path and self.path != path:
            pdf.forget_password(self.path)
        self.path, self.doc = path, None
        self._ctx_cache = (None, {})
        self.findings, self.checked, self.areas, self.boxes_all = {}, {}, [], []
        self.unsure, self._unsure_seen = set(), False
        self.term_colors = {}
        self.groups_on = {g: True for g in detect.GROUPS}
        self.undo_stack.clear()
        self.redo_stack.clear()
        self.dirty = False
        self.search.clear()
        self.area_btn.setChecked(False)
        self.mode_btn.setChecked(False)
        self.tree.clear()
        self.summary.clear()
        self._width_before = self.width()
        self.pages.setCurrentWidget(self.workspace)
        self.file_label.setText(Path(path).name)
        self.setWindowTitle(f"{Path(path).name} – SchwärzWerk")
        self.home_btn.setEnabled(True)
        self._remember(path)
        if h is pdf:  # sofort originalgetreu anzeigen – Analyse/OCR läuft im Hintergrund
            try:
                self.view.load(path)
            except Exception as e:  # noqa: BLE001
                QMessageBox.critical(self, "Datei kann nicht geöffnet werden",
                                     f"{Path(path).name} lässt sich nicht öffnen (beschädigt?).\n\n{e}")
                self.pages.setCurrentWidget(self.welcome)
                return
            self.view_stack.setCurrentWidget(self.view)
            self.thumbs.set_pages(self.view.page_pixmaps)
            self.thumbs.setVisible(len(self.view.page_pixmaps) > 1)
        else:
            self.view.clear_document()
            self.thumbs.clear()
            self.thumbs.hide()
            self.textview.setHtml("<p style='color:gray'>Word-Dokument wird vorbereitet …</p>")
            self.view_stack.setCurrentWidget(self.textview)
        self._resume, self._resume_exact, self._resume_areas = resume, exact, exact
        self.reanalyze()

    def _stop_worker(self):
        """Laufende Analyse abbrechen, ohne die Oberfläche zu blockieren. Ihr Ergebnis wird ignoriert."""
        if self.worker and self.worker.isRunning():
            self.worker.stop = True
            self._old_workers.append(self.worker)
            self.worker.finished.connect(lambda w=self.worker: w in self._old_workers and self._old_workers.remove(w))
        self.worker = None
        self.banner.hide()

    def reanalyze(self):
        if not self.path:
            return
        if self.worker and self.worker.isRunning():
            self._stop_worker()
        self.banner.start(f"Analysiere {Path(self.path).name} …")
        cached = session.usable_analysis(self._resume) if self._resume_exact else None
        self.worker = Analyzer(self.path, self.opts["ner"] and detect.nlp_available(), self.opts["ocr"], cached)
        w = self.worker  # Signale veralteter Analysen (anderes Dokument) ignorieren
        w.progress.connect(lambda i, n, w=w: w is self.worker and self.banner.update_progress(
            i, n, f"Seite {i} von {n} gelesen …" if i else "Analyse wird vorbereitet …"))
        w.done.connect(lambda d, f, w=w: self._on_analysis_done(w, d, f))
        w.failed.connect(lambda m, w=w: w is self.worker and self._analysis_failed(m))
        w.cancelled.connect(lambda w=w: w is self.worker and self._analysis_cancelled())
        self.worker.finished.connect(self._update_actions)
        self.worker.start()
        self._update_actions()

    def cancel_analysis(self):
        if self.worker and self.worker.isRunning():
            self.worker.stop = True
            self.banner.cancel.setEnabled(False)
            self.banner.label.setText("Wird abgebrochen …")

    def _analysis_cancelled(self):
        self.banner.hide()
        self.status.showMessage("Analyse abgebrochen.", 5000)
        if not self.doc:
            self.summary.setText("Analyse abgebrochen. <a href='#'>Erneut starten</a>")

    def _analysis_failed(self, msg: str):
        self.banner.hide()
        self.status.showMessage("Fehler bei der Analyse.")
        QMessageBox.critical(self, "Analyse fehlgeschlagen", msg)

    def redetect(self):
        if not self.doc:
            return
        QApplication.setOverrideCursor(QCursor(Qt.WaitCursor))
        try:
            found = detect.detect(self.doc.text, self.opts["ner"] and detect.nlp_available(),
                                  scans=self.doc.scan_spans())
            self._mutate(lambda: self._set_findings(found), recompute=True)
        finally:
            QApplication.restoreOverrideCursor()

    def show_results(self, doc: engine.Document, findings: list):
        self.banner.hide()
        self.doc = doc
        if not doc.is_pdf_like:
            if doc.view_pdf:
                self.view.load(doc.view_pdf)
                self.view_stack.setCurrentWidget(self.view)
                self.thumbs.set_pages(self.view.page_pixmaps)
                self.thumbs.setVisible(len(self.view.page_pixmaps) > 1)
            else:
                self.view_stack.setCurrentWidget(self.textview)
        self.area_btn.setEnabled(doc.is_pdf_like)
        self.area_btn.setToolTip(self.area_btn.toolTip() if doc.is_pdf_like
                                 else "Bereichs-Schwärzung ist nur bei PDFs und Scans möglich")
        resumed, added = self._resume, 0
        if resumed:
            session.apply(self, resumed, include_areas=self._resume_areas)
            added = session.merge_new(self, findings)  # leer, wenn nichts neu gelesen wurde
            self._resume = None
        else:
            self._set_findings(findings)
        self._recompute_boxes()
        self.dirty = True
        self.remembered = bool(resumed) and not added
        self.refresh()
        self._warn_unread(doc)
        if resumed:
            page = int(resumed.get("view", {}).get("page", 0))
            QTimer.singleShot(150, lambda: self.view.scroll_to(page))
            new = (f" Neu gefunden: {added} {plural(added, 'Treffer', 'Treffer')} – bitte prüfen." if added else "")
            self.status.showMessage(f"Bearbeitungsstand wiederhergestellt ({session.summary(resumed)}).{new}", 10000)
            return
        ocr = " · per Texterkennung gelesen" if doc.analysis and doc.analysis.ocr_used and doc.is_pdf_like else ""
        under = self._text_under_signatures(doc)
        under_txt = (f" Text unter einer Unterschrift (Seite {', '.join(map(str, under))}) – bitte prüfen."
                     if under else "")
        blank = [i + 1 for i, p in enumerate(doc.analysis.pages if doc.analysis else []) if p.blank]
        blank_txt = f" Leere Seite(n): {', '.join(map(str, blank))} – dort wird nichts geschwärzt." if blank else ""
        self.status.showMessage(f"{len(self.findings)} Treffer gefunden{ocr}.{under_txt}{blank_txt} "
                                "Bitte prüfen und dann speichern.")
        if not doc.text.strip():
            QMessageBox.warning(self, "Kein Text gefunden",
                                "Im Dokument wurde kein Text erkannt.\n\nTipp: In den Einstellungen "
                                "„Texterkennung erzwingen“ aktivieren, eigene Begriffe hinzufügen oder "
                                "Bereiche mit der Maus schwärzen.")

    def _warn_unread(self, doc):
        pages = [p + 1 for p in (doc.analysis.unread if doc.analysis else [])]
        if pages:
            QMessageBox.warning(self, "Scan nicht gelesen",
                                f"Seite(n) {', '.join(map(str, pages))} sind eingescannt, aber die Sprachdaten der "
                                "Texterkennung fehlen (Ordner „tessdata“).\n\nDort wird NICHTS automatisch gefunden. "
                                "Bitte das Programm neu entpacken oder die Stellen von Hand schwärzen.")

    def _text_under_signatures(self, doc) -> list[int]:
        """Seiten, auf denen Text im Bereich einer Unterschrift erkannt wurde (zum Nachprüfen)."""
        an = doc.analysis if doc else None
        if not an:
            return []
        pages = []
        for pno, rect in an.signatures:
            words = an.pages[pno].words
            if any((w.rect & rect).get_area() > 0.3 * w.rect.get_area() for w in words) and pno + 1 not in pages:
                pages.append(pno + 1)
        return pages

    def _set_findings(self, findings: list):
        manual = {t: c for t, c in self.findings.items() if c == "MANUELL"}
        old = dict(self.checked)
        terms = detect.unique_terms(findings)
        self.findings = {f.text: f.category for f in terms}
        self.unsure = {f.text for f in terms if not f.sure and f.text not in manual}
        self.findings.update(manual)
        # Unterschriften: Vorschläge aus der Dokumentanalyse, standardmäßig aktiv
        if self.doc:
            for t in self.doc.signature_terms():
                self.findings[t] = "UNTERSCHRIFT"
        self.checked = {t: old.get(t, t not in self.unsure) for t in self.findings}

    def _recompute_boxes(self):
        self.boxes_all = (self.doc.boxes(list(self.findings), detect.cased_terms(self.findings))
                          if self.doc else [])

    # ================================================================ Treffer bearbeiten
    def group_on(self, cat: str) -> bool:
        g = detect.group_of(cat)
        return g is None or self.groups_on.get(g, True)

    def active_terms(self) -> list[str]:
        return [t for t, c in self.findings.items() if self.checked.get(t) and self.group_on(c)]

    def set_term(self, term: str, on: bool):
        if term in self.checked and self.checked[term] != on:
            self._mutate(lambda: self.checked.__setitem__(term, on),
                         f"„{term}“ wird {'geschwärzt' if on else 'nicht geschwärzt'}")

    def set_group(self, group: str, on: bool):
        if self.groups_on.get(group) != on:
            self._mutate(lambda: self.groups_on.__setitem__(group, on),
                         f"Kategorie „{group}“ {'an' if on else 'aus'}")

    def open_unsure(self) -> list[str]:
        """Unsichere Treffer, die derzeit nicht geschwärzt werden."""
        return [t for t in self.findings if t in self.unsure and not self.checked.get(t)
                and self.group_on(self.findings[t])]

    def accept_unsure(self):
        terms = self.open_unsure()
        if terms:
            self._mutate(lambda: self.checked.update(dict.fromkeys(terms, True)),
                         f"{len(terms)} {plural(len(terms), 'Treffer wird', 'Treffer werden')} geschwärzt")

    def _update_unsure_hint(self):
        n = len(self.open_unsure())
        self.unsure_hint.setVisible(bool(n))
        self.unsure_hint.setText(
            f"<span style='color:{theme.WARN}'><b>{n}</b> {plural(n, 'unsicherer', 'unsichere')} Treffer (mit „?“) – "
            f"nicht geschwärzt.</span> <a style='color:{theme.ACCENT}' href='#'>Alle schwärzen</a>" if n else "")

    def check_all(self, on: bool):
        def fn():
            for t, c in self.findings.items():
                if self.group_on(c):
                    self.checked[t] = on
        self._mutate(fn, "Alle ausgewählt" if on else "Auswahl aufgehoben")

    def change_category(self, term: str, cat: str):
        self._mutate(lambda: self.findings.__setitem__(term, cat), f"Kategorie von „{term}“ geändert", recompute=True)

    def remove_term(self, term: str):
        def fn():
            self.findings.pop(term, None)
            self.checked.pop(term, None)
        self._mutate(fn, f"„{term}“ entfernt", recompute=True)

    def add_term(self):
        term = " ".join(self.add_edit.text().split())
        if not term or not self.doc:
            return
        self.add_edit.clear()
        if term in self.findings:
            self.set_term(term, True)
            self.jump_to(term)
            return

        def fn():
            self.findings[term] = "MANUELL"
            self.checked[term] = True
        self._mutate(fn, f"„{term}“ hinzugefügt", recompute=True)
        if self.doc.analysis and not any(b.term == term for b in self.boxes_all):
            self.status.showMessage(f"„{term}“ wurde nicht als ganzes Wort gefunden – Tipp: Bereich mit "
                                    "der Maus schwärzen (B).", 8000)
        else:
            self.jump_to(term)

    def _area_changed(self, idx: int, page: int, rect):
        if 0 <= idx < len(self.areas):
            self._mutate(lambda: self.areas.__setitem__(idx, (page, rect)), "Bereich geändert")

    def term_context(self, term: str, gpos):
        if term not in self.findings:
            return
        self.tree.term_menu(term, self.findings[term], self.checked.get(term, False),
                            term in self.term_colors).exec(gpos)

    # --- Schwärzungsfarben ---
    def color_of(self, term: str) -> str:
        group = detect.group_name(self.findings.get(term, ""))
        return theme.redact_color(term, group, self.term_colors, self.cat_colors)

    def area_color(self) -> str:
        return theme.redact_color("", "Bereich", {}, self.cat_colors)

    def pick_term_color(self, term: str):
        if term not in self.findings:
            return
        c = QColorDialog.getColor(QColor(self.color_of(term)), self, f"Schwärzungsfarbe: {term}")
        if c.isValid():
            self._mutate(lambda: self.term_colors.__setitem__(term, c.name()), f"Farbe für „{term}“ geändert")

    def reset_term_color(self, term: str):
        if term in self.term_colors:
            self._mutate(lambda: self.term_colors.pop(term), f"„{term}“ hat wieder die Kategorie-Farbe")

    def pick_group_color(self, group: str):
        cur = self.cat_colors.get(group, theme.REDACT_DEFAULT.get(group, "#000000"))
        c = QColorDialog.getColor(QColor(cur), self, f"Schwärzungsfarbe: {group}")
        if c.isValid():
            self.cat_colors[group] = c.name()
            self._save_cat_colors()
            self.refresh()

    def _save_cat_colors(self):
        self.settings.setValue("cat_colors", json.dumps(self.cat_colors))

    def _legend_for(self, terms: list[str], with_areas: bool) -> list[tuple[str, str]]:
        """Kategorie -> Farbe für die Legende nach dem Speichern (nur verwendete Gruppen)."""
        groups = {detect.group_name(self.findings.get(t, "")) for t in terms}
        if with_areas:
            groups.add("Bereich")
        out = []
        for g in theme.REDACT_ORDER:
            if g in groups:
                col = theme.redact_color("", g, {}, self.cat_colors)
                out.append((g, col))
        return out

    def jump_to(self, term: str):
        for b in self.boxes_all:
            if b.term == term:
                self.view.scroll_to(b.page, b.rect)
                self.set_highlight(term)
                QTimer.singleShot(1500, lambda: self.set_highlight(""))
                return

    def _active_boxes(self) -> list:
        active = set(self.active_terms())
        return sorted((b for b in self.boxes_all if b.term in active), key=lambda b: (b.page, b.rect.y0, b.rect.x0))

    def goto_box(self, step: int):
        """F3 / Umschalt+F3: zur nächsten/vorherigen geschwärzten Stelle (seitenübergreifend)."""
        boxes = self._active_boxes()
        if not boxes:
            self.status.showMessage("Keine geschwärzten Stellen.", 3000)
            return
        self._nav = (getattr(self, "_nav", -1) + step) % len(boxes)
        b = boxes[self._nav]
        self.view.scroll_to(b.page, b.rect)
        self.set_highlight(b.term)
        QTimer.singleShot(1200, lambda: self.set_highlight(""))
        self.nav_label.setText(f"{self._nav + 1} / {len(boxes)}")

    def _search_jump(self):
        """Enter im Suchfeld: zum ersten passenden Begriff springen."""
        q = self.search.text().strip().casefold()
        for t in sorted(self.findings, key=str.casefold):
            if q and q in t.casefold():
                self.jump_to(t)
                return

    def set_highlight(self, term: str):
        if self.view.highlight != term:
            self.view.highlight = term
            self.update_preview()

    def _search_changed(self, text: str):
        self.tree.set_filter_text(text)
        self.refresh()

    # ================================================================ Darstellung
    def toggle_view_mode(self, original: bool):
        self.view.redacted_view = not original
        self.update_preview()

    def _toggle_mode(self):
        (self.red_btn if self.mode_btn.isChecked() else self.mode_btn).setChecked(True)

    def _plain_key_ok(self) -> bool:
        """Ein-Tasten-Kürzel (B, O) nicht auslösen, während in ein Feld oder eine Liste getippt wird."""
        from PySide6.QtWidgets import QAbstractItemView, QLineEdit
        w = QApplication.focusWidget()
        return not isinstance(w, (QLineEdit, QAbstractItemView))

    def _area_mode(self, on: bool):
        self.view.set_area_mode(on)
        self.area_hint.setVisible(on)
        if on:
            self.view.setFocus()

    def _page_changed(self, p: int, n: int):
        self.page_label.setText(f"Seite {p + 1} / {n}")
        self.thumbs.set_current(p)

    def _zoom_changed(self, pct: int):
        self.zoom_label.setText(f"{pct} %")
        if not self.zoom_slider.isSliderDown():
            self.zoom_slider.blockSignals(True)
            self.zoom_slider.setValue(pct)
            self.zoom_slider.blockSignals(False)

    def _stats(self):
        if self._stats_cache[0] is self.boxes_all:
            return self._stats_cache[1]
        stats: dict[str, tuple[int, list[int]]] = {}
        for b in self.boxes_all:
            n, pages = stats.get(b.term, (0, []))
            if b.page not in pages:
                pages = pages + [b.page]
            stats[b.term] = (n + 1, pages)
        self._stats_cache = (self.boxes_all, stats)
        return stats

    def _contexts(self) -> dict[str, str]:
        """Textausschnitte für Tooltips – nur neu berechnen, wenn sich die Begriffe ändern."""
        key = (id(self.doc), frozenset(self.findings))
        if self._ctx_cache[0] == key:
            return self._ctx_cache[1]
        out = {}
        if not self.doc:
            return out
        if self._flat_text[0] is not self.doc:
            self._flat_text = (self.doc, " ".join(self.doc.text.split()))
        text = self._flat_text[1]
        for t in self.findings:
            if t in self._ctx_cache[1]:
                out[t] = self._ctx_cache[1][t]
                continue
            m = re.search(r"(?<!\w)" + r"\s+".join(re.escape(w) for w in t.split()) + r"(?!\w)", text, re.I)
            if m:
                out[t] = text[max(0, m.start() - 40):m.end() + 40]
        self._ctx_cache = (key, out)
        return out

    def refresh(self, *_):
        if self.doc:
            self.tree.populate(self.findings, self.checked,
                               {**self.groups_on, MANUAL_GROUP: True}, self._stats(), self._contexts(), self.unsure)
        self._update_unsure_hint()
        self.update_preview()
        self._update_actions()

    def update_preview(self):
        if not self.doc:
            return
        active = set(self.active_terms())
        if self.doc.analysis:
            boxes = [(b, b.term in active, self.color_of(b.term)) for b in self.boxes_all]
            self.view.set_overlays(boxes, self.areas, self.area_color())
        else:
            self._text_preview(active)
        found = {b.term for b in self.boxes_all}
        n_boxes = sum(1 for b in self.boxes_all if b.term in active)
        groups = {detect.group_of(self.findings[t]) or MANUAL_GROUP for t in active}
        missing = [t for t in active if self.doc.analysis and t not in found]
        n = n_boxes if self.doc.analysis else len(active)
        txt = (f"<b>{n}</b> {plural(n, 'Stelle', 'Stellen')} in <b>{len(groups)}</b> "
               f"{plural(len(groups), 'Kategorie', 'Kategorien')} {plural(n, 'wird', 'werden')} geschwärzt"
               + (f", dazu <b>{len(self.areas)}</b> {plural(len(self.areas), 'Bereich', 'Bereiche')}"
                  if self.areas else "") + ".")
        if missing:
            txt += (f"<br><span style='color:{theme.WARN}'>Nicht gefunden: "
                    f"{html.escape(', '.join(missing[:4]))}{' …' if len(missing) > 4 else ''}</span>")
        self.summary.setText(txt)
        total = sum(1 for b in self.boxes_all if b.term in active)
        self.nav_label.setText(f"{total} {plural(total, 'Stelle', 'Stellen')}" if total else "")
        self.prev_btn.setEnabled(bool(total))
        self.next_btn.setEnabled(bool(total))

    def _text_preview(self, active: set[str]):
        text = self.doc.text
        out, pos = [], 0
        if active:
            alts = "|".join(r"\s+".join(re.escape(w) for w in t.split()) for t in sorted(active, key=len, reverse=True))
            cased = {t.casefold() for t in detect.cased_terms(self.findings)}
            for m in re.finditer(r"(?<!\w)(?:" + alts + r")(?!\w)", text, re.IGNORECASE):
                if m.group().casefold() in cased and not m.group()[0].isupper():
                    continue
                out.append(html.escape(text[pos:m.start()]))
                out.append(f'<span style="background:#000;color:#ff0">{html.escape(m.group())}</span>')
                pos = m.end()
        out.append(html.escape(text[pos:]))
        self.textview.setHtml("<p style='color:gray'>Für die originalgetreue Ansicht von Word-Dateien wird ein "
                              "installiertes Microsoft Word benötigt. Textansicht:</p><pre style='white-space:"
                              f"pre-wrap;font-family:Segoe UI,sans-serif'>{''.join(out)}</pre>")

    # ================================================================ Speichern
    def save(self, wait: bool = False) -> bool:
        if not self.path or not self.doc or (self.saver and self.saver.isRunning()):
            return False
        active = self.active_terms()
        if not active and not self.areas:
            if not yes_no(self, "Nichts ausgewählt", "Es ist nichts zum Schwärzen ausgewählt. "
                          "Trotzdem speichern?"):
                return False
        unsure = self.open_unsure()
        if unsure and not self._unsure_seen:
            self._unsure_seen = True  # einmal je Dokument
            if not yes_no(self, "Unsichere Treffer",
                          f"{len(unsure)} unsichere Treffer werden NICHT geschwärzt, weil es wahrscheinlich keine Namen "
                          "sind:\n\n" + "\n".join(f"• {t}" for t in unsure[:12]) + ("\n…" if len(unsure) > 12 else "")
                          + "\n\nSo speichern?", yes="So speichern", no="Zurück zur Liste"):
                return False
        if self.doc.is_pdf_like and self.doc.analysis:
            found = {b.term for b in self.boxes_all}
            missing = [t for t in active if t not in found]
            if missing and not yes_no(
                    self, "Nicht alles gefunden",
                    "Diese ausgewählten Begriffe wurden auf keiner Seite gefunden und werden nicht geschwärzt:\n\n"
                    + "\n".join(f"• {t}" for t in missing[:10]) + ("\n…" if len(missing) > 10 else "")
                    + "\n\nTrotzdem speichern?", yes="Trotzdem speichern", no="Zurück"):
                return False
        src = Path(self.path)
        suffix = engine.output_suffix(self.path)
        last_dir = self.settings.value("last_save_dir", "", type=str)
        folder = Path(last_dir) if last_dir and Path(last_dir).is_dir() else src.parent
        default = str(folder / f"{src.stem}_geschwaerzt{suffix}")
        dst, _ = QFileDialog.getSaveFileName(self, "Geschwärzte Kopie speichern", default, f"*{suffix}")
        if not dst:
            return False
        if Path(dst).resolve() == src.resolve():
            QMessageBox.warning(self, "Original schützen", "Bitte einen anderen Dateinamen wählen – "
                                "das Original wird nie überschrieben.")
            return False
        self.banner.start("Schwärze und speichere …", cancellable=False)
        colors = {t: self.color_of(t) for t in active}
        self._legend = self._legend_for(active, bool(self.areas))
        self.saver = Saver(self.doc, dst, active, list(self.areas), colors, self.area_color(),
                           detect.cased_terms(self.findings))
        self.saver.done.connect(lambda n, left: self._saved(dst, n, left))
        self.saver.failed.connect(self._save_failed)
        self.saver.changed.connect(self._original_changed)
        self.saver.finished.connect(self._update_actions)
        self.saver.start()
        self._update_actions()
        if wait:
            while self.saver.isRunning():
                QApplication.processEvents()
                self.saver.wait(50)
            QApplication.processEvents()
            return not self.dirty
        return True

    def _save_failed(self, msg: str):
        self.banner.hide()
        QMessageBox.critical(self, "Speichern fehlgeschlagen",
                             f"{msg}\n\nIst die Datei vielleicht in einem anderen Programm geöffnet?")

    def _original_changed(self):
        """Nichts gespeichert: Die Balken gehören zu einem älteren Inhalt der Datei."""
        self.banner.hide()
        if yes_no(self, "Dokument verändert",
                  f"„{Path(self.path).name}“ wurde seit dem Öffnen verändert. Die Balken könnten an der falschen Stelle "
                  "sitzen, deshalb wurde nichts gespeichert.\n\nDokument jetzt neu lesen?", yes="Neu lesen",
                  no="Abbrechen"):
            state = session.build(self)
            self.dirty = False  # der Stand wird gleich wieder angeboten
            self.load(self.path, resume=state)

    def _saved(self, dst: str, n: int, left: list | None = None):
        """Erfolg ohne blockierenden Dialog: Hinweisleiste mit „Datei öffnen“ / „Ordner öffnen“."""
        self.banner.hide()
        if left:  # Kontrolle hat noch lesbare Begriffe gefunden
            self.success.hide()
            self.status.showMessage(f"Achtung: In {Path(dst).name} sind noch Begriffe lesbar – nicht weitergeben.")
            QMessageBox.warning(self, "Schwärzung unvollständig",
                                f"Die Datei „{Path(dst).name}“ wurde gespeichert, enthält aber noch lesbare Begriffe:"
                                "\n\n" + "\n".join(f"• {t} ({where})" for t, where in left[:12])
                                + ("\n…" if len(left) > 12 else "")
                                + "\n\nBitte NICHT weitergeben. Schwärzen Sie die Stellen von Hand (Bereich, Taste B) "
                                "und speichern Sie erneut.")
            return
        self.dirty = False
        self._update_actions()
        self.settings.setValue("last_save_dir", str(Path(dst).parent))
        self._saved_path = dst
        if self.path and session.auto_path(self.path).is_file():
            try:
                session.save_file(session.auto_path(self.path), session.build(self))
            except OSError:
                pass
        extra = self.doc.analysis.cleanup if self.doc and self.doc.analysis and self.doc.is_pdf_like else []
        legend = " ".join(f"<span style='background:{c};'>&nbsp;&nbsp;&nbsp;</span>&nbsp;{html.escape(g)}"
                          for g, c in self._legend)
        self.success_text.setText(
            f"<b>✓ {n} {plural(n, 'Stelle', 'Stellen')} geschwärzt</b> – gespeichert als "
            f"<b>{html.escape(Path(dst).name)}</b>"
            + (f"<br>{legend}" if legend else "")
            + (f"<br><span style='color:{theme.colors()['muted']}'>Zusätzlich bereinigt: "
               f"{html.escape('; '.join(extra))}</span>" if extra else "")
            + (f"<br><span style='color:{theme.colors()['muted']}'>Hinweis: Die geschwärzte Kopie ist nicht "
               "mehr passwortgeschützt.</span>" if self.path and pdf._key(self.path) in pdf.PASSWORDS else ""))
        self.success.show()
        self.status.showMessage(f"Gespeichert: {dst} – bitte vor der Weitergabe kurz prüfen.")

    def _show_in_folder(self, path: str):
        if not path:
            return
        if os.name == "nt":
            subprocess.Popen(["explorer", "/select,", os.path.normpath(path)])
        else:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(Path(path).parent)))

def main():
    block_network()
    sys.argv = [a for a in sys.argv if a != "--ohne-hotfix"]
    QApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    app = QApplication(sys.argv)
    app.setApplicationName("SchwarzWerk")   # technischer Name (Ordner, Einstellungen, Updates) bleibt unverändert
    app.setApplicationDisplayName("SchwärzWerk")
    app.setWindowIcon(theme.app_icon())
    theme.apply(app, QSettings("SchwarzWerk", "SchwarzWerk").value("theme", "system", type=str))
    detect.preload()
    engine.cleanup_stale_temp()
    win = MainWindow()
    win.show()
    if len(sys.argv) > 1:
        QTimer.singleShot(0, lambda: win.load(sys.argv[1]))
    code = app.exec()
    win.settings.sync()
    if win.threads_running():
        # closeEvent hat alles gespeichert und aufgeräumt. Qt bräche beim Abbau laufender Threads mit einem Absturz ab.
        os._exit(code)
    sys.exit(code)


if __name__ == "__main__":
    main()
