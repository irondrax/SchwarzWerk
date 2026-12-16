"""Seitenansicht: zeigt das Dokument so, wie es wirklich aussieht, mit Schwärzungs-Overlays."""
from __future__ import annotations

import pymupdf as fitz
from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QBrush, QColor, QImage, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QGraphicsRectItem, QGraphicsScene, QGraphicsView

from . import theme
from .pdf import open_doc

DPI = 110
MAX_DPI = 300
SCALE = DPI / 72.0
GAP = 24
KIND_BOX, KIND_AREA = 1, 2
HANDLE = 10  # Pixel (Bildschirm) für Ziehpunkt unten rechts


class PageView(QGraphicsView):
    boxClicked = Signal(str)                  # Begriff an-/abwählen
    boxContext = Signal(str, object)          # Begriff, globale Position (Kontextmenü)
    boxHovered = Signal(str)                  # "" = nichts
    areaAdded = Signal(int, object)           # Seite, fitz.Rect
    areaChanged = Signal(int, int, object)    # Index, Seite, fitz.Rect
    areaRemoved = Signal(int)                 # Index
    pageChanged = Signal(int, int)            # aktuelle Seite (0-basiert), Anzahl
    zoomChanged = Signal(int)                 # Prozent
    areaModeExited = Signal()
    pageRendered = Signal(int, object)        # Seite, QPixmap (für die Miniaturen)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setScene(QGraphicsScene(self))
        self.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        self.setDragMode(QGraphicsView.ScrollHandDrag)
        self.setTransformationAnchor(QGraphicsView.AnchorUnderMouse)
        self.setFrameShape(QGraphicsView.NoFrame)
        self.viewport().setMouseTracking(True)
        self.offsets: list[float] = []
        self.page_pixmaps: list[QPixmap] = []
        self._box_items: list[QGraphicsRectItem] = []
        self._area_items: list[QGraphicsRectItem] = []
        self._geom_key: tuple = ()
        self.areas: list[tuple[int, fitz.Rect]] = []
        self.redacted_view = True
        self.area_mode = False
        self.highlight = ""
        self._hover = ""
        self._drag_start: QPointF | None = None
        self._rubber: QGraphicsRectItem | None = None
        self._edit: tuple | None = None  # (index, "move"/"resize", start_scene_pos, start_rect)
        self._zoom = 1.0
        self._path: str | None = None
        self._doc = None
        self._items: list = []
        self._rendered: list[float] = []
        self._sizes: list[tuple[float, float]] = []
        self._bg_next = 0
        self._bg_timer = QTimer(self)
        self._bg_timer.timeout.connect(self._render_background)
        self._sharp_timer = QTimer(self)
        self._sharp_timer.setSingleShot(True)
        self._sharp_timer.timeout.connect(self._refresh_sharp)
        self._page = -1
        self.verticalScrollBar().valueChanged.connect(self._emit_page)
        self.verticalScrollBar().valueChanged.connect(self._schedule_sharp)
        self.apply_theme()

    def apply_theme(self):
        self.setBackgroundBrush(QColor(theme.colors()["canvas"]))

    # ---------- Dokument ----------
    def clear_document(self):
        self._bg_timer.stop()
        self.scene().clear()
        if self._doc is not None:  # Dokument der Ansicht schließen (gibt die Datei frei)
            self._doc.close()
            self._doc = None
        self._path = None
        self._items, self._rendered, self._sizes = [], [], []
        self.offsets, self.page_pixmaps, self.areas = [], [], []
        self._box_items, self._area_items, self._geom_key = [], [], ()
        self._page = -1

    def _render(self, pno: int, dpi: float) -> QPixmap:
        """Eine Seite rendern – das Dokument bleibt dafür offen (kein erneutes Öffnen/Umwandeln je Seite)."""
        pix = self._doc[pno].get_pixmap(dpi=dpi, alpha=False)
        img = QImage(pix.samples, pix.width, pix.height, pix.stride, QImage.Format_RGB888).copy()
        return QPixmap.fromImage(img)

    def target_dpi(self) -> float:
        """Renderauflösung, die dem Zoom und dem Bildschirm entspricht: Schrift bleibt beim Zoomen scharf."""
        dpr = self.devicePixelRatioF() if hasattr(self, "devicePixelRatioF") else 1.0
        return max(DPI, min(MAX_DPI, DPI * self._zoom * dpr))

    def load(self, path: str) -> int:
        """Seiten sofort als Platzhalter anlegen; sichtbare Seiten gleich rendern, die übrigen nach und nach.
        So ist auch ein Dokument mit vielen Seiten sofort bedienbar."""
        self.clear_document()
        self._doc = open_doc(path, in_memory=True)  # Original nicht sperren (Windows)
        self._path = path
        y = 0.0
        for i, page in enumerate(self._doc):
            w, h = page.rect.width * SCALE, page.rect.height * SCALE
            self._sizes.append((w, h))
            shadow = self.scene().addRect(QRectF(2, y + 3, w, h), QPen(Qt.NoPen), QBrush(QColor(0, 0, 0, 45)))
            shadow.setZValue(-1)
            paper = self.scene().addRect(QRectF(0, y, w, h), QPen(Qt.NoPen), QBrush(QColor("white")))
            paper.setZValue(-0.5)
            item = self.scene().addPixmap(QPixmap())
            item.setPos(0, y)
            self._items.append(item)
            self._rendered.append(0)        # 0 = noch nicht gerendert
            self.page_pixmaps.append(None)
            self.offsets.append(y)
            y += h + GAP
        self.setSceneRect(self.scene().itemsBoundingRect().adjusted(-GAP, -GAP, GAP, GAP))
        for i in range(min(2, len(self._items))):  # erste Seiten sofort
            self._render_into(i, DPI)
        self.fit_width()
        QTimer.singleShot(0, self.fit_width)
        QTimer.singleShot(0, self._emit_page)
        QTimer.singleShot(0, self._schedule_sharp)
        self._bg_next = 0
        self._bg_timer.start(0)
        return len(self.offsets)

    def _render_into(self, i: int, dpi: float):
        pm = self._render(i, dpi)
        self._items[i].setPixmap(pm)
        self._items[i].setScale(DPI / dpi)
        self._rendered[i] = dpi
        if self.page_pixmaps[i] is None:
            self.page_pixmaps[i] = pm
            self.pageRendered.emit(i, pm)

    def _render_background(self):
        """Eine noch fehlende Seite pro Durchlauf rendern (Fenster bleibt bedienbar)."""
        if self._doc is None:
            self._bg_timer.stop()
            return
        while self._bg_next < len(self._items) and self._rendered[self._bg_next]:
            self._bg_next += 1
        if self._bg_next >= len(self._items):
            self._bg_timer.stop()
            return
        self._render_into(self._bg_next, DPI)

    def all_rendered(self) -> bool:
        return bool(self._items) and all(self._rendered)

    def _schedule_sharp(self, *_):
        """Nach kurzer Pause (Zoomen/Scrollen beendet) die sichtbaren Seiten in passender Auflösung rendern."""
        self._sharp_timer.start(120)

    def _refresh_sharp(self):
        if not self._items or self._doc is None:
            return
        target = round(self.target_dpi())
        top = self.mapToScene(self.viewport().rect().topLeft()).y() - GAP
        bottom = self.mapToScene(self.viewport().rect().bottomLeft()).y() + GAP
        for i in range(len(self._items)):
            top_i = self.offsets[i]
            h = self._sizes[i][1]
            if top_i + h < top or top_i > bottom or abs(self._rendered[i] - target) < 2:
                continue
            self._render_into(i, target)

    # ---------- Overlays ----------
    def _scene_rect(self, page: int, r: fitz.Rect) -> QRectF:
        return QRectF(r.x0 * SCALE, self.offsets[page] + r.y0 * SCALE, r.width * SCALE, r.height * SCALE)

    def _to_pdf(self, page: int, r: QRectF) -> fitz.Rect:
        top = self.offsets[page]
        return fitz.Rect(r.left() / SCALE, (r.top() - top) / SCALE, r.right() / SCALE, (r.bottom() - top) / SCALE)

    def set_overlays(self, boxes: list[tuple], areas: list[tuple[int, fitz.Rect]], area_color: str = "#000000"):
        """boxes: (Box, aktiv, Gruppenfarbe). Aktiv = schwarz, inaktiv = gestrichelt (wird nicht geschwärzt).
        Rechtecke werden nur neu angelegt, wenn sich die Fundstellen ändern – sonst nur umgefärbt
        (wichtig für flüssiges Hervorheben beim Überfahren mit der Maus)."""
        boxes = [b for b in boxes if b[0].page < len(self.offsets)]
        key = tuple((b.page, b.term, tuple(b.rect)) for b, _a, _c in boxes)
        if key != self._geom_key:
            for it in self._box_items:
                self.scene().removeItem(it)
            self._box_items = []
            for box, _a, _c in boxes:
                it = self.scene().addRect(self._scene_rect(box.page, box.rect))
                it.setData(0, KIND_BOX)
                it.setData(1, box.term)
                it.setCursor(Qt.PointingHandCursor)
                it.setZValue(2)
                self._box_items.append(it)
            self._geom_key = key
        for it, (box, active, color) in zip(self._box_items, boxes):
            self._style_box(it, box.term, active, color)
        self._set_areas(areas, area_color)

    def _style_box(self, it, term: str, active: bool, color: str):
        hl = bool(self.highlight) and term == self.highlight
        col = QColor(color)
        if active and self.redacted_view:  # deckend in der Schwärzungsfarbe
            it.setBrush(QBrush(col))
            it.setPen(QPen(QColor("white") if hl else col, 2 if hl else 1))
        elif active:
            fill = QColor(col)
            fill.setAlpha(110 if hl else 55)
            it.setBrush(QBrush(fill))
            it.setPen(QPen(col, 2 if hl else 1.2))
        else:
            if hl:
                fill = QColor(col)
                fill.setAlpha(40)
                it.setBrush(QBrush(fill))
            else:
                it.setBrush(Qt.NoBrush)
            it.setPen(QPen(col, 2 if hl else 1.2, Qt.DashLine))
        it.setToolTip(f"{term}\nKlick: {'nicht ' if active else ''}schwärzen · Rechtsklick: Optionen")

    def _set_areas(self, areas, area_color: str = "#000000"):
        for it in self._area_items:
            self.scene().removeItem(it)
        self._area_items = []
        self.areas = list(areas)
        for i, (page, rect) in enumerate(self.areas):
            if page >= len(self.offsets):
                continue
            it = self.scene().addRect(self._scene_rect(page, rect))
            ac = QColor(area_color)
            if not self.redacted_view:
                ac.setAlpha(70)
            it.setBrush(QBrush(ac))
            it.setPen(QPen(QColor(theme.ACCENT), 1.5, Qt.DashLine))
            it.setData(0, KIND_AREA)
            it.setData(1, i)
            it.setToolTip("Geschwärzter Bereich\nZiehen: verschieben · Ecke unten rechts: Größe · "
                          "Rechtsklick: entfernen")
            it.setCursor(Qt.SizeAllCursor)
            it.setZValue(3)
            self._area_items.append(it)
            hr = self._scene_rect(page, rect)
            h = self.scene().addRect(QRectF(hr.right() - 4, hr.bottom() - 4, 8, 8),
                                     QPen(QColor("white")), QBrush(QColor(theme.ACCENT)))
            h.setZValue(4)
            h.setData(0, KIND_AREA)
            h.setData(1, i)
            h.setCursor(Qt.SizeFDiagCursor)
            self._area_items.append(h)

    def scroll_to(self, page: int, rect: fitz.Rect | None = None):
        if page >= len(self.offsets):
            return
        if rect is None:
            self.verticalScrollBar().setValue(int(self.mapFromScene(QPointF(0, self.offsets[page] - 10)).y()
                                                  + self.verticalScrollBar().value()))
        else:
            self.centerOn(self._scene_rect(page, rect).center())

    def _emit_page(self, *_):
        if not self.offsets:
            return
        cy = self.mapToScene(self.viewport().rect().center()).y()
        p = self._page_at(cy)
        if p != self._page:
            self._page = p
            self.pageChanged.emit(p, len(self.offsets))

    # ---------- Zoom ----------
    def set_zoom(self, f: float):
        f = max(0.2, min(f, 5.0))
        self.resetTransform()
        self.scale(f, f)
        self._zoom = f
        self._schedule_sharp()
        self.zoomChanged.emit(round(f * 100 * SCALE * 72 / 96))  # % relativ zu 100 % Bildschirmgröße

    def zoom_percent_to_factor(self, pct: int) -> float:
        return pct / (100 * SCALE * 72 / 96)

    def zoom(self, f: float):
        self.set_zoom(self._zoom * f)

    def fit_width(self):
        if not self.offsets:
            return
        w = self.sceneRect().width()
        if w > 0:
            self.set_zoom(min((self.viewport().width() - 12) / w, 2.0))
        self.centerOn(self.sceneRect().center().x(), self.mapToScene(self.viewport().rect().center()).y())

    def fit_page(self):
        """Ganze aktuelle Seite im Fenster zeigen."""
        if not self.offsets or not self._items:
            return
        page = max(0, self._page)
        w, h = self._sizes[page]
        vw, vh = self.viewport().width() - 12, self.viewport().height() - 12
        if w > 0 and h > 0:
            self.set_zoom(min(vw / w, vh / h))
        self.centerOn(w / 2, self.offsets[page] + h / 2)

    def wheelEvent(self, e):
        if e.modifiers() & Qt.ControlModifier:
            self.zoom(1.12 if e.angleDelta().y() > 0 else 1 / 1.12)
        else:
            super().wheelEvent(e)

    # ---------- Maus ----------
    def set_area_mode(self, on: bool):
        self.area_mode = on
        self.setDragMode(QGraphicsView.NoDrag if on else QGraphicsView.ScrollHandDrag)
        self.viewport().setCursor(Qt.CrossCursor if on else Qt.OpenHandCursor)

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_Escape and self.area_mode:
            self.areaModeExited.emit()
            return
        super().keyPressEvent(e)

    def _item_at(self, pos):
        for it in self.items(pos):
            if it.data(0) in (KIND_BOX, KIND_AREA):
                return it
        return None

    def _page_at(self, y: float) -> int:
        for i in range(len(self.offsets) - 1, -1, -1):
            if y >= self.offsets[i]:
                return i
        return 0

    def mousePressEvent(self, e):
        pos = e.position().toPoint()
        it = self._item_at(pos)
        if it is not None and it.data(0) == KIND_AREA:
            idx = int(it.data(1))
            if e.button() == Qt.RightButton:
                self.areaRemoved.emit(idx)
                return
            if e.button() == Qt.LeftButton and idx < len(self.areas):
                page, rect = self.areas[idx]
                sr = self._scene_rect(page, rect)
                sp = self.mapToScene(pos)
                corner = self.mapFromScene(sr.bottomRight())
                mode = "resize" if (abs(corner.x() - pos.x()) <= HANDLE and abs(corner.y() - pos.y()) <= HANDLE) \
                    else "move"
                self._edit = (idx, mode, sp, sr, it)
                return
        if self.area_mode and e.button() == Qt.LeftButton and self.offsets:
            self._drag_start = self.mapToScene(pos)
            self._rubber = self.scene().addRect(QRectF(self._drag_start, self._drag_start),
                                                QPen(QColor(theme.ACCENT), 1.5, Qt.DashLine),
                                                QBrush(QColor(0, 0, 0, 140)))
            self._rubber.setZValue(5)
            return
        if it is not None and it.data(0) == KIND_BOX:
            if e.button() == Qt.LeftButton:
                self.boxClicked.emit(str(it.data(1)))
                return
            if e.button() == Qt.RightButton:
                self.boxContext.emit(str(it.data(1)), e.globalPosition().toPoint())
                return
        super().mousePressEvent(e)

    def mouseMoveEvent(self, e):
        pos = e.position().toPoint()
        if self._edit is not None:
            idx, mode, start, sr, item = self._edit
            d = self.mapToScene(pos) - start
            r = QRectF(sr.translated(d)) if mode == "move" else \
                QRectF(sr.topLeft(), sr.bottomRight() + d).normalized()
            item.setRect(r)
            return
        if self._rubber is not None:
            self._rubber.setRect(QRectF(self._drag_start, self.mapToScene(pos)).normalized())
            return
        it = self._item_at(pos)
        term = str(it.data(1)) if it is not None and it.data(0) == KIND_BOX else ""
        if term != self._hover:
            self._hover = term
            self.boxHovered.emit(term)
        super().mouseMoveEvent(e)

    def mouseReleaseEvent(self, e):
        if self._edit is not None:
            idx, _mode, _s, _sr, item = self._edit
            self._edit = None
            r = item.rect()
            page = self._page_at(r.center().y())
            if r.width() > 3 and r.height() > 3:
                self.areaChanged.emit(idx, page, self._to_pdf(page, r))
            return
        if self._rubber is not None:
            r = self._rubber.rect()
            self.scene().removeItem(self._rubber)
            self._rubber = None
            if r.width() > 4 and r.height() > 4:
                page = self._page_at(r.center().y())
                self.areaAdded.emit(page, self._to_pdf(page, r))
            return
        super().mouseReleaseEvent(e)

    def leaveEvent(self, e):
        if self._hover:
            self._hover = ""
            self.boxHovered.emit("")
        super().leaveEvent(e)
