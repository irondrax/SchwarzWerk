"""Grafische Oberfläche (PySide6)."""
from __future__ import annotations

import html
import re
import sys
from pathlib import Path

from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtGui import QAction, QCursor
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QFileDialog, QHBoxLayout, QInputDialog, QLabel, QListWidget,
    QListWidgetItem, QMainWindow, QMessageBox, QPushButton, QSplitter, QTextBrowser,
    QVBoxLayout, QWidget,
)

from . import __version__, detect, engine, pdf, updater
from .offline import block_network

FILTER = ("Dokumente (*.pdf *.docx *.png *.jpg *.jpeg *.tif *.tiff *.bmp);;PDF (*.pdf);;Word (*.docx);;"
          "Scans/Bilder (*.png *.jpg *.jpeg *.tif *.tiff *.bmp)")


class Analyzer(QThread):
    done = Signal(str, list)
    failed = Signal(str)

    def __init__(self, path: str, use_ner: bool, include_org: bool, force_ocr: bool):
        super().__init__()
        self.path, self.use_ner, self.include_org, self.force_ocr = path, use_ner, include_org, force_ocr

    def run(self):
        try:
            text = engine.extract_text(self.path, self.force_ocr)
            self.done.emit(text, detect.detect(text, self.use_ner, self.include_org))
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
        self.resize(1100, 720)
        self.setAcceptDrops(True)
        self.path: str | None = None
        self.text = ""
        self.worker: Analyzer | None = None

        open_btn = QPushButton("📂 Dokument öffnen…")
        open_btn.clicked.connect(self.open_dialog)
        self.save_btn = QPushButton("💾 Geschwärzt speichern…")
        self.save_btn.setEnabled(False)
        self.save_btn.clicked.connect(self.save)
        add_btn = QPushButton("＋ Begriff hinzufügen")
        add_btn.clicked.connect(self.add_term)
        self.ner_cb = QCheckBox("Namen/Orte per KI erkennen (lokal)")
        self.ner_cb.setChecked(detect.nlp_available())
        self.ner_cb.setEnabled(detect.nlp_available())
        self.org_cb = QCheckBox("Firmen/Organisationen")
        self.ocr_cb = QCheckBox("Texterkennung (OCR) auf allen PDF-Seiten erzwingen")
        self.ocr_cb.setToolTip("Gescannte Seiten werden automatisch per OCR gelesen. Diese Option erzwingt OCR\n"
                               "auch für gemischte Seiten (Text + eingescannte Bereiche). Langsamer.")
        self.ocr_cb.setEnabled(pdf.ocr_available())
        for cb in (self.ner_cb, self.org_cb, self.ocr_cb):
            cb.toggled.connect(self.reanalyze)

        top = QHBoxLayout()
        for w in (open_btn, self.ner_cb, self.org_cb, self.ocr_cb):
            top.addWidget(w)
        top.addStretch()
        self.upd_btn = QPushButton("🔄 Updates")
        self.upd_btn.setToolTip("Fragt bei GitHub nach einer neuen Version. Es werden keine Dokumentdaten gesendet.")
        self.upd_btn.clicked.connect(self.check_updates)
        top.addWidget(self.upd_btn)
        top.addWidget(self.save_btn)

        self.preview = QTextBrowser()
        self.preview.setPlaceholderText("Dokument hierher ziehen oder „Dokument öffnen“ wählen.")
        self.list = QListWidget()
        self.list.itemChanged.connect(self.render_preview)
        all_btn = QPushButton("Alle")
        all_btn.clicked.connect(lambda: self.check_all(True))
        none_btn = QPushButton("Keine")
        none_btn.clicked.connect(lambda: self.check_all(False))

        side = QWidget()
        sl = QVBoxLayout(side)
        sl.addWidget(QLabel("<b>Gefundene Daten</b> (Haken = wird geschwärzt)"))
        sl.addWidget(self.list)
        row = QHBoxLayout()
        for w in (all_btn, none_btn, add_btn):
            row.addWidget(w)
        sl.addLayout(row)

        split = QSplitter()
        split.addWidget(self.preview)
        split.addWidget(side)
        split.setSizes([700, 400])

        central = QWidget()
        lay = QVBoxLayout(central)
        lay.addLayout(top)
        lay.addWidget(split)
        self.setCentralWidget(central)
        self.status = self.statusBar()
        self.status.showMessage("Bereit. Alle Daten bleiben auf diesem Computer.")

        act = QAction("Öffnen", self, shortcut="Ctrl+O", triggered=self.open_dialog)
        self.addAction(act)

    # --- Updates ---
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
    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dropEvent(self, e):
        urls = e.mimeData().urls()
        if urls:
            self.load(urls[0].toLocalFile())

    # --- Ablauf ---
    def open_dialog(self):
        path, _ = QFileDialog.getOpenFileName(self, "Dokument öffnen", "", FILTER)
        if path:
            self.load(path)

    def load(self, path: str):
        try:
            engine.handler(path)
        except ValueError as e:
            QMessageBox.warning(self, "Nicht unterstützt", str(e))
            return
        self.path = path
        self.reanalyze()

    def reanalyze(self):
        if not self.path or (self.worker and self.worker.isRunning()):
            return
        manual = [self.list.item(i).text() for i in range(self.list.count())
                  if self.list.item(i).data(Qt.UserRole) == "MANUELL"]
        self.status.showMessage(f"Analysiere {Path(self.path).name} … (Scans werden per OCR gelesen, das kann dauern)")
        self.save_btn.setEnabled(False)
        self.worker = Analyzer(self.path, self.ner_cb.isChecked(), self.org_cb.isChecked(),
                               self.ocr_cb.isChecked())
        self.worker.done.connect(lambda t, f: self.show_results(t, f, manual))
        self.worker.failed.connect(lambda m: QMessageBox.critical(self, "Fehler", m))
        self.worker.start()

    def show_results(self, text: str, findings: list, manual: list[str]):
        self.text = text
        if not text.strip():
            QMessageBox.warning(self, "Kein Text gefunden",
                                "Im Dokument wurde kein Text erkannt. Bei Scans bitte die Option "
                                "„Texterkennung (OCR) erzwingen“ aktivieren oder Begriffe manuell hinzufügen.")
        self.list.blockSignals(True)
        self.list.clear()
        for f in detect.unique_terms(findings):
            self._add_item(f.text, f.category)
        for m in manual:
            self._add_item(m, "MANUELL")
        self.list.blockSignals(False)
        self.render_preview()
        self.save_btn.setEnabled(True)
        self.status.showMessage(f"{Path(self.path).name}: {self.list.count()} Treffer gefunden.")

    def _add_item(self, text: str, cat: str):
        item = QListWidgetItem(f"{text}")
        item.setToolTip(detect.CATEGORIES.get(cat, cat))
        item.setText(text)
        item.setData(Qt.UserRole, cat)
        item.setFlags(item.flags() | Qt.ItemIsUserCheckable)
        item.setCheckState(Qt.Checked)
        self.list.addItem(item)

    def add_term(self):
        term, ok = QInputDialog.getText(self, "Begriff hinzufügen", "Text, der zusätzlich geschwärzt werden soll:")
        if ok and term.strip():
            self._add_item(term.strip(), "MANUELL")

    def check_all(self, on: bool):
        self.list.blockSignals(True)
        for i in range(self.list.count()):
            self.list.item(i).setCheckState(Qt.Checked if on else Qt.Unchecked)
        self.list.blockSignals(False)
        self.render_preview()

    def selected_terms(self) -> list[str]:
        return [self.list.item(i).text() for i in range(self.list.count())
                if self.list.item(i).checkState() == Qt.Checked]

    def render_preview(self, *_):
        if not self.text:
            return
        terms = sorted(set(self.selected_terms()), key=len, reverse=True)
        out, pos = [], 0
        if terms:
            pat = re.compile("|".join(re.escape(t) for t in terms))
            for m in pat.finditer(self.text):
                out.append(html.escape(self.text[pos:m.start()]))
                out.append(f'<span style="background:#000;color:#ff0">{html.escape(m.group())}</span>')
                pos = m.end()
        out.append(html.escape(self.text[pos:]))
        self.preview.setHtml(f'<pre style="white-space:pre-wrap;font-family:Segoe UI,sans-serif">{"".join(out)}</pre>')

    def save(self):
        if not self.path:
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
            n = engine.redact(self.path, dst, self.selected_terms(), self.ocr_cb.isChecked())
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
        win.load(sys.argv[1])
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
