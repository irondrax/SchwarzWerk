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


def _avg_icon_lum(btn):
    img = btn.icon().pixmap(20, 20).toImage()
    vals = [img.pixelColor(x, y) for x in range(img.width()) for y in range(img.height())]
    vals = [c for c in vals if c.alpha() > 128]
    return sum(c.lightness() for c in vals) / max(1, len(vals))


def test_theme_switch_redraws_icons_and_wordmark(win):
    """Regression: Symbole behielten nach dem Hell/Dunkel-Wechsel die alte Farbe."""
    from schwarzwerk import theme
    win.opts["theme"] = "light"
    win.apply_theme()
    light = _avg_icon_lum(win.undo_btn)
    win.toggle_theme()
    assert theme.is_dark()
    dark = _avg_icon_lum(win.undo_btn)
    assert dark > light + 100  # helle Symbole auf dunklem Grund
    assert win.theme_btn.property("sw_icon") == "sun"
    win.toggle_theme()
    assert not theme.is_dark()


def test_wordmark_colors_light_and_dark(app):
    from PySide6.QtGui import QColor, QImage
    from schwarzwerk import theme
    from schwarzwerk.widgets import Wordmark

    def render(mode):
        theme.apply(app, mode)
        w = Wordmark(40)
        w.resize(w.sizeHint())
        img = QImage(w.size(), QImage.Format_ARGB32)
        img.fill(QColor(30, 31, 34))
        from PySide6.QtCore import QPoint
        from PySide6.QtGui import QRegion
        from PySide6.QtWidgets import QWidget
        w.render(img, QPoint(0, 0), QRegion(), QWidget.RenderFlag.DrawChildren)
        cols = [img.pixelColor(x, y) for x in range(img.width()) for y in range(img.height())]
        red = any(abs(c.red() - 0xE1) < 12 and abs(c.green() - 0x39) < 12 and abs(c.blue() - 0x4F) < 12 for c in cols)
        black = any(c.red() < 30 and c.green() < 30 and c.blue() < 30 for c in cols)
        white = any(c.lightness() > 235 for c in cols)
        return red, black, white

    assert render("light") == (True, True, True)    # hell: weiße Schrift im schwarzen Balken, „Werk“ rot
    assert render("dark") == (True, True, True)     # dunkel: schwarze Schrift im weißen Balken, „Werk“ rot
    w = Wordmark(40)
    w.resize(w.sizeHint())
    for mode, corner in (("light", False), ("dark", True)):      # der Balken hebt sich vom Hintergrund ab
        theme.apply(app, mode)
        assert (w.grab().toImage().pixelColor(w.width() // 4, 5).lightness() > 200) is corner
    theme.apply(app, "light")


def test_logo_symbol_cut_out(app):
    from schwarzwerk import theme
    img = theme.logo_symbol_pixmap(128).toImage()
    assert img.pixelColor(0, 0).alpha() == 0                      # Hintergrund außen transparent
    mid = img.pixelColor(img.width() // 2, int(img.height() * 0.22))
    assert mid.alpha() == 255 and mid.lightness() > 240            # weiße Seite innen bleibt


def test_single_key_shortcuts_ignored_while_typing(win, monkeypatch):
    from PySide6.QtWidgets import QApplication
    monkeypatch.setattr(QApplication, "focusWidget", staticmethod(lambda: win.tree))
    assert not win._plain_key_ok()
    monkeypatch.setattr(QApplication, "focusWidget", staticmethod(lambda: win.search))
    assert not win._plain_key_ok()
    monkeypatch.setattr(QApplication, "focusWidget", staticmethod(lambda: win.view))
    assert win._plain_key_ok()


def test_goto_box_cycles_through_redactions(win):
    n = len(win._active_boxes())
    assert n >= 2
    win.goto_box(1)
    assert win.nav_label.text() == f"1 / {n}"
    win.goto_box(-1)
    assert win.nav_label.text() == f"{n} / {n}"


def test_plural_and_saved_bar_remembers_folder(win, tmp_path):
    from schwarzwerk.app import plural
    assert plural(1, "Stelle", "Stellen") == "Stelle" and plural(2, "Stelle", "Stellen") == "Stellen"
    out = tmp_path / "x_geschwaerzt.pdf"
    out.write_bytes(b"%PDF-1.4")
    win._saved(str(out), 1)
    assert win.settings.value("last_save_dir", "", type=str) == str(tmp_path)
    assert "1 Stelle geschwärzt" in win.success_text.text()
    assert not win.success.isHidden()


def test_progress_starts_without_page_zero(win):
    win.reanalyze()
    w = win.worker
    w.progress.emit(0, 3)  # direkt verarbeitet (gleicher Thread), bevor die echte Analyse weitermeldet
    assert "vorbereitet" in win.banner.label.text() and "Seite 0" not in win.banner.label.text()
    w.wait(30000)
    QApplication.processEvents()


def test_large_document_loads_lazily(app, tmp_path, monkeypatch):
    """Große Dokumente: Ansicht kehrt sofort zurück, Seiten werden nachgeladen; Dokument nur einmal geöffnet."""
    import time
    from schwarzwerk import preview
    d = fitz.open()
    for i in range(60):
        d.new_page().insert_text((50, 72), f"Seite {i + 1}", fontsize=14)
    path = tmp_path / "gross.pdf"
    d.save(path)
    opened = []
    real = preview.open_doc
    monkeypatch.setattr(preview, "open_doc", lambda p, **k: opened.append(p) or real(p, **k))
    v = preview.PageView()
    v.resize(800, 600)
    v.load(str(path))
    assert sum(1 for r in v._rendered if r) <= 3          # nur die ersten Seiten sofort
    t = time.time()
    while not v.all_rendered() and time.time() - t < 30:
        app.processEvents()
    assert v.all_rendered() and all(pm is not None for pm in v.page_pixmaps)
    assert len(opened) == 1                                # einmal geöffnet, nicht je Seite
    v.clear_document()
    assert v._doc is None


def test_close_waits_for_running_save(win):
    from PySide6.QtCore import QThread

    class SlowSave(QThread):
        def run(self):
            self.msleep(400)
    win.saver = SlowSave()
    win.saver.start()
    win._force_close = True
    win.close()
    assert not win.saver.isRunning()


def _wait_worker(w, app):
    import time
    t = time.time()
    while (w.worker is None or w.worker.isRunning() or w.doc is None) and time.time() - t < 30:
        app.processEvents()
    app.processEvents()


def _edited(win):
    win.set_term("030 1234567", False)
    win.set_group("Adresse", False)
    win.view.areaAdded.emit(0, fitz.Rect(10, 10, 60, 40))
    win._mutate(lambda: win.term_colors.__setitem__("10115 Berlin", "#123456"))


def test_remember_and_resume_without_new_analysis(win, app, tmp_path, monkeypatch):
    from schwarzwerk import app as appmod, pdf as pdfmod, session
    from schwarzwerk.app import MainWindow
    monkeypatch.setenv("SCHWARZWERK_SESSION_DIR", str(tmp_path / "sitzungen"))
    _edited(win)
    assert win.remember_state() and win.remembered
    assert win._confirm_discard()            # gemerkt -> keine Rückfrage beim Schließen
    assert session.auto_path(win.path).is_file()
    monkeypatch.setattr(pdfmod, "analyze", lambda *a, **k: (_ for _ in ()).throw(AssertionError("neu analysiert")))
    monkeypatch.setattr(appmod, "yes_no", lambda *a, **k: True)   # „Weitermachen“
    w2 = MainWindow()
    w2.load(win.path)
    _wait_worker(w2, app)
    assert w2.findings == win.findings
    assert w2.checked["030 1234567"] is False
    assert w2.groups_on["Adresse"] is False
    assert len(w2.areas) == 1 and w2.term_colors["10115 Berlin"] == "#123456"
    assert w2.boxes_all and w2.remembered      # wiederhergestellt = gemerkt, keine Rückfrage nötig
    w2._force_close = True
    w2.close()


def test_project_file_roundtrip(win, app, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QFileDialog
    from schwarzwerk.app import MainWindow
    monkeypatch.setenv("SCHWARZWERK_SESSION_DIR", str(tmp_path / "sitzungen"))
    _edited(win)
    proj = tmp_path / "bericht.swproj"
    monkeypatch.setattr(QFileDialog, "getSaveFileName", staticmethod(lambda *a, **k: (str(proj), "")))
    win.save_state_as()
    assert proj.is_file()
    w2 = MainWindow()
    w2.load(str(proj))                       # Projektdatei öffnen -> Dokument + Stand
    _wait_worker(w2, app)
    assert w2.path == win.path and w2.checked["030 1234567"] is False and len(w2.areas) == 1
    w2._force_close = True
    w2.close()


def test_changed_document_keeps_choices_but_not_areas(win, app, tmp_path, monkeypatch):
    from schwarzwerk import app as appmod
    from schwarzwerk.app import MainWindow
    monkeypatch.setenv("SCHWARZWERK_SESSION_DIR", str(tmp_path / "sitzungen"))
    _edited(win)
    win.remember_state()
    d = fitz.open()
    d.new_page().insert_text((50, 72), TEXT + " Neu hinzugefügt.", fontsize=11)
    d.save(win.path)                         # Original verändern
    asked = []
    monkeypatch.setattr(appmod, "yes_no", lambda p, title, *a, **k: asked.append(title) or True)
    w2 = MainWindow()
    w2.load(win.path)
    _wait_worker(w2, app)
    assert "Dokument verändert" in asked
    assert w2.checked["030 1234567"] is False and w2.areas == []
    w2._force_close = True
    w2.close()


def test_discard_dialog_offers_remember(win, tmp_path, monkeypatch):
    from schwarzwerk import app as appmod, session
    monkeypatch.setenv("SCHWARZWERK_SESSION_DIR", str(tmp_path / "sitzungen"))
    monkeypatch.setattr(appmod, "save_discard_cancel", lambda *a, **k: "remember")
    assert win._confirm_discard()
    assert session.load_auto(win.path) is not None
    win._refresh_recent()


def test_view_does_not_lock_original(app, tmp_path):
    """Windows: Während das Dokument angezeigt wird, muss das Original verschiebbar/änderbar bleiben."""
    import os
    from schwarzwerk import preview
    d = fitz.open()
    d.new_page().insert_text((50, 72), "Test", fontsize=14)
    path = tmp_path / "offen.pdf"
    d.save(path)
    v = preview.PageView()
    v.load(str(path))
    os.replace(path, tmp_path / "verschoben.pdf")   # unter Windows scheitert das bei offener Datei
    assert (tmp_path / "verschoben.pdf").exists()
    v.clear_document()


# ------------------------------------------------------------------ 0.8.4
def test_old_state_is_read_again_and_new_findings_are_added(win, app, tmp_path, monkeypatch):
    """Stand aus 0.8.3 (lückenhafte Wortliste): neu lesen, Haken und Bereiche behalten, Neues kommt aktiv dazu."""
    import json
    from schwarzwerk import app as appmod, session
    from schwarzwerk.app import MainWindow
    monkeypatch.setenv("SCHWARZWERK_SESSION_DIR", str(tmp_path / "sitzungen"))
    _edited(win)
    win.remember_state()
    f = session.auto_path(win.path)
    data = json.loads(f.read_text(encoding="utf-8"))
    data.pop("analysis_version")
    data["state"]["findings"].pop("10115 Berlin")            # hatte die alte Version übersehen
    data["analysis"]["pages"][0]["words"] = []
    f.write_text(json.dumps(data), encoding="utf-8")
    monkeypatch.setattr(appmod, "yes_no", lambda *a, **k: True)
    w2 = MainWindow()
    w2.load(win.path)
    _wait_worker(w2, app)
    assert w2.boxes_all and w2.checked["10115 Berlin"] is True
    assert w2.checked["030 1234567"] is False and len(w2.areas) == 1
    assert not w2.remembered                                  # Neues ist noch nicht gemerkt
    w2._force_close = True
    w2.close()


def _save_to(win, monkeypatch, dst):
    from PySide6.QtWidgets import QFileDialog
    monkeypatch.setattr(QFileDialog, "getSaveFileName", staticmethod(lambda *a, **k: (str(dst), "")))
    return win.save(wait=True)


def test_save_warns_when_term_is_still_readable(win, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QMessageBox
    seen = []
    monkeypatch.setattr(QMessageBox, "warning", staticmethod(lambda _p, title, text, *a: seen.append((title, text))))
    monkeypatch.setattr(engine, "verify", lambda *a: [("030 1234567", "Seite 1")])
    win.show()
    assert _save_to(win, monkeypatch, tmp_path / "o.pdf") is False
    assert seen and seen[0][0] == "Schwärzung unvollständig" and "030 1234567" in seen[0][1]
    assert win.dirty and not win.success.isVisible()


def test_save_asks_when_active_term_has_no_box(win, tmp_path, monkeypatch):
    from schwarzwerk import app as appmod
    asked = []
    monkeypatch.setattr(appmod, "yes_no", lambda _p, title, text, **k: asked.append((title, text)) and False)
    win.findings["Gibtesnicht"] = "MANUELL"
    win.checked["Gibtesnicht"] = True
    assert _save_to(win, monkeypatch, tmp_path / "o.pdf") is False
    assert asked[0][0] == "Nicht alles gefunden" and "Gibtesnicht" in asked[0][1]
    assert not (tmp_path / "o.pdf").exists()


def test_save_refuses_changed_original(win, tmp_path, monkeypatch):
    from schwarzwerk import app as appmod
    asked = []
    monkeypatch.setattr(appmod, "yes_no", lambda _p, title, text, **k: asked.append(title) and False)
    d = fitz.open()
    d.new_page().insert_text((50, 400), TEXT, fontsize=11)
    d.save(win.path)
    assert _save_to(win, monkeypatch, tmp_path / "o.pdf") is False
    QApplication.processEvents()
    assert asked == ["Dokument verändert"] and not (tmp_path / "o.pdf").exists()


def test_restart_later_keeps_unsaved_question(win, monkeypatch):
    """„Später neu starten“ darf die Rückfrage bei ungespeicherter Arbeit nicht abschalten."""
    from schwarzwerk import app as appmod
    monkeypatch.setattr(appmod, "yes_no", lambda *a, **k: False)
    monkeypatch.setattr(win, "_confirm_discard", lambda: False)
    monkeypatch.setattr(appmod.QApplication, "quit", lambda: pytest.fail("darf nicht beenden"))
    win._udlg = appmod.UpdateDialog(win)
    win._restart_after_update()
    assert win._force_close is False


def test_clear_recent_forgets_paths_everywhere(win, monkeypatch):
    from schwarzwerk import app as appmod
    monkeypatch.setattr(appmod, "yes_no", lambda *a, **k: True)
    win.opts["recent"] = True
    win._remember("/geheim/akte.pdf")
    assert "akte" in win.settings.value("recent_times", "", type=str)
    win._clear_recent()
    assert "akte" not in str(win.settings.value("recent_times", "", type=str))


def test_missing_ocr_data_is_reported(win, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QMessageBox
    seen = []
    monkeypatch.setattr(QMessageBox, "warning", staticmethod(lambda _p, title, *a: seen.append(title)))
    monkeypatch.setattr(pdf, "tessdata_dir", lambda: None)
    d = fitz.open()
    p = d.new_page()
    p.insert_image(p.rect, pixmap=fitz.Pixmap(fitz.csGRAY, 200, 200, bytes(40000), 0))
    d.save(tmp_path / "scan.pdf")
    doc = engine.load(str(tmp_path / "scan.pdf"))
    assert doc.analysis.unread == [0]
    win._warn_unread(doc)
    assert seen == ["Scan nicht gelesen"]


# ------------------------------------------------------------------ 0.8.5 unsichere Treffer
def _with_unsure(win):
    F = detect.Finding
    win._set_findings([F("Max Mustermann", "PERSON"), F("Telefon", "ORT", sure=False)])
    win.checked.pop("Telefon", None)
    win.checked["Telefon"] = False
    win._recompute_boxes()
    win.refresh()


def test_uncertain_hits_are_shown_but_not_redacted(win):
    win.checked.clear()
    win._set_findings([detect.Finding("Max Mustermann", "PERSON"), detect.Finding("Telefon", "ORT", sure=False)])
    win._recompute_boxes()
    win.refresh()
    assert win.active_terms() == ["Max Mustermann"]
    assert any(b.term == "Telefon" for b in win.boxes_all)      # gestrichelt auf der Seite sichtbar
    assert _term_item(win, "Telefon").text(0).endswith("?")
    assert not win.unsure_hint.isHidden() and "1" in win.unsure_hint.text()
    win.accept_unsure()
    assert "Telefon" in win.active_terms() and win.unsure_hint.isHidden()
    win.undo()
    assert "Telefon" not in win.active_terms()


def test_save_asks_once_about_uncertain_hits(win, tmp_path, monkeypatch):
    from schwarzwerk import app as appmod
    asked = []
    monkeypatch.setattr(appmod, "yes_no", lambda _p, title, text, **k: asked.append(title) and False)
    _with_unsure(win)
    assert _save_to(win, monkeypatch, tmp_path / "o.pdf") is False and asked == ["Unsichere Treffer"]
    assert _save_to(win, monkeypatch, tmp_path / "o.pdf") is True and len(asked) == 1
    with fitz.open(tmp_path / "o.pdf") as d:
        assert "Telefon" in d[0].get_text() and "Mustermann" not in d[0].get_text()


def test_uncertain_marks_survive_saved_state(win):
    from schwarzwerk import session
    _with_unsure(win)
    data = session.build(win)
    win.unsure = set()
    session.apply(win, data)
    assert win.unsure == {"Telefon"} and win.checked["Telefon"] is False


# ------------------------------------------------------------------ 0.8.7 Startseite
def _files(tmp_path, *names):
    out = []
    for n in names:
        (tmp_path / n).write_bytes(b"x")
        out.append(str(tmp_path / n))
    return out


def test_start_page_first_run_shows_steps(app):
    from schwarzwerk.widgets import WelcomePage
    w = WelcomePage()
    w.set_recent([])
    assert not w.steps.isHidden() and w.recent.isHidden() and w.card.isHidden() and w.clear_btn.isHidden()


def test_start_page_continue_card(app, tmp_path):
    from schwarzwerk.widgets import WelcomePage
    a, b, c = _files(tmp_path, "a.pdf", "b.docx", "c.jpg")
    w = WelcomePage()
    w.set_recent([a, b, c], {}, {b: "Stand gemerkt heute 14:32 · 23 Treffer"})
    assert w.steps.isHidden() and not w.card.isHidden()
    assert w.card.name.text() == "b.docx" and w.card.note.text() == "Stand gemerkt heute 14:32, 23 Treffer"
    assert w.recent.count() == 2                                 # b steht nur in der Karte
    got = []
    w.resumeRequested.connect(got.append)
    w.card.btn.click()
    assert got == [b]
    w.set_recent([b], {}, {b: "x"})                              # nur ein Eintrag: Liste leeren bleibt erreichbar
    assert w.recent_label.isHidden() and not w.clear_btn.isHidden()


def test_header_shows_only_needed_buttons_on_start(app, tmp_path):
    from schwarzwerk import app as appmod
    w = appmod.MainWindow()
    assert w.save_btn.isHidden() and w.open_btn.isHidden() and w.upd_btn.isHidden()
    assert w.help_btn.text() == "Hilfe" and w.windowTitle() == "SchwärzWerk"
    w.pages.setCurrentWidget(w.workspace)
    assert not w.save_btn.isHidden() and not w.upd_btn.isHidden()
    w.pages.setCurrentWidget(w.welcome)
    assert w.save_btn.isHidden()
    w._force_close = True
    w.close()


def test_resume_from_start_page_does_not_ask(win, monkeypatch):
    from schwarzwerk import app as appmod, session
    path = win.path
    win.set_term("Max Mustermann", False) if "Max Mustermann" in win.findings else None
    win.remember_state()
    assert session.load_auto(path)
    checked = dict(win.checked)
    win.dirty = False
    monkeypatch.setattr(appmod, "yes_no", lambda *a, **k: True)
    win.go_home()
    monkeypatch.setattr(appmod, "yes_no", lambda *a, **k: pytest.fail("unnötige Rückfrage"))
    win.resume_recent(path)
    import time
    from PySide6.QtWidgets import QApplication
    end = time.time() + 40
    while (win.doc is None or win.worker.isRunning()) and time.time() < end:
        QApplication.processEvents()
    assert win.doc is not None and win.checked == checked


def test_technical_names_unchanged():
    """Der Updater älterer Versionen sucht genau diese Namen; gemerkte Stände liegen im alten Ordner."""
    from schwarzwerk import session, updater
    assert updater.ASSET == "SchwarzWerk-Hotfix.zip" and updater.REPO == "irondrax/SchwarzWerk"
    assert "SchwarzWerk" in str(session.__file__) or "SchwarzWerk" in session.__doc__


# ------------------------------------------------------------------ 0.8.7 Update-Fenster
def _wait(cond, sec=10):
    import time
    end = time.time() + sec
    while not cond() and time.time() < end:
        QApplication.processEvents()
        time.sleep(0.01)
    assert cond()


def _update_dialog(monkeypatch, check, install=None, frozen=True):
    from schwarzwerk import app as appmod
    monkeypatch.setattr(appmod.updater, "check", check)
    monkeypatch.setattr(appmod.updater, "is_frozen", lambda: frozen)
    if install:
        monkeypatch.setattr(appmod.updater, "download_and_install", install)
    return appmod.UpdateDialog()


def _info(**k):
    from schwarzwerk.updater import UpdateInfo
    return UpdateInfo("9.9.9", "- **Neu:** etwas", "z", "s", **k)


def test_update_dialog_asks_before_going_online(app, monkeypatch):
    d = _update_dialog(monkeypatch, lambda: pytest.fail("ohne Klick keine Verbindung"))
    assert d.state == "start" and not d._old


def test_update_dialog_whole_flow(app, monkeypatch):
    def install(info, status):
        status("download", 0.5, "40 KB von 80 KB")
        status("verify", None, "")
    d = _update_dialog(monkeypatch, _info, install)
    restarted = []
    d.restartRequested.connect(lambda: restarted.append(1))
    d.yes.click()
    _wait(lambda: d.state == "found")
    assert "9.9.9" in d.title.text() and "etwas" in d.notes.toPlainText() and not d.notes.isHidden()
    d.yes.click()
    _wait(lambda: d.state == "done")
    assert not restarted
    d.yes.click()
    assert restarted == [1]


def test_update_dialog_current_manual_error(app, monkeypatch):
    d = _update_dialog(monkeypatch, lambda: None)
    d.search()
    _wait(lambda: d.state == "current")
    d = _update_dialog(monkeypatch, lambda: _info(manual=True))
    d.search()
    _wait(lambda: d.state == "manual")

    def offline():
        import urllib.error
        raise urllib.error.URLError("getaddrinfo failed")
    d = _update_dialog(monkeypatch, offline)
    d.search()
    _wait(lambda: d.state == "error")
    assert "Internetverbindung" in d.text.text() and "getaddrinfo" not in d.text.text()


def test_update_dialog_cancel(app, monkeypatch):
    import threading
    go = threading.Event()

    def slow():
        go.wait(5)
        return _info()
    d = _update_dialog(monkeypatch, slow)
    d.search()
    d.reject()                                    # Suche abgebrochen: Ergebnis kommt nicht mehr an
    go.set()
    _wait(lambda: not d.busy())
    QApplication.processEvents()
    assert d.state == "search"

    begun = threading.Event()

    def install(info, status):
        begun.set()
        while status("download", 0.1, "x"):
            begun.wait(0.01)
        raise RuntimeError("Update abgebrochen.")
    d = _update_dialog(monkeypatch, _info, install)
    d.open()
    d.search()
    _wait(lambda: d.state == "found")
    d.install()
    _wait(begun.is_set)
    d.reject()
    assert d.isVisible() and not d.no.isEnabled()  # erst sauber beenden …
    _wait(lambda: not d.isVisible())               # … dann ohne Fehlermeldung schließen
    assert d.state == "install"
    _wait(lambda: not d.busy())


def test_release_notes_from_changelog():
    import importlib.util
    from pathlib import Path
    from schwarzwerk import __version__
    root = Path(__file__).resolve().parents[1]
    spec = importlib.util.spec_from_file_location("release_notes", root / "tools" / "release_notes.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    text = m.section((root / "CHANGELOG.md").read_text(encoding="utf-8"), __version__)
    assert text and "## " not in text


# ------------------------------------------------------------------ 0.8.8
def _limit(w):
    """Ohne Schriften (Windows ohne Bildschirm) sind Texte viel breiter: dort zählt nur die nötige Breite. Mit echten
    Schriften misst tools/check_width.py."""
    fm = w.save_btn.fontMetrics()
    real = fm.horizontalAdvance("iiii") < fm.horizontalAdvance("WWWW")      # Platzhalter sind alle gleich breit
    return 1280 if real else max(1280, w.minimumSizeHint().width())


def test_workspace_fits_small_screen(win):
    """1920 Pixel bei 150 % sind nur 1280: Arbeitsansicht samt langem Dateinamen muss hineinpassen."""
    win.file_label.setText("Ein wirklich sehr langer Dateiname " * 6 + ".pdf")
    win.pages.setCurrentWidget(win.workspace)
    win.show()
    win.resize(1280, 700)
    QApplication.processEvents()
    assert win.width() <= _limit(win)
    optional = win.view_bar.optional
    win.resize(win.minimumSizeHint().width(), 700)
    QApplication.processEvents()
    assert all(w.isHidden() for w in optional)        # wenig Platz: Verzichtbares weicht …
    win.resize(4000, 700)
    QApplication.processEvents()
    assert not any(w.isHidden() for w in optional)    # … und kommt wieder


def test_window_grows_only_as_needed_when_opening(app, tmp_path, monkeypatch):
    from schwarzwerk import app as appmod
    d = fitz.open()
    d.new_page()
    d.new_page().insert_text((50, 72), TEXT, fontsize=11)
    path = tmp_path / ("Ein wirklich sehr langer Dateiname " * 3 + ".pdf")
    d.save(path)
    w = appmod.MainWindow()
    w.opts["recent"] = False
    w.resize(900, 600)
    w.show()
    QApplication.processEvents()
    w.load(str(path))
    _wait(lambda: w.doc is not None and not w.worker.isRunning(), 40)
    _wait(lambda: w._width_before == 0)
    assert w.width() <= _limit(w)
    w._force_close = True
    w.close()


def test_window_is_moved_back_on_screen(win):
    win.show()
    area = win.screen().availableGeometry()
    win.resize(min(700, area.width()), 500)
    win.move(area.right() - 200, 40)
    win._keep_on_screen()
    assert win.frameGeometry().left() == max(area.left(), area.right() + 1 - win.frameGeometry().width())


def test_start_over_ignores_remembered_state_but_keeps_it(win, monkeypatch):
    from schwarzwerk import app as appmod, session
    path = win.path
    win._mutate(lambda: win.term_colors.update({next(iter(win.findings)): "#123456"}))
    win.remember_state()
    monkeypatch.setattr(appmod, "yes_no", lambda *a, **k: pytest.fail("unnötige Rückfrage"))
    win.welcome.card.set_file(path, "x")
    win.welcome.card.fresh_btn.click()
    _wait(lambda: win.doc is not None and not win.worker.isRunning(), 40)
    assert not win.term_colors and session.load_auto(path)["state"]["term_colors"]


def test_exit_during_abandoned_update_check(tmp_path):
    """Regression: Qt brach mit „QThread: Destroyed while thread is still running“ ab."""
    import os
    import subprocess
    import sys
    from pathlib import Path
    code = """
import sys, time
from PySide6.QtCore import QTimer
from schwarzwerk import app as A, updater
updater.check = lambda: time.sleep(30)
class W(A.MainWindow):
    def show(self):
        super().show(); self.check_updates(); self._udlg.search()
        QTimer.singleShot(200, self._udlg.reject); QTimer.singleShot(400, self.close)
A.MainWindow = W
sys.argv = ["x"]
A.main()
"""
    root = str(Path(__file__).resolve().parents[1])
    env = {**os.environ, "QT_QPA_PLATFORM": "offscreen", "LOCALAPPDATA": str(tmp_path), "PYTHONPATH": root}
    r = subprocess.run([sys.executable, "-c", code], cwd=root, env=env, capture_output=True, timeout=25)
    assert r.returncode == 0, r.stderr.decode("utf-8", "replace")[-500:]
