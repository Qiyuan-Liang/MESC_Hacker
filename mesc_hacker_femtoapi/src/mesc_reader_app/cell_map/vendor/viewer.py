from __future__ import annotations

import math

from PySide6 import QtCore, QtGui, QtWidgets
import pyqtgraph as pg

from .luts import hex_to_rgb
from .models import CellRegistration, Project


class DraggableScatterPlotItem(pg.ScatterPlotItem):
    marker_clicked = QtCore.Signal(str)
    marker_dragged = QtCore.Signal(str, float, float)

    def __init__(self) -> None:
        super().__init__(pxMode=True)
        self.setAcceptedMouseButtons(QtCore.Qt.MouseButton.NoButton)
        self._drag_cell_id: str | None = None
        self._drag_started = False

    def mousePressEvent(self, event) -> None:
        points = self.pointsAt(event.pos())
        if points and event.button() == QtCore.Qt.MouseButton.LeftButton:
            self._drag_cell_id = str(points[0].data())
            self._drag_started = False
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:
        if self._drag_cell_id:
            pos = event.pos()
            self._drag_started = True
            self.marker_dragged.emit(self._drag_cell_id, float(pos.x()), float(pos.y()))
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        if self._drag_cell_id:
            cell_id = self._drag_cell_id
            self._drag_cell_id = None
            if not self._drag_started:
                self.marker_clicked.emit(cell_id)
            event.accept()
            return
        super().mouseReleaseEvent(event)


