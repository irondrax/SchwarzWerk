"""Seitenansicht: zeigt das Dokument so, wie es wirklich aussieht, mit Schwärzungs-Overlays."""
from __future__ import annotations

import pymupdf as fitz
from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QBrush, QColor, QImage, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QGraphicsRectItem, QGraphicsScene, QGraphicsView

from .pdf import open_doc

DPI = 110
SCALE = DPI / 72.0
GAP = 18
KIND_BOX, KIND_AREA = 1, 2


class PageView(QGraphicsView):
    boxClicked = Signal(str)            # Begriff an-/abwählen
    areaAdded = Signal(int, object)     # Seite, fitz.Rect
    areaRemoved = Signal(int)           # Index in der Bereichsliste

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setScene(QGraphicsScene(self))
        self.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        self.setBackgroundBrush(QColor("#6b6f76"))
        self.setDragMode(QGraphicsView.ScrollHandDrag)
        self.setTransformationAnchor(QGraphicsView.AnchorUnderMouse)
        self.offsets: list[float] = []   # y-Position jeder Seite in der Szene
        self.overlays: list[QGraphicsRectItem] = []
        self.redacted_view = True
        self.area_mode = False
        self._drag_start: QPointF | None = None
        self._rubber: QGraphicsRectItem | None = None

    # ---------- Dokument ----------
    def clear_document(self):
        self.scene().clear()
        self.offsets, self.overlays = [], []

    def load(self, path: str) -> int:
        self.clear_document()
        y = 0.0
        with open_doc(path) as doc:
            for page in doc:
                pix = page.get_pixmap(dpi=DPI, alpha=False)
                img = QImage(pix.samples, pix.width, pix.height, pix.stride, QImage.Format_RGB888).copy()
                item = self.scene().addPixmap(QPixmap.fromImage(img))
                item.setPos(0, y)
                item.setZValue(0)
                shadow = self.scene().addRect(QRectF(3, y + 3, pix.width, pix.height),
                                              QPen(Qt.NoPen), QBrush(QColor(0, 0, 0, 60)))
                shadow.setZValue(-1)
                self.offsets.append(y)
                y += pix.height + GAP
            n = len(doc)
        self.setSceneRect(self.scene().itemsBoundingRect().adjusted(-GAP, -GAP, GAP, GAP))
        self.fit_width()
        QTimer.singleShot(0, self.fit_width)  # nach dem Layout erneut (Fenstergröße steht dann fest)
        return n

    # ---------- Overlays ----------
    def _scene_rect(self, page: int, r: fitz.Rect) -> QRectF:
        return QRectF(r.x0 * SCALE, self.offsets[page] + r.y0 * SCALE, r.width * SCALE, r.height * SCALE)

    def set_overlays(self, boxes: list[tuple], areas: list[tuple[int, fitz.Rect]]):
        """boxes: (Box, aktiv). Aktiv = schwarz, inaktiv = rot gestrichelt (wird nicht geschwärzt)."""
        for it in self.overlays:
            self.scene().removeItem(it)
        self.overlays = []
        for box, active in boxes:
            if box.page >= len(self.offsets):
                continue
            it = self.scene().addRect(self._scene_rect(box.page, box.rect))
            if active:
                it.setBrush(QBrush(QColor(0, 0, 0, 235 if self.redacted_view else 0)))
                it.setPen(QPen(QColor(0, 0, 0) if self.redacted_view else QColor(220, 0, 0), 1.5))
            else:
                it.setBrush(Qt.NoBrush)
                it.setPen(QPen(QColor(220, 0, 0, 170), 1.2, Qt.DashLine))
            it.setData(0, KIND_BOX)
            it.setData(1, box.term)
            it.setToolTip(f"{box.term}\n(Klicken zum {'Ab' if active else 'An'}wählen)")
            it.setCursor(Qt.PointingHandCursor)
            it.setZValue(2)
            self.overlays.append(it)
        for i, (page, rect) in enumerate(areas):
            if page >= len(self.offsets):
                continue
            it = self.scene().addRect(self._scene_rect(page, rect))
            it.setBrush(QBrush(QColor(0, 0, 0, 235 if self.redacted_view else 60)))
            it.setPen(QPen(QColor(0, 90, 200), 1.5, Qt.DashLine if not self.redacted_view else Qt.SolidLine))
            it.setData(0, KIND_AREA)
            it.setData(1, i)
            it.setToolTip("Manuell geschwärzter Bereich\n(Rechtsklick zum Entfernen)")
            it.setZValue(3)
            self.overlays.append(it)

    def scroll_to(self, page: int, rect: fitz.Rect):
        if page < len(self.offsets):
            self.centerOn(self._scene_rect(page, rect).center())

    # ---------- Zoom ----------
    def zoom(self, f: float):
        self.scale(f, f)

    def fit_width(self):
        if not self.offsets:
            return
        self.resetTransform()
        w = self.sceneRect().width()
        if w > 0:
            f = min((self.viewport().width() - 10) / w, 2.0)
            self.scale(f, f)
        self.centerOn(self.sceneRect().center().x(), 0)

    def wheelEvent(self, e):
        if e.modifiers() & Qt.ControlModifier:
            self.zoom(1.15 if e.angleDelta().y() > 0 else 1 / 1.15)
        else:
            super().wheelEvent(e)

    # ---------- Maus ----------
    def set_area_mode(self, on: bool):
        self.area_mode = on
        self.setDragMode(QGraphicsView.NoDrag if on else QGraphicsView.ScrollHandDrag)
        self.viewport().setCursor(Qt.CrossCursor if on else Qt.OpenHandCursor)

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
        it = self._item_at(e.position().toPoint())
        if e.button() == Qt.RightButton and it is not None and it.data(0) == KIND_AREA:
            self.areaRemoved.emit(int(it.data(1)))
            return
        if self.area_mode and e.button() == Qt.LeftButton and self.offsets:
            self._drag_start = self.mapToScene(e.position().toPoint())
            self._rubber = self.scene().addRect(QRectF(self._drag_start, self._drag_start),
                                                QPen(QColor(0, 90, 200), 1.5, Qt.DashLine),
                                                QBrush(QColor(0, 0, 0, 120)))
            self._rubber.setZValue(4)
            return
        if e.button() == Qt.LeftButton and it is not None and it.data(0) == KIND_BOX:
            self.boxClicked.emit(str(it.data(1)))
            return
        super().mousePressEvent(e)

    def mouseMoveEvent(self, e):
        if self._rubber is not None:
            self._rubber.setRect(QRectF(self._drag_start, self.mapToScene(e.position().toPoint())).normalized())
            return
        super().mouseMoveEvent(e)

    def mouseReleaseEvent(self, e):
        if self._rubber is not None:
            r = self._rubber.rect()
            self.scene().removeItem(self._rubber)
            self._rubber = None
            if r.width() > 4 and r.height() > 4:
                page = self._page_at(r.center().y())
                top = self.offsets[page]
                self.areaAdded.emit(page, fitz.Rect(r.left() / SCALE, (r.top() - top) / SCALE,
                                                    r.right() / SCALE, (r.bottom() - top) / SCALE))
            return
        super().mouseReleaseEvent(e)
