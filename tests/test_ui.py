from pathlib import Path
"""Oberflächen-Tests (ohne Bildschirm)."""
import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6.QtWidgets")
import pymupdf as fitz  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from schwarzwerk import detect, engine, pdf  # noqa: E402

TEXT = "Herr Max Mustermann wohnt in der Hauptstraße 12, 10115 Berlin. Telefon 030 1234567."


@pytest.fixture(scope="module")
def app():
    a = QApplication.instance() or QApplication([])
    return a


@pytest.fixture
def win(app, tmp_path):
    from schwarzwerk.app import MainWindow
    d = fitz.open()
    d.new_page().insert_text((50, 72), TEXT, fontsize=11)
    path = tmp_path / "t.pdf"
    d.save(path)
    w = MainWindow()
    w.path = str(path)
    w.view.load(str(path))
    doc = engine.load(str(path))
    w.show_results(doc, detect.detect(doc.text, use_ner=False))
    yield w
    w._force_close = True
    w.close()


def test_undo_redo(win):
    term = "030 1234567"
    assert win.checked[term]
    win.set_term(term, False)
    assert term not in win.active_terms()
    win.undo()
    assert term in win.active_terms()
    win.redo()
    assert term not in win.active_terms()


def test_group_filter_and_category(win):
    win.set_group("Sonstiges", False)
    assert "030 1234567" not in win.active_terms()
    win.change_category("030 1234567", "PERSON")
    assert "030 1234567" in win.active_terms()


def test_manual_term_and_area(win, tmp_path):
    win.add_edit.setText("wohnt")
    win.add_term()
    assert win.findings["wohnt"] == "MANUELL"
    win.view.areaAdded.emit(0, fitz.Rect(0, 0, 10, 10))
    assert len(win.areas) == 1
    out = tmp_path / "o.pdf"
    win.doc.redact(str(out), win.active_terms(), win.areas)
    assert "wohnt" not in pdf.extract_text(str(out))


def test_tree_search(win):
    win.search.setText("Berlin")
    terms = [win.tree.topLevelItem(i).child(j).text(0) for i in range(win.tree.topLevelItemCount())
             for j in range(win.tree.topLevelItem(i).childCount())]
    assert terms == ["10115 Berlin"]


def test_cancel_analysis(tmp_path):
    d = fitz.open()
    for _ in range(3):
        d.new_page().insert_text((50, 72), TEXT)
    d.save(tmp_path / "m.pdf")
    with pytest.raises(pdf.AnalysisCancelled):
        pdf.analyze(str(tmp_path / "m.pdf"), progress=lambda i, n: i < 2)


def test_stale_analysis_is_ignored(win):
    """Ergebnis einer abgelösten Analyse darf das aktuelle Dokument nicht überschreiben."""
    sentinel = object()
    win.reanalyze()
    old = win.worker
    win.reanalyze()  # alte Analyse wird abgelöst
    assert win.worker is not old
    old.done.emit(sentinel, [])
    QApplication.processEvents()
    assert win.doc is not sentinel
    for w in (old, win.worker):
        w.wait(30000)
    QApplication.processEvents()


def _term_item(win, term):
    for i in range(win.tree.topLevelItemCount()):
        top = win.tree.topLevelItem(i)
        for j in range(top.childCount()):
            if top.child(j).data(0, 256) == term:
                return top.child(j)
    raise AssertionError(f"{term} nicht in der Liste")


def test_repeated_toggle_does_not_crash(win):
    """Regression: Abhaken/Abwählen mehrfach hintereinander löste einen Absturz aus (Baum wurde im
    eigenen Signal gelöscht). Jetzt wird das Signal verzögert verarbeitet."""
    from PySide6.QtCore import Qt
    term = "030 1234567"
    for k in range(10):
        _term_item(win, term).setCheckState(0, Qt.Unchecked if k % 2 == 0 else Qt.Checked)
        QApplication.processEvents()
    assert win.checked[term] is True
    group = _term_item(win, term).parent().data(0, 257)  # ROLE_GROUP
    for on in (False, True, False):
        top = next(win.tree.topLevelItem(i) for i in range(win.tree.topLevelItemCount())
                   if win.tree.topLevelItem(i).data(0, 257) == group)
        top.setCheckState(0, Qt.Checked if on else Qt.Unchecked)
        QApplication.processEvents()
    assert win.groups_on[group] is False


def test_recent_list_remove_and_clear(app, tmp_path, monkeypatch):
    from schwarzwerk.app import MainWindow
    files = []
    for n in ("a.pdf", "b.pdf", "c.pdf"):
        f = tmp_path / n
        f.write_bytes(b"x")
        files.append(str(f))
    w = MainWindow()
    w.settings.setValue("recent", files)
    w._refresh_recent()
    assert w.welcome.recent.count() == 3
    w._remove_recent(files[1])
    assert w.settings.value("recent", [], type=list) == [files[0], files[2]]
    assert w.welcome.recent.count() == 2
    from schwarzwerk import app as appmod
    monkeypatch.setattr(appmod, "yes_no", lambda *a, **k: True)
    w._clear_recent()
    assert w.settings.value("recent", [], type=list) == []
    assert w.welcome.recent.count() == 0
    w._force_close = True
    w.close()


def test_drop_on_child_widget_opens_document(app, tmp_path):
    """Regression: Ablegen auf Unterelemente (Ansicht, Textfeld) öffnete das Dokument nicht."""
    from PySide6.QtCore import QMimeData, QPointF, QUrl, Qt
    from PySide6.QtGui import QDragEnterEvent, QDropEvent
    from schwarzwerk.app import MainWindow
    f = tmp_path / "drop.pdf"
    d = fitz.open()
    d.new_page().insert_text((50, 72), TEXT, fontsize=11)
    d.save(f)
    w = MainWindow()
    w.show()
    mime = QMimeData()
    mime.setUrls([QUrl.fromLocalFile(str(f))])
    child = w.view.viewport()
    pos = QPointF(20, 20)
    enter = QDragEnterEvent(pos.toPoint(), Qt.CopyAction, mime, Qt.LeftButton, Qt.NoModifier)
    app.sendEvent(child, enter)
    drop = QDropEvent(pos, Qt.CopyAction, mime, Qt.LeftButton, Qt.NoModifier)
    app.sendEvent(child, drop)
    app.processEvents()
    assert Path(w.path) == f  # Qt liefert Pfade mit "/" – unter Windows sonst Unterschied
    w._force_close = True
    w.close()


def test_go_home_asks_and_resets(win, monkeypatch):
    """Startseite: bei offenem Dokument wird gefragt; 'Nein' behält das Dokument, 'Ja' beendet die Bearbeitung."""
    from schwarzwerk import app as appmod
    answers = iter(["cancel", "discard"])  # ungespeichert: Speichern/Verwerfen/Abbrechen
    monkeypatch.setattr(appmod, "save_discard_cancel", lambda *a, **k: next(answers))
    win.go_home()
    assert win.path is not None
    win.go_home()
    assert win.path is None and win.doc is None
    assert win.pages.currentWidget() is win.welcome


def test_logo_symbol_is_used_for_icon():
    from schwarzwerk import theme
    from PySide6.QtWidgets import QApplication
    QApplication.instance() or QApplication([])
    pm = theme.logo_symbol_pixmap(64)
    assert pm is not None and not pm.isNull()
    img = pm.toImage()
    assert any(img.pixelColor(x, y).alpha() > 200 and img.pixelColor(x, y).red() > 150
               for x in range(img.width()) for y in range(img.height()))  # rote Kante vorhanden
