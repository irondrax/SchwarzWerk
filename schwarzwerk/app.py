"""Grafische Oberfläche (PySide6)."""
from __future__ import annotations

import html
import re
import sys
from pathlib import Path

from PySide6.QtCore import Qt, QThread, QTimer, Signal
from PySide6.QtGui import QAction, QColor, QCursor
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QFileDialog, QHBoxLayout, QInputDialog, QLabel, QListWidget,
    QListWidgetItem, QMainWindow, QMessageBox, QPushButton, QSplitter, QStackedWidget, QTextBrowser,
    QVBoxLayout, QWidget,
)

from . import __version__, detect, engine, pdf, updater
from .offline import block_network
from .preview import PageView

FILTER = ("Dokumente (*.pdf *.docx *.png *.jpg *.jpeg *.tif *.tiff *.bmp);;PDF (*.pdf);;Word (*.docx);;"
          "Scans/Bilder (*.png *.jpg *.jpeg *.tif *.tiff *.bmp)")
GROUP_COLORS = {"Name": "#d9480f", "Adresse": "#1971c2", "Organisation": "#7048e8",
                "Sonstiges": "#2b8a3e", None: "#495057"}
STYLE = """
QPushButton[filter="true"] { border: 1px solid #adb5bd; border-radius: 12px; padding: 4px 12px;
                             background: #f1f3f5; color: #495057; }
QPushButton[filter="true"]:checked { background: #212529; color: white; border-color: #212529; }
"""


class Analyzer(QThread):
    done = Signal(object, list)
    progress = Signal(int, int)
    failed = Signal(str)

    def __init__(self, path: str, use_ner: bool, force_ocr: bool):
        super().__init__()
        self.path, self.use_ner, self.force_ocr = path, use_ner, force_ocr

    def run(self):
        try:
            doc = engine.load(self.path, self.force_ocr, lambda i, n: self.progress.emit(i, n))
            self.done.emit(doc, detect.detect(doc.text, self.use_ner))
        except Exception as e:  # noqa: BLE001
            self.failed.emit(str(e))


class UpdateChecker(QThread):
    result = Signal(object)
    failed = Signal(str)

    def run(self):
        try:
            self.result.emit(updater.check())
        except Exception as e:  # noqa: BLE001
            self.failed.emit(str(e))


class UpdateInstaller(QThread):
    ok = Signal()
    failed = Signal(str)

    def __init__(self, info):
        super().__init__()
        self.info = info

    def run(self):
        try:
            updater.download_and_install(self.info)
            self.ok.emit()
        except Exception as e:  # noqa: BLE001
            self.failed.emit(str(e))