class StackViewer(QtWidgets.QWidget):
    image_clicked = QtCore.Signal(float, float)
    image_right_clicked = QtCore.Signal(float, float)
    image_double_clicked = QtCore.Signal(float, float)
    image_left_pressed = QtCore.Signal(float, float)
    image_left_dragged = QtCore.Signal(float, float)
    image_left_released = QtCore.Signal(float, float)
    marker_clicked = QtCore.Signal(str)
    marker_dragged = QtCore.Signal(str, float, float)

    def __init__(self, parent: QtWidgets.QWidget | None = None) -> None:
        super().__init__(parent)
        pg.setConfigOptions(imageAxisOrder="row-major", antialias=True)

        self.graphics = pg.GraphicsLayoutWidget()
        self.graphics.setBackground("#f6f7f9")
        self.view = self.graphics.addViewBox(lockAspect=True, invertY=True)
        self.view.setDefaultPadding(0)
        self.view.setBackgroundColor("#f6f7f9")
        self.view.setMenuEnabled(False)
        self.image_item = pg.ImageItem(axisOrder="row-major")
        self.marker_item = DraggableScatterPlotItem()
        self.marker_item.setZValue(10)
        self.marker_item.marker_clicked.connect(self._on_marker_click)
        self.marker_item.marker_dragged.connect(self._on_marker_dragged)
        self._ignore_next_scene_click = False
        self._dragging_cell = False
        self.view.addItem(self.image_item)
        self.view.addItem(self.marker_item)
        self.graphics.scene().sigMouseClicked.connect(self._on_scene_click)
        self.graphics.scene().installEventFilter(self)

        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.graphics)

    def set_image(self, image) -> None:
        self.image_item.setImage(image, autoLevels=False)
        self.image_item.setRect(QtCore.QRectF(0, 0, image.shape[1], image.shape[0]))

    def fit_image(self) -> None:
        self.view.autoRange(padding=0)

    def zoom_in(self) -> None:
        self.view.scaleBy((0.8, 0.8))

    def zoom_out(self) -> None:
        self.view.scaleBy((1.25, 1.25))

    def set_markers(self, project: Project, z_index: int, selected_cell_id: str | None = None) -> None:
        groups = {group.group_id: group for group in project.groups if group.visible}
        spots = []
        for cell in project.cells:
            group = groups.get(cell.group_id)
            if group is None:
                continue
            alpha = max(25, min(255, int(group.opacity * 255)))
            dot_color = QtGui.QColor(*hex_to_rgb(group.color), alpha)
            if cell.z_index == z_index:
                triangle_symbol = None
            elif cell.z_index < z_index:
                triangle_symbol = "t1"
            else:
                triangle_symbol = "t"
            selected = cell.cell_id == selected_cell_id
            spots.append(
                {
                    "pos": (cell.x_px, cell.y_px),
                    "size": group.marker_size,
                    "pen": pg.mkPen(
                        QtGui.QColor("#ffffff") if selected else dot_color,
                        width=group.line_width,
                    ),
                    "brush": None,
                    "data": cell.cell_id,
                    "symbol": "o",
                }
            )
            if triangle_symbol is not None:
                triangle_color = QtGui.QColor(255, 64, 64, max(55, int(alpha * 0.72)))
                spots.append(
                    {
                        "pos": (cell.x_px, cell.y_px),
                        "size": max(5, int(group.marker_size * 0.7)),
                        "pen": pg.mkPen(triangle_color, width=1.2),
                        "brush": pg.mkBrush(triangle_color),
                        "data": cell.cell_id,
                        "symbol": triangle_symbol,
                    }
                )
        self.marker_item.setData(spots)

    def selected_marker_ids(self) -> set[str]:
        selected: set[str] = set()
        for point in self.marker_item.points():
            if point.isSelected():
                selected.add(str(point.data()))
        return selected

    def _on_scene_click(self, event) -> None:
        if self._ignore_next_scene_click:
            self._ignore_next_scene_click = False
            return
        if event.button() not in {QtCore.Qt.MouseButton.LeftButton, QtCore.Qt.MouseButton.RightButton}:
            return
        scene_pos = event.scenePos()
        if not self.view.sceneBoundingRect().contains(scene_pos):
            return
        point = self.view.mapSceneToView(scene_pos)
        if event.button() == QtCore.Qt.MouseButton.RightButton:
            self.image_right_clicked.emit(float(point.x()), float(point.y()))
        else:
            self.image_clicked.emit(float(point.x()), float(point.y()))

    def _on_marker_click(self, cell_id: str) -> None:
        self._ignore_next_scene_click = True
        if cell_id:
            self.marker_clicked.emit(str(cell_id))

    def _on_marker_dragged(self, cell_id: str, x: float, y: float) -> None:
        self._ignore_next_scene_click = True
        self.marker_dragged.emit(cell_id, x, y)

    def set_dragging_cell(self, dragging: bool) -> None:
        self._dragging_cell = dragging

    def view_distance_in_pixels(self, x1: float, y1: float, x2: float, y2: float) -> float:
        first = self.view.mapViewToScene(QtCore.QPointF(x1, y1))
        second = self.view.mapViewToScene(QtCore.QPointF(x2, y2))
        return math.hypot(second.x() - first.x(), second.y() - first.y())

    def eventFilter(self, watched, event) -> bool:
        event_type = event.type()
        if event_type not in {
            QtCore.QEvent.Type.GraphicsSceneMousePress,
            QtCore.QEvent.Type.GraphicsSceneMouseMove,
            QtCore.QEvent.Type.GraphicsSceneMouseRelease,
            QtCore.QEvent.Type.GraphicsSceneMouseDoubleClick,
        }:
            return super().eventFilter(watched, event)
        if not hasattr(event, "scenePos") or not self.view.sceneBoundingRect().contains(event.scenePos()):
            return super().eventFilter(watched, event)
        point = self.view.mapSceneToView(event.scenePos())
        if event_type == QtCore.QEvent.Type.GraphicsSceneMouseDoubleClick and event.button() == QtCore.Qt.MouseButton.LeftButton:
            self.image_double_clicked.emit(float(point.x()), float(point.y()))
            event.accept()
            return True
        if event_type == QtCore.QEvent.Type.GraphicsSceneMousePress and event.button() == QtCore.Qt.MouseButton.LeftButton:
            self.image_left_pressed.emit(float(point.x()), float(point.y()))
            if self._dragging_cell:
                event.accept()
                return True
        elif event_type == QtCore.QEvent.Type.GraphicsSceneMouseMove and event.buttons() & QtCore.Qt.MouseButton.LeftButton:
            self.image_left_dragged.emit(float(point.x()), float(point.y()))
            if self._dragging_cell:
                event.accept()
                return True
        elif event_type == QtCore.QEvent.Type.GraphicsSceneMouseRelease and event.button() == QtCore.Qt.MouseButton.LeftButton:
            was_dragging_cell = self._dragging_cell
            self.image_left_released.emit(float(point.x()), float(point.y()))
            if was_dragging_cell:
                event.accept()
                return True
        return super().eventFilter(watched, event)


def cell_marker_tooltip(cell: CellRegistration) -> str:
    label = f" {cell.label}" if cell.label else ""
    return f"{cell.cell_id}{label}: x={cell.x_px:.1f}, y={cell.y_px:.1f}, z={cell.z_index}"
