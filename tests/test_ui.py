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
    """Ergebnis einer abgebrochenen/alten Analyse darf das aktuelle Dokument nicht überschreiben."""
    current = win.doc
    win.reanalyze()
    old = win.worker
    win.reanalyze()  # alte Analyse wird abgelöst
    assert win.worker is not old
    old.done.emit(object(), [])
    QApplication.processEvents()
    assert win.doc is current
    for w in (old, win.worker):
        w.wait(30000)
    QApplication.processEvents()