class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(f"SchwarzWerk {__version__} – lokal & offline")
        self.resize(1280, 820)
        self.setAcceptDrops(True)
        self.setStyleSheet(STYLE)
        self.path: str | None = None
        self.doc: engine.Document | None = None
        self.findings: dict[str, str] = {}   # Begriff -> Kategorie
        self.checked: dict[str, bool] = {}   # Begriff -> wird geschwärzt
        self.areas: list[tuple[int, object]] = []  # manuell gezogene Bereiche
        self.worker: Analyzer | None = None

        # --- obere Leiste ---
        open_btn = QPushButton("📂 Dokument öffnen…")
        open_btn.clicked.connect(self.open_dialog)
        self.save_btn = QPushButton("💾 Geschwärzt speichern…")
        self.save_btn.setEnabled(False)
        self.save_btn.setStyleSheet("font-weight:bold; padding:5px 14px;")
        self.save_btn.clicked.connect(self.save)
        self.ner_cb = QCheckBox("Namen/Orte/Firmen per KI erkennen (lokal)")
        self.ner_cb.setChecked(detect.nlp_available())
        self.ner_cb.setEnabled(detect.nlp_available())
        self.ner_cb.toggled.connect(self.redetect)
        self.ocr_cb = QCheckBox("Texterkennung (OCR) auf allen Seiten erzwingen")
        self.ocr_cb.setToolTip("Gescannte Seiten werden automatisch per OCR gelesen. Diese Option erzwingt OCR\n"
                               "auch für gemischte Seiten (Text + eingescannte Bereiche). Langsamer.")
        self.ocr_cb.setEnabled(pdf.ocr_available())
        self.ocr_cb.toggled.connect(self.reanalyze)
        self.upd_btn = QPushButton("🔄 Updates")
        self.upd_btn.setToolTip("Fragt bei GitHub nach einer neuen Version. Es werden keine Dokumentdaten gesendet.")
        self.upd_btn.clicked.connect(self.check_updates)
        top = QHBoxLayout()
        for w in (open_btn, self.ner_cb, self.ocr_cb):
            top.addWidget(w)
        top.addStretch()
        top.addWidget(self.upd_btn)
        top.addWidget(self.save_btn)

        # --- Ansicht ---
        self.view = PageView()
        self.view.boxClicked.connect(self.toggle_term)
        self.view.areaAdded.connect(self.add_area)
        self.view.areaRemoved.connect(self.remove_area)
        self.textview = QTextBrowser()
        self.placeholder = QLabel("Dokument hierher ziehen\noder „Dokument öffnen“ wählen.\n\n"
                                  "PDF · Word · Scans (JPG, PNG, TIFF)")
        self.placeholder.setAlignment(Qt.AlignCenter)
        self.placeholder.setStyleSheet("font-size:18px; color:#868e96; border:2px dashed #ced4da;")
        self.stack = QStackedWidget()
        for w in (self.placeholder, self.view, self.textview):
            self.stack.addWidget(w)

        self.mode_btn = QPushButton("👁 Original zeigen")
        self.mode_btn.setCheckable(True)
        self.mode_btn.toggled.connect(self.toggle_view_mode)
        self.area_btn = QPushButton("▭ Bereich schwärzen")
        self.area_btn.setCheckable(True)
        self.area_btn.setToolTip("Mit der Maus ein Rechteck über die Seite ziehen, um einen Bereich zu schwärzen\n"
                                 "(z. B. Unterschrift, Stempel, Foto, nicht erkannter Text). Rechtsklick entfernt ihn.")
        self.area_btn.toggled.connect(self.view.set_area_mode)
        zoom_out, zoom_in, fit = QPushButton("−"), QPushButton("+"), QPushButton("Seitenbreite")
        zoom_out.clicked.connect(lambda: self.view.zoom(1 / 1.2))
        zoom_in.clicked.connect(lambda: self.view.zoom(1.2))
        fit.clicked.connect(self.view.fit_width)
        for b in (zoom_out, zoom_in):
            b.setFixedWidth(32)
        self.view_bar = QWidget()
        vb = QHBoxLayout(self.view_bar)
        vb.setContentsMargins(0, 0, 0, 0)
        for w in (self.mode_btn, self.area_btn):
            vb.addWidget(w)
        vb.addStretch()
        vb.addWidget(QLabel("Zoom (Strg+Mausrad):"))
        for w in (zoom_out, zoom_in, fit):
            vb.addWidget(w)
        self.view_bar.setEnabled(False)

        left = QWidget()
        ll = QVBoxLayout(left)
        ll.setContentsMargins(0, 0, 0, 0)
        ll.addWidget(self.view_bar)
        ll.addWidget(self.stack)

        # --- Seitenleiste: Filter + Treffer ---
        self.filter_btns: dict[str, QPushButton] = {}
        frow = QHBoxLayout()
        for g in detect.GROUPS:
            b = QPushButton(g)
            b.setCheckable(True)
            b.setChecked(True)
            b.setProperty("filter", True)
            b.setToolTip(f"Kategorie „{g}“ schwärzen ein/aus")
            b.toggled.connect(self.refresh)
            self.filter_btns[g] = b
            frow.addWidget(b)
        frow.addStretch()

        self.list = QListWidget()
        self.list.itemChanged.connect(self.item_changed)
        self.list.itemClicked.connect(self.jump_to)
        all_btn, none_btn, add_btn = QPushButton("Alle"), QPushButton("Keine"), QPushButton("＋ Begriff")
        all_btn.clicked.connect(lambda: self.check_all(True))
        none_btn.clicked.connect(lambda: self.check_all(False))
        add_btn.clicked.connect(self.add_term)
        self.summary = QLabel()
        self.summary.setWordWrap(True)

        side = QWidget()
        sl = QVBoxLayout(side)
        sl.setContentsMargins(6, 0, 0, 0)
        sl.addWidget(QLabel("<b>Filter</b> – welche Kategorien geschwärzt werden:"))
        sl.addLayout(frow)
        sl.addWidget(QLabel("<b>Gefundene Daten</b> (Haken = wird geschwärzt, Klick = zur Stelle springen)"))
        sl.addWidget(self.list)
        row = QHBoxLayout()
        for w in (all_btn, none_btn, add_btn):
            row.addWidget(w)
        sl.addLayout(row)
        sl.addWidget(self.summary)

        split = QSplitter()
        split.addWidget(left)
        split.addWidget(side)
        split.setSizes([880, 400])

        central = QWidget()
        lay = QVBoxLayout(central)
        lay.addLayout(top)
        lay.addWidget(split)
        self.setCentralWidget(central)
        self.status = self.statusBar()
        self.status.showMessage("Bereit. Alle Daten bleiben auf diesem Computer.")
        self.addAction(QAction("Öffnen", self, shortcut="Ctrl+O", triggered=self.open_dialog))
        self.addAction(QAction("Speichern", self, shortcut="Ctrl+S", triggered=self.save))

    def check_updates(self):
        if QMessageBox.question(
                self, "Nach Updates suchen",
                "SchwarzWerk fragt jetzt bei GitHub (github.com) nach einer neuen Version.\n"
                "Dabei werden KEINE Dokumente oder Inhalte übertragen.\n\nFortfahren?") != QMessageBox.Yes:
            return
        self.upd_btn.setEnabled(False)
        self.status.showMessage("Suche nach Updates …")
        self._upd = UpdateChecker()
        self._upd.result.connect(self._update_found)
        self._upd.failed.connect(lambda m: self._update_error(f"Update-Prüfung fehlgeschlagen:\n{m}"))
        self._upd.start()

    def _update_error(self, msg: str):
        self.upd_btn.setEnabled(True)
        self.status.showMessage("Bereit.")
        QMessageBox.warning(self, "Update", msg)

    def _update_found(self, info):
        self.upd_btn.setEnabled(True)
        self.status.showMessage("Bereit.")
        if info is None:
            QMessageBox.information(self, "Update", f"Sie verwenden die neueste Version ({__version__}).")
            return
        if not updater.is_frozen():
            QMessageBox.information(self, "Update", f"Version {info.version} ist verfügbar.\n"
                                    "Bitte die neue Version von GitHub herunterladen.")
            return
        if QMessageBox.question(self, "Update verfügbar",
                                f"Version {info.version} ist verfügbar (installiert: {__version__}).\n\n"
                                f"{info.notes[:800]}\n\nJetzt herunterladen und installieren? "
                                "SchwarzWerk wird dazu neu gestartet.") != QMessageBox.Yes:
            return
        self.upd_btn.setEnabled(False)
        self.status.showMessage("Lade Update herunter …")
        self._inst = UpdateInstaller(info)
        self._inst.ok.connect(self._update_ready)
        self._inst.failed.connect(lambda m: self._update_error(f"Update fehlgeschlagen:\n{m}"))
        self._inst.start()

    def _update_ready(self):
        QMessageBox.information(self, "Update", "Update geprüft und bereit. SchwarzWerk startet jetzt neu.")
        QApplication.quit()

    # --- Drag & Drop ---
    # --- Drag & Drop ---
    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dropEvent(self, e):
        urls = e.mimeData().urls()
        if urls:
            self.load(urls[0].toLocalFile())

    # --- Laden & Analyse ---
    def open_dialog(self):
        path, _ = QFileDialog.getOpenFileName(self, "Dokument öffnen", "", FILTER)
        if path:
            self.load(path)

    def load(self, path: str):
        try:
            h = engine.handler(path)
        except ValueError as e:
            QMessageBox.warning(self, "Nicht unterstützt", str(e))
            return
        if self.worker and self.worker.isRunning():
            QMessageBox.information(self, "Bitte warten", "Das vorige Dokument wird noch analysiert.")
            return
        self.path, self.doc = path, None
        self.findings, self.checked, self.areas = {}, {}, []
        self.list.clear()
        self.area_btn.setChecked(False)
        if h is pdf:  # sofort originalgetreu anzeigen – Analyse/OCR läuft danach im Hintergrund
            try:
                self.view.load(path)
                self.stack.setCurrentWidget(self.view)
                self.view_bar.setEnabled(True)
            except Exception as e:  # noqa: BLE001
                QMessageBox.critical(self, "Fehler", f"Datei kann nicht geöffnet werden:\n{e}")
                return
        else:
            self.view.clear_document()
            self.textview.setPlainText("Word-Dokument wird für die Ansicht vorbereitet …")
            self.stack.setCurrentWidget(self.textview)
            self.view_bar.setEnabled(False)
        self.setWindowTitle(f"SchwarzWerk {__version__} – {Path(path).name}")
        self.reanalyze()

    def reanalyze(self):
        if not self.path or (self.worker and self.worker.isRunning()):
            return
        self.status.showMessage(f"Analysiere {Path(self.path).name} …")
        self.save_btn.setEnabled(False)
        QApplication.setOverrideCursor(QCursor(Qt.BusyCursor))
        self.worker = Analyzer(self.path, self.ner_cb.isChecked(), self.ocr_cb.isChecked())
        self.worker.progress.connect(
            lambda i, n: self.status.showMessage(f"Analysiere Seite {i} von {n} … (Scans werden per OCR gelesen)"))
        self.worker.done.connect(self.show_results)
        self.worker.failed.connect(self._analysis_failed)
        self.worker.start()

    def _analysis_failed(self, msg: str):
        QApplication.restoreOverrideCursor()
        self.status.showMessage("Fehler bei der Analyse.")
        QMessageBox.critical(self, "Fehler", msg)

    def redetect(self):
        if not self.doc:
            return
        QApplication.setOverrideCursor(QCursor(Qt.WaitCursor))
        try:
            self._set_findings(detect.detect(self.doc.text, self.ner_cb.isChecked()))
        finally:
            QApplication.restoreOverrideCursor()

    def show_results(self, doc: engine.Document, findings: list):
        QApplication.restoreOverrideCursor()
        self.doc = doc
        if not doc.is_pdf_like:
            if doc.view_pdf:
                self.view.load(doc.view_pdf)
                self.stack.setCurrentWidget(self.view)
                self.view_bar.setEnabled(True)
                self.area_btn.setEnabled(False)  # Bereichs-Schwärzung nur bei PDF/Scans
            else:
                self.stack.setCurrentWidget(self.textview)
        else:
            self.area_btn.setEnabled(True)
        if not doc.text.strip():
            QMessageBox.warning(self, "Kein Text gefunden",
                                "Im Dokument wurde kein Text erkannt. Bitte „Texterkennung (OCR) erzwingen“ "
                                "aktivieren, Begriffe manuell hinzufügen oder Bereiche mit der Maus schwärzen.")
        self._set_findings(findings)
        self.save_btn.setEnabled(True)
        ocr = " (per OCR gelesen)" if doc.analysis and doc.analysis.ocr_used and doc.is_pdf_like else ""
        self.status.showMessage(f"{Path(self.path).name}: {len(self.findings)} Treffer{ocr}.")

    def _set_findings(self, findings: list):
        manual = {t: c for t, c in self.findings.items() if c == "MANUELL"}
        old = dict(self.checked)
        self.findings = {f.text: f.category for f in detect.unique_terms(findings)}
        self.findings.update(manual)
        self.checked = {t: old.get(t, True) for t in self.findings}
        self.refresh()

    # --- Liste & Filter ---
    def group_on(self, cat: str) -> bool:
        g = detect.group_of(cat)
        return g is None or self.filter_btns[g].isChecked()

    def active_terms(self) -> list[str]:
        return [t for t, c in self.findings.items() if self.checked.get(t) and self.group_on(c)]

    def refresh(self, *_):
        counts = {g: 0 for g in detect.GROUPS}
        for c in self.findings.values():
            if (g := detect.group_of(c)) in counts:
                counts[g] += 1
        for g, b in self.filter_btns.items():
            b.setText(f"{g} ({counts[g]})")

        self.list.blockSignals(True)
        self.list.clear()
        order = list(detect.GROUPS) + [None]
        items = sorted(self.findings.items(),
                       key=lambda kv: (order.index(detect.group_of(kv[1])), kv[0].casefold()))
        for term, cat in items:
            if not self.group_on(cat):
                continue
            g = detect.group_of(cat)
            it = QListWidgetItem(f"{term}")
            it.setData(Qt.UserRole, term)
            it.setToolTip(f"{detect.CATEGORIES.get(cat, cat)} – Gruppe: {g or 'Manuell'}")
            it.setForeground(QColor(GROUP_COLORS[g]))
            it.setText(f"{g or 'Manuell'}:  {term}")
            it.setFlags(it.flags() | Qt.ItemIsUserCheckable)
            it.setCheckState(Qt.Checked if self.checked.get(term) else Qt.Unchecked)
            self.list.addItem(it)
        self.list.blockSignals(False)
        self.update_preview()

    def item_changed(self, it: QListWidgetItem):
        self.checked[it.data(Qt.UserRole)] = it.checkState() == Qt.Checked
        self.update_preview()

    def toggle_term(self, term: str):
        if term in self.checked:
            self.checked[term] = not self.checked[term]
            self.refresh()

    def check_all(self, on: bool):
        for t, c in self.findings.items():
            if self.group_on(c):
                self.checked[t] = on
        self.refresh()

    def add_term(self):
        term, ok = QInputDialog.getText(self, "Begriff hinzufügen", "Text, der zusätzlich geschwärzt werden soll:")
        if ok and term.strip():
            self.findings[term.strip()] = "MANUELL"
            self.checked[term.strip()] = True
            self.refresh()
            if self.doc and self.doc.analysis and not self.doc.boxes([term.strip()]):
                self.status.showMessage(f"„{term.strip()}“ wurde im Dokument nicht als ganzes Wort gefunden "
                                        "– ggf. Bereich mit der Maus schwärzen.")

    def add_area(self, page: int, rect):
        self.areas.append((page, rect))
        self.update_preview()

    def remove_area(self, idx: int):
        if 0 <= idx < len(self.areas):
            del self.areas[idx]
            self.update_preview()

    def jump_to(self, it: QListWidgetItem):
        if self.doc:
            boxes = self.doc.boxes([it.data(Qt.UserRole)])
            if boxes:
                self.view.scroll_to(boxes[0].page, boxes[0].rect)

    def toggle_view_mode(self, original: bool):
        self.view.redacted_view = not original
        self.mode_btn.setText("⬛ Geschwärzt zeigen" if original else "👁 Original zeigen")
        self.update_preview()

    # --- Vorschau ---
    def update_preview(self):
        if not self.doc:
            return
        active = set(self.active_terms())
        if self.doc.analysis:
            boxes = self.doc.boxes(list(self.findings))
            self.view.set_overlays([(b, b.term in active) for b in boxes], self.areas)
            n_found = {b.term for b in boxes}
            missing = [t for t in active if t not in n_found]
            self.summary.setText(f"{len(active)} Begriffe ausgewählt, {sum(b.term in active for b in boxes)} Stellen"
                                 f"{', ' + str(len(self.areas)) + ' Bereiche' if self.areas else ''} werden geschwärzt."
                                 + (f"<br><span style='color:#c92a2a'>Nicht auf den Seiten gefunden: "
                                    f"{html.escape(', '.join(missing[:5]))}</span>" if missing else ""))
        else:
            self._text_preview(active)

    def _text_preview(self, active: set[str]):
        text = self.doc.text
        out, pos = [], 0
        if active:
            alts = "|".join(r"\s+".join(re.escape(w) for w in t.split()) for t in sorted(active, key=len, reverse=True))
            for m in re.finditer(r"(?<!\w)(?:" + alts + r")(?!\w)", text, re.IGNORECASE):
                out.append(html.escape(text[pos:m.start()]))
                out.append(f'<span style="background:#000;color:#ff0">{html.escape(m.group())}</span>')
                pos = m.end()
        out.append(html.escape(text[pos:]))
        self.textview.setHtml("<p style='color:#868e96'>Originalansicht für Word-Dateien benötigt ein installiertes "
                              "Microsoft Word. Textansicht:</p><pre style='white-space:pre-wrap;"
                              f"font-family:Segoe UI,sans-serif'>{''.join(out)}</pre>")
        self.summary.setText(f"{len(active)} Begriffe werden geschwärzt.")

    # --- Speichern ---
    def save(self):
        if not self.path or not self.doc:
            return
        src = Path(self.path)
        suffix = engine.output_suffix(self.path)
        default = str(src.with_name(f"{src.stem}_geschwaerzt{suffix}"))
        dst, _ = QFileDialog.getSaveFileName(self, "Geschwärzt speichern", default, f"*{suffix}")
        if not dst:
            return
        if Path(dst).resolve() == src.resolve():
            QMessageBox.warning(self, "Achtung", "Bitte nicht die Originaldatei überschreiben.")
            return
        self.status.showMessage("Schwärze und speichere …")
        QApplication.setOverrideCursor(QCursor(Qt.WaitCursor))
        try:
            n = self.doc.redact(dst, self.active_terms(), self.areas)
        except Exception as e:  # noqa: BLE001
            QMessageBox.critical(self, "Fehler beim Speichern", str(e))
            return
        finally:
            QApplication.restoreOverrideCursor()
        self.status.showMessage(f"Gespeichert: {dst} ({n} Stellen geschwärzt)")
        QMessageBox.information(self, "Fertig", f"{n} Stellen geschwärzt.\n\n{dst}\n\n"
                                "Bitte das Ergebnis vor der Weitergabe kurz prüfen.")


def main():
    block_network()
    app = QApplication(sys.argv)
    win = MainWindow()
    win.show()
    if len(sys.argv) > 1:
        QTimer.singleShot(0, lambda: win.load(sys.argv[1]))
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
