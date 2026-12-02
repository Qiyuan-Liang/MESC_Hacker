from __future__ import annotations

from copy import deepcopy
from dataclasses import asdict
from pathlib import Path
import sys

import numpy as np
import tifffile
from PySide6 import QtCore, QtGui, QtWidgets

from .exporters import export_csv, project_to_dataframe
from .image_stack import ImageStackSource
from .luts import LUTS, composite_rgb, hex_to_rgb, rgb_to_hex
from .models import Project
from .viewer import StackViewer


def default_project_path(image_path: str | Path) -> Path:
    path = Path(image_path)
    name = path.name
    lowered = name.lower()
    for suffix in (".ome.tiff", ".ome.tif", ".tiff", ".tif"):
        if lowered.endswith(suffix):
            name = name[: -len(suffix)]
            break
    return path.with_name(f"{name}_dict.json")


def bundled_asset_path(relative_path: str) -> Path:
    bundle_root = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[2]))
    return bundle_root / relative_path


APP_STYLESHEET = """
    QWidget {
        background: #f5f7fa;
        color: #1f2328;
        selection-background-color: #dbeafe;
        selection-color: #111827;
    }
    QMainWindow { background: #f5f7fa; }
    QMenuBar {
        background: #f8fafc;
        color: #1f2328;
        border-bottom: 1px solid #d9dee7;
    }
    QMenuBar::item {
        background: transparent;
        padding: 3px 8px;
    }
    QMenuBar::item:selected { background: #e8eef6; }
    QMenu {
        background: #ffffff;
        color: #1f2328;
        border: 1px solid #cfd7e3;
    }
    QMenu::item { padding: 4px 24px 4px 20px; }
    QMenu::item:selected { background: #dbeafe; color: #111827; }
    #zPanel { background: #ffffff; border-top: 1px solid #dfe3e8; }
    QDockWidget { titlebar-close-icon: none; titlebar-normal-icon: none; background: #eef2f7; }
    QDockWidget::title { padding: 6px 8px; background: #ffffff; color: #20242a; font-weight: 600; }
    QGroupBox {
        background: #ffffff;
        color: #1f2328;
        border: 1px solid #d8dee8;
        border-radius: 8px;
        margin-top: 14px;
        font-weight: 600;
    }
    QGroupBox::title {
        subcontrol-origin: margin;
        left: 12px;
        padding: 0 5px;
        color: #24292f;
        background: #ffffff;
    }
    QLabel, QCheckBox {
        background: transparent;
        color: #1f2328;
    }
    QPushButton {
        background: #f8fafc;
        color: #1f2328;
        border: 1px solid #c9d2df;
        border-radius: 6px;
        padding: 2px 5px;
    }
    QPushButton:hover { background: #eef2f7; border-color: #b7c3d3; }
    QPushButton:pressed { background: #e2e8f0; }
    QPushButton:checked { background: #2563eb; border-color: #2563eb; color: #ffffff; }
    QPushButton:disabled { background: #edf1f5; color: #6b7280; border-color: #d5dce6; }
    QComboBox, QSpinBox, QDoubleSpinBox, QLineEdit, QTextEdit, QPlainTextEdit {
        border: 1px solid #c9d2df;
        border-radius: 6px;
        padding: 2px 5px;
        background: #ffffff;
        color: #1f2328;
        selection-background-color: #dbeafe;
        selection-color: #111827;
    }
    QComboBox:hover, QSpinBox:hover, QDoubleSpinBox:hover, QLineEdit:hover {
        border-color: #aebacc;
    }
    QComboBox::drop-down {
        border: none;
        width: 20px;
    }
    QAbstractItemView {
        background: #ffffff;
        color: #1f2328;
        border: 1px solid #c9d2df;
        selection-background-color: #dbeafe;
        selection-color: #111827;
    }
    QTableWidget {
        border: 1px solid #dfe3e8;
        border-radius: 6px;
        gridline-color: #edf0f3;
        background: #ffffff;
        alternate-background-color: #f8fafc;
        color: #1f2328;
        selection-background-color: #dbeafe;
        selection-color: #111827;
    }
    QTableCornerButton::section { background: #f3f4f6; border: none; }
    QHeaderView::section {
        background: #f3f4f6;
        color: #24292f;
        border: none;
        border-right: 1px solid #dfe3e8;
        border-bottom: 1px solid #dfe3e8;
        padding: 2px;
        font-weight: 600;
    }
    QScrollArea, QScrollArea > QWidget > QWidget {
        background: #eef2f7;
    }
    QScrollBar:vertical, QScrollBar:horizontal {
        background: #eef2f7;
        border: none;
        margin: 0;
    }
    QScrollBar:vertical { width: 10px; }
    QScrollBar:horizontal { height: 10px; }
    QScrollBar::handle {
        background: #b8c2cf;
        border-radius: 5px;
        min-height: 24px;
        min-width: 24px;
    }
    QScrollBar::handle:hover { background: #9aa8ba; }
    QScrollBar::add-line, QScrollBar::sub-line { width: 0; height: 0; }
    QStatusBar {
        background: #f8fafc;
        color: #1f2328;
        border-top: 1px solid #dfe3e8;
    }
    QToolTip {
        background: #111827;
        color: #ffffff;
        border: 1px solid #374151;
        padding: 3px;
    }
"""


def light_palette() -> QtGui.QPalette:
    palette = QtGui.QPalette()
    colors = {
        QtGui.QPalette.ColorRole.Window: "#f5f7fa",
        QtGui.QPalette.ColorRole.WindowText: "#1f2328",
        QtGui.QPalette.ColorRole.Base: "#ffffff",
        QtGui.QPalette.ColorRole.AlternateBase: "#f8fafc",
        QtGui.QPalette.ColorRole.ToolTipBase: "#111827",
        QtGui.QPalette.ColorRole.ToolTipText: "#ffffff",
        QtGui.QPalette.ColorRole.Text: "#1f2328",
        QtGui.QPalette.ColorRole.Button: "#f8fafc",
        QtGui.QPalette.ColorRole.ButtonText: "#1f2328",
        QtGui.QPalette.ColorRole.BrightText: "#ffffff",
        QtGui.QPalette.ColorRole.Highlight: "#dbeafe",
        QtGui.QPalette.ColorRole.HighlightedText: "#111827",
        QtGui.QPalette.ColorRole.PlaceholderText: "#6b7280",
    }
    for role, color in colors.items():
        palette.setColor(role, QtGui.QColor(color))
    disabled = QtGui.QPalette.ColorGroup.Disabled
    palette.setColor(disabled, QtGui.QPalette.ColorRole.WindowText, QtGui.QColor("#6b7280"))
    palette.setColor(disabled, QtGui.QPalette.ColorRole.Text, QtGui.QColor("#6b7280"))
    palette.setColor(disabled, QtGui.QPalette.ColorRole.ButtonText, QtGui.QColor("#6b7280"))
    palette.setColor(disabled, QtGui.QPalette.ColorRole.Button, QtGui.QColor("#edf1f5"))
    return palette


def apply_app_appearance(app: QtWidgets.QApplication) -> None:
    app.setStyle("Fusion")
    app.setPalette(light_palette())
    app.setStyleSheet(APP_STYLESHEET)


class ChannelState:
    def __init__(self, name: str, color: str, dtype_max: int) -> None:
        self.name = name
        self.color = color
        self.visible = True
        self.opacity = 0.85
        self.low = 0.0
        self.high = float(dtype_max)
        self.dtype_max = float(dtype_max)


class ChannelSettingsDialog(QtWidgets.QDialog):
    def __init__(self, parent: MainWindow, index: int) -> None:
        super().__init__(parent)
        self.window = parent
        self.index = index
        state = parent.channel_states[index]
        self.setWindowTitle(f"{state.name} settings")
        self.setModal(False)
        self.resize(320, 180)

        layout = QtWidgets.QFormLayout(self)

        self.opacity = QtWidgets.QDoubleSpinBox()
        self.opacity.setRange(0.0, 1.0)
        self.opacity.setSingleStep(0.05)
        self.opacity.setValue(state.opacity)
        self.opacity.valueChanged.connect(lambda value: parent.set_channel_opacity(index, value))

        self.low = QtWidgets.QDoubleSpinBox()
        self.high = QtWidgets.QDoubleSpinBox()
        for spin in (self.low, self.high):
            spin.setRange(0.0, state.dtype_max)
            spin.setDecimals(0)
            spin.setSingleStep(100)
        self.low.setValue(state.low)
        self.high.setValue(state.high)
        self.low.valueChanged.connect(lambda value: parent.set_channel_low(index, value))
        self.high.valueChanged.connect(lambda value: parent.set_channel_high(index, value))

        auto = QtWidgets.QPushButton("Auto contrast")
        auto.clicked.connect(lambda: self._auto_contrast())

        layout.addRow("Opacity", self.opacity)
        layout.addRow("Min", self.low)
        layout.addRow("Max", self.high)
        layout.addRow(auto)

    def _auto_contrast(self) -> None:
        self.window.auto_contrast_channel(self.index, rebuild_controls=False)
        state = self.window.channel_states[self.index]
        self.low.setValue(state.low)
        self.high.setValue(state.high)


class GroupSettingsDialog(QtWidgets.QDialog):
    def __init__(self, parent: MainWindow, group_id: str) -> None:
        super().__init__(parent)
        self.window = parent
        self.group_id = group_id
        self._undo_recorded = False
        self.setWindowTitle("Group settings")
        self.setModal(False)
        self.resize(260, 130)

        group = parent.project.group_by_id(group_id)
        layout = QtWidgets.QFormLayout(self)

        self.size = QtWidgets.QSpinBox()
        self.size.setRange(4, 28)
        self.size.setValue(group.marker_size if group else 11)
        self.size.valueChanged.connect(self.apply_settings)

        self.opacity = QtWidgets.QDoubleSpinBox()
        self.opacity.setRange(0.0, 1.0)
        self.opacity.setSingleStep(0.05)
        self.opacity.setDecimals(2)
        self.opacity.setValue(group.opacity if group else 1.0)
        self.opacity.valueChanged.connect(self.apply_settings)

        self.line_width = QtWidgets.QDoubleSpinBox()
        self.line_width.setRange(0.5, 8.0)
        self.line_width.setSingleStep(0.25)
        self.line_width.setDecimals(2)
        self.line_width.setValue(group.line_width if group else 5.0)
        self.line_width.valueChanged.connect(self.apply_settings)

        layout.addRow("Size", self.size)
        layout.addRow("Line width", self.line_width)
        layout.addRow("Opacity", self.opacity)

    def apply_settings(self) -> None:
        group = self.window.project.group_by_id(self.group_id)
        if group is None:
            return
        values = (int(self.size.value()), float(self.line_width.value()), float(self.opacity.value()))
        if values == (group.marker_size, group.line_width, group.opacity):
            return
        if not self._undo_recorded:
            self.window.record_undo("Change group settings")
            self._undo_recorded = True
        group.marker_size, group.line_width, group.opacity = values
        self.window.refresh_markers()


class MainWindow(QtWidgets.QMainWindow):
    GROUP_COLORS = ["#6bb8ff", "#d39aff", "#22f4f4", "#fff08a", "#baacff", "#a7f3ff"]

    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("Cell Map")
        self.resize(760, 535)
        self.setMinimumSize(645, 435)

        self.stack: ImageStackSource | None = None
        self.project = Project.new()
        self.project_path: Path | None = None
        self._saved_project_state: dict | None = None
        self.channel_states: list[ChannelState] = []
        self.current_z = 0
        self.active_channel = 0
        self._updating_tables = False
        self.cell_dialog: QtWidgets.QDialog | None = None
        self.cell_table: QtWidgets.QTableWidget | None = None
        self.cell_count_label: QtWidgets.QLabel | None = None
        self.group_settings_dialog: QtWidgets.QDialog | None = None
        self.selected_cell_id: str | None = None
        self.dragging_cell_id: str | None = None
        self.drag_started = False
        self.drag_press_pos: tuple[float, float] | None = None
        self.drag_undo_recorded = False
        self.suppress_next_click_add = False
        self.ignore_next_click = False
        self.current_rgb_image: np.ndarray | None = None
        self.undo_stack: list[tuple[str, dict, str | None, str | None]] = []

        self.viewer = self.create_viewer()
        self.viewer.image_clicked.connect(self.add_cell_from_click)
        self.viewer.image_right_clicked.connect(self.delete_nearest_cell_at)
        self.viewer.image_double_clicked.connect(self.edit_nearest_cell_notes_at)
        self.viewer.image_left_pressed.connect(self.on_image_left_pressed)
        self.viewer.image_left_dragged.connect(self.on_image_left_dragged)
        self.viewer.image_left_released.connect(self.on_image_left_released)
        self.viewer.marker_clicked.connect(self.on_marker_clicked)
        self.viewer.marker_dragged.connect(self.on_marker_dragged)
        self.setCentralWidget(self._central_view())

        self._build_actions()
        self._build_settings_dock()
        self._apply_style()
        self.statusBar().showMessage("Open a TIFF stack to begin.")

    def closeEvent(self, event: QtGui.QCloseEvent) -> None:
        if self.project.image_path and self.project.to_dict() != self._saved_project_state:
            choice = QtWidgets.QMessageBox.question(
                self,
                "Unsaved Cell Map",
                "This Cell Map has not been saved as JSON, or has changes since it was saved. Save it before closing?",
                QtWidgets.QMessageBox.StandardButton.Save
                | QtWidgets.QMessageBox.StandardButton.Discard
                | QtWidgets.QMessageBox.StandardButton.Cancel,
                QtWidgets.QMessageBox.StandardButton.Save,
            )
            if choice == QtWidgets.QMessageBox.StandardButton.Cancel:
                event.ignore()
                return
            if choice == QtWidgets.QMessageBox.StandardButton.Save:
                try:
                    self.save_project()
                except OSError as exc:
                    QtWidgets.QMessageBox.critical(self, "Could not save project", str(exc))
                    event.ignore()
                    return
        if self.stack:
            self.stack.close()
        super().closeEvent(event)

    def _build_actions(self) -> None:
        file_menu = self.menuBar().addMenu("&File")

        open_image = QtGui.QAction("Open TIFF...", self)
        open_image.triggered.connect(self.choose_image)
        file_menu.addAction(open_image)

        open_project = QtGui.QAction("Open Project...", self)
        open_project.triggered.connect(self.choose_project)
        file_menu.addAction(open_project)

        save_project = QtGui.QAction("Save Project", self)
        save_project.setShortcut(QtGui.QKeySequence.StandardKey.Save)
        save_project.triggered.connect(self.save_project)
        file_menu.addAction(save_project)

        save_project_as = QtGui.QAction("Save Project As...", self)
        save_project_as.triggered.connect(self.save_project_as)
        file_menu.addAction(save_project_as)

        export_action = QtGui.QAction("Export...", self)
        export_action.triggered.connect(self.export_data)
        file_menu.addAction(export_action)

        edit_menu = self.menuBar().addMenu("&Edit")
        undo_edit = QtGui.QAction("Undo Last Edit", self)
        undo_edit.setShortcut(QtGui.QKeySequence.StandardKey.Undo)
        undo_edit.triggered.connect(self.undo_last_edit)
        edit_menu.addAction(undo_edit)

        delete_cell = QtGui.QAction("Delete Selected Cell", self)
        delete_cell.setShortcut(QtGui.QKeySequence(QtCore.Qt.Key.Key_Delete))
        delete_cell.triggered.connect(self.delete_selected_reference_cell)
        edit_menu.addAction(delete_cell)

        delete_cell_backspace = QtGui.QAction("Delete Selected Cell", self)
        delete_cell_backspace.setShortcut(QtGui.QKeySequence(QtCore.Qt.Key.Key_Backspace))
        delete_cell_backspace.triggered.connect(self.delete_selected_reference_cell)
        self.addAction(delete_cell_backspace)

        zoom_in = QtGui.QAction("Zoom In", self)
        zoom_in.setShortcuts([QtGui.QKeySequence("Ctrl++"), QtGui.QKeySequence("Ctrl+=")])
        zoom_in.triggered.connect(self.viewer.zoom_in)
        self.addAction(zoom_in)

        zoom_out = QtGui.QAction("Zoom Out", self)
        zoom_out.setShortcut(QtGui.QKeySequence("Ctrl+-"))
        zoom_out.triggered.connect(self.viewer.zoom_out)
        self.addAction(zoom_out)

        fit_image = QtGui.QAction("Fit Image", self)
        fit_image.setShortcut(QtGui.QKeySequence("Ctrl+0"))
        fit_image.triggered.connect(self.viewer.fit_image)
        self.addAction(fit_image)

    def _central_view(self) -> QtWidgets.QWidget:
        panel = QtWidgets.QWidget()
        layout = QtWidgets.QVBoxLayout(panel)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self.viewer, 1)

        z_panel = QtWidgets.QWidget()
        z_panel.setObjectName("zPanel")
        z_layout = QtWidgets.QHBoxLayout(z_panel)
        z_layout.setContentsMargins(10, 3, 10, 3)
        z_layout.setSpacing(6)
        self.z_label = QtWidgets.QLabel("Z")
        self.z_slider = QtWidgets.QSlider(QtCore.Qt.Orientation.Horizontal)
        self.z_slider.valueChanged.connect(self.set_z)
        self.z_spin = QtWidgets.QSpinBox()
        self.z_spin.setFixedWidth(64)
        self.z_spin.valueChanged.connect(self.set_z)
        zoom_out = QtWidgets.QPushButton("-")
        zoom_out.setFixedWidth(28)
        zoom_out.clicked.connect(self.viewer.zoom_out)
        zoom_in = QtWidgets.QPushButton("+")
        zoom_in.setFixedWidth(28)
        zoom_in.clicked.connect(self.viewer.zoom_in)
        fit = QtWidgets.QPushButton("Fit")
        fit.setFixedWidth(38)
        fit.clicked.connect(self.viewer.fit_image)
        z_layout.addWidget(self.z_label)
        z_layout.addWidget(self.z_slider, 1)
        z_layout.addWidget(self.z_spin)
        z_layout.addWidget(zoom_out)
        z_layout.addWidget(zoom_in)
        z_layout.addWidget(fit)
        layout.addWidget(z_panel)
        return panel

    def _build_settings_dock(self) -> None:
        content = QtWidgets.QWidget()
        layout = QtWidgets.QVBoxLayout(content)
        layout.setContentsMargins(5, 5, 5, 5)
        layout.setSpacing(3)
        layout.addWidget(self._section("Project", self._project_panel()))
        layout.addWidget(self._section("Image", self._image_panel()))
        layout.addWidget(self._section("Cell Map", self._annotation_panel()), 1)

        scroll = QtWidgets.QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QtWidgets.QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setWidget(content)

        dock = QtWidgets.QDockWidget("Settings", self)
        dock.setObjectName("settingsDock")
        dock.setWidget(scroll)
        dock.setAllowedAreas(QtCore.Qt.DockWidgetArea.LeftDockWidgetArea)
        dock.setFeatures(QtWidgets.QDockWidget.DockWidgetFeature.NoDockWidgetFeatures)
        title_bar = QtWidgets.QWidget()
        title_bar.setFixedHeight(0)
        dock.setTitleBarWidget(title_bar)
        dock.setMinimumWidth(292)
        dock.setMaximumWidth(310)
        self.addDockWidget(QtCore.Qt.DockWidgetArea.LeftDockWidgetArea, dock)

    def _section(self, title: str, body: QtWidgets.QWidget) -> QtWidgets.QGroupBox:
        section = QtWidgets.QGroupBox(title)
        layout = QtWidgets.QVBoxLayout(section)
        layout.setContentsMargins(5, 16, 5, 5)
        layout.addWidget(body)
        return section

    def _apply_style(self) -> None:
        self.setStyleSheet(APP_STYLESHEET)

    def _project_panel(self) -> QtWidgets.QWidget:
        panel = QtWidgets.QWidget()
        layout = QtWidgets.QVBoxLayout(panel)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)

        open_tiff = QtWidgets.QPushButton("Open TIFF")
        open_tiff.clicked.connect(self.choose_image)
        open_project = QtWidgets.QPushButton("Open Project")
        open_project.clicked.connect(self.choose_project)
        save_project = QtWidgets.QPushButton("Save Project")
        save_project.clicked.connect(self.save_project)
        export = QtWidgets.QPushButton("Export")
        export.clicked.connect(self.export_data)

        self.stack_label = QtWidgets.QLabel("No stack loaded")
        self.stack_label.setWordWrap(True)

        for button in (open_tiff, open_project, save_project, export):
            button.setMinimumHeight(22)
        row1 = QtWidgets.QHBoxLayout()
        row1.addWidget(open_tiff)
        row1.addWidget(open_project)
        row2 = QtWidgets.QHBoxLayout()
        row2.addWidget(save_project)
        row2.addWidget(export)
        layout.addLayout(row1)
        layout.addLayout(row2)
        layout.addWidget(self.stack_label)
        return panel

    def create_viewer(self):
        return StackViewer()

    def _image_panel(self) -> QtWidgets.QWidget:
        panel = QtWidgets.QWidget()
        layout = QtWidgets.QVBoxLayout(panel)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)

        self.channel_layout = QtWidgets.QVBoxLayout()
        self.channel_layout.setSpacing(4)
        layout.addLayout(self.channel_layout)
        auto_all = QtWidgets.QPushButton("Auto contrast all")
        auto_all.clicked.connect(self.auto_contrast_all_channels)
        layout.addWidget(auto_all)
        return panel

    def _annotation_panel(self) -> QtWidgets.QWidget:
        panel = QtWidgets.QWidget()
        layout = QtWidgets.QVBoxLayout(panel)
        layout.setContentsMargins(0, 0, 0, 0)

        self.active_group_combo = QtWidgets.QComboBox()
        current_row = QtWidgets.QHBoxLayout()
        current_row.addWidget(QtWidgets.QLabel("Current"))
        current_row.addWidget(self.active_group_combo, 1)
        layout.addLayout(current_row)

        self.group_table = QtWidgets.QTableWidget(0, 4)
        self.group_table.setHorizontalHeaderLabels(["Name", "Color", "On", "Export"])
        self.group_table.horizontalHeader().setSectionResizeMode(0, QtWidgets.QHeaderView.ResizeMode.Stretch)
        self.group_table.horizontalHeader().setSectionResizeMode(1, QtWidgets.QHeaderView.ResizeMode.Fixed)
        self.group_table.horizontalHeader().setSectionResizeMode(2, QtWidgets.QHeaderView.ResizeMode.Fixed)
        self.group_table.horizontalHeader().setSectionResizeMode(3, QtWidgets.QHeaderView.ResizeMode.Fixed)
        self.group_table.setColumnWidth(1, 58)
        self.group_table.setColumnWidth(2, 34)
        self.group_table.setColumnWidth(3, 54)
        self.group_table.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.group_table.verticalHeader().setVisible(False)
        self.group_table.verticalHeader().setDefaultSectionSize(24)
        self.group_table.setMaximumHeight(118)
        self.group_table.itemChanged.connect(self.on_group_item_changed)
        self.group_table.cellClicked.connect(self.on_group_clicked)
        self.group_table.cellDoubleClicked.connect(self.on_group_double_clicked)
        layout.addWidget(self.group_table)

        row = QtWidgets.QHBoxLayout()
        add_group = QtWidgets.QPushButton("Add")
        add_group.clicked.connect(self.add_group)
        delete_group = QtWidgets.QPushButton("Delete")
        delete_group.clicked.connect(self.delete_selected_group)
        row.addWidget(add_group)
        row.addWidget(delete_group)
        layout.addLayout(row)

        settings = QtWidgets.QPushButton("Settings")
        settings.clicked.connect(self.show_group_settings)
        layout.addWidget(settings)

        self.cell_count_label = QtWidgets.QLabel("0 cells")
        show_cells = QtWidgets.QPushButton("Show Cells")
        show_cells.clicked.connect(self.show_cell_dialog)
        layout.addWidget(self.cell_count_label)
        layout.addWidget(show_cells)
        return panel

    def choose_image(self) -> None:
        path, _ = QtWidgets.QFileDialog.getOpenFileName(
            self,
            "Open TIFF stack",
            "",
            "TIFF files (*.tif *.tiff *.ome.tif *.ome.tiff);;All files (*)",
        )
        if path:
            self.open_image(Path(path))

    def choose_project(self) -> None:
        path, _ = QtWidgets.QFileDialog.getOpenFileName(self, "Open project", "", "Legacy Cell Map (*.json);;All files (*)")
        if path:
            self.load_project(Path(path))

    def open_image(self, path: Path) -> None:
        new_stack = ImageStackSource(path)
        if self.stack:
            self.stack.close()
        self.stack = new_stack
        self.project = Project.new(str(path), asdict(self.stack.metadata))
        self.project_path = default_project_path(path)
        self._saved_project_state = None
        self.undo_stack.clear()
        self._reset_stack_navigation()
        self._initialize_channels()
        self.stack_label.setText(f"{path.name}\n{self.stack.size_c} channel(s), {self.stack.size_z} Z planes\n{self.stack.size_x} x {self.stack.size_y}, {self.stack.dtype}")
        self.refresh_all()
        self.resize_for_stack()
        QtCore.QTimer.singleShot(0, self.viewer.fit_image)
        self.statusBar().showMessage(f"Loaded {path}")

    def load_project(self, path: Path) -> None:
        project = Project.load(path)
        saved_image_path = project.image_path
        image_path = Path(project.image_path)
        if not image_path.exists():
            replacement, _ = QtWidgets.QFileDialog.getOpenFileName(
                self,
                "Find project TIFF stack",
                "",
                "TIFF files (*.tif *.tiff *.ome.tif *.ome.tiff);;All files (*)",
            )
            if not replacement:
                return
            image_path = Path(replacement)
        new_stack = ImageStackSource(image_path)
        if self.stack:
            self.stack.close()
        self.stack = new_stack
        self.project = project
        self.project.image_path = str(image_path)
        self.project_path = default_project_path(image_path)
        self._saved_project_state = deepcopy(self.project.to_dict()) if str(image_path) == saved_image_path else None
        self.undo_stack.clear()
        self._reset_stack_navigation()
        self._initialize_channels()
        self.stack_label.setText(f"{image_path.name}\n{self.stack.size_c} channel(s), {self.stack.size_z} Z planes\n{self.stack.size_x} x {self.stack.size_y}, {self.stack.dtype}")
        self.refresh_all()
        self.resize_for_stack()
        QtCore.QTimer.singleShot(0, self.viewer.fit_image)
        self.statusBar().showMessage(f"Loaded project {path}")

    def resize_for_stack(self) -> None:
        if self.stack is None:
            return
        screen = self.screen() or QtWidgets.QApplication.primaryScreen()
        available = screen.availableGeometry() if screen else QtCore.QRect(0, 0, 1200, 900)
        image_aspect = self.stack.size_x / max(1, self.stack.size_y)
        side = min(532, max(392, int(available.height() * 0.5)), int((available.width() - 340) / max(1.0, image_aspect)))
        image_width = int(side * image_aspect)
        target_width = min(available.width(), image_width + 320)
        target_height = min(available.height(), side + 72)
        self.resize(max(645, target_width), max(435, target_height))

    def _initialize_channels(self) -> None:
        if self.stack is None:
            self.channel_states = []
            return
        dtype_max = int(np.iinfo(self.stack.dtype).max) if np.issubdtype(self.stack.dtype, np.integer) else 1
        self.channel_states = [ChannelState(channel.name, channel.color, dtype_max) for channel in self.stack.channels]
        self.auto_contrast_all_channels(rebuild_controls=False, refresh=False)

    def _reset_stack_navigation(self) -> None:
        if self.stack is None:
            return
        self.current_z = 0
        self.active_channel = 0
        self.selected_cell_id = None
        self.dragging_cell_id = None
        self.drag_started = False
        self.drag_press_pos = None
        self.drag_undo_recorded = False
        self.suppress_next_click_add = False
        self.ignore_next_click = False
        self.viewer.set_dragging_cell(False)
        with QtCore.QSignalBlocker(self.z_slider), QtCore.QSignalBlocker(self.z_spin):
            last_z = max(0, self.stack.size_z - 1)
            self.z_slider.setRange(0, last_z)
            self.z_spin.setRange(0, last_z)
            self.z_slider.setValue(0)
            self.z_spin.setValue(0)

    def save_project(self) -> None:
        if not self.project.image_path:
            self.statusBar().showMessage("Open a TIFF stack before saving the project.")
            return
        self.project_path = default_project_path(self.project.image_path)
        self.project.save(self.project_path)
        self._saved_project_state = deepcopy(self.project.to_dict())
        self.statusBar().showMessage(f"Project saved beside TIFF: {self.project_path.name}")

    def save_project_as(self) -> None:
        path, _ = QtWidgets.QFileDialog.getSaveFileName(self, "Save project", "", "Legacy Cell Map (*.json)")
        if path:
            self.project_path = Path(path)
            self.project.save(self.project_path)
            self._saved_project_state = deepcopy(self.project.to_dict())
            self.statusBar().showMessage(f"Project saved: {self.project_path}")

    def export_data(self) -> None:
        options = [
            "Coordinates CSV file",
            "Coordinates to clipboard",
            "TIFF image",
            "TIFF image with annotations",
        ]
        choice, ok = QtWidgets.QInputDialog.getItem(self, "Export", "Export type", options, 0, False)
        if not ok:
            return
        if choice == options[0]:
            self.export_csv_file()
        elif choice == options[1]:
            self.export_coordinates_clipboard()
        elif choice == options[2]:
            self.export_tiff(with_annotations=False)
        elif choice == options[3]:
            self.export_tiff(with_annotations=True)

    def export_csv_file(self) -> None:
        path, _ = QtWidgets.QFileDialog.getSaveFileName(self, "Export cell coordinates", "", "CSV files (*.csv)")
        if path:
            export_csv(self.project, path)
            self.statusBar().showMessage(f"Exported {path}")

    def export_coordinates_clipboard(self) -> None:
        text = project_to_dataframe(self.project).to_csv(index=False)
        QtWidgets.QApplication.clipboard().setText(text)
        self.statusBar().showMessage("Copied coordinates to clipboard.")

    def export_tiff(self, with_annotations: bool) -> None:
        if self.current_rgb_image is None:
            self.statusBar().showMessage("No image loaded.")
            return
        title = "Export TIFF with annotations" if with_annotations else "Export TIFF"
        path, _ = QtWidgets.QFileDialog.getSaveFileName(self, title, "", "TIFF files (*.tif *.tiff)")
        if not path:
            return
        image = self.annotated_rgb_image() if with_annotations else self.current_rgb_image
        tifffile.imwrite(path, image, photometric="rgb")
        self.statusBar().showMessage(f"Exported {path}")

    def rebuild_channel_controls(self) -> None:
        while self.channel_layout.count():
            item = self.channel_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()

        for index, state in enumerate(self.channel_states):
            row = QtWidgets.QHBoxLayout()
            visible = QtWidgets.QCheckBox(state.name)
            visible.setChecked(state.visible)
            visible.toggled.connect(lambda checked, i=index: self.set_channel_visible(i, checked))

            lut = QtWidgets.QComboBox()
            lut.setMinimumWidth(74)
            for name in LUTS:
                lut.addItem(name)
            lut.setCurrentText(self._nearest_lut_name(state.color))
            lut.currentTextChanged.connect(lambda name, i=index: self.set_channel_lut(i, name))

            auto = QtWidgets.QPushButton("Auto")
            auto.setFixedWidth(42)
            auto.clicked.connect(lambda _checked=False, i=index: self.auto_contrast_channel(i))

            details = QtWidgets.QPushButton("Details")
            details.setFixedWidth(48)
            details.clicked.connect(lambda _checked=False, i=index: self.show_channel_details(i))

            row.addWidget(visible, 1)
            row.addWidget(lut)
            row.addWidget(auto)
            row.addWidget(details)
            container = QtWidgets.QWidget()
            container.setLayout(row)
            self.channel_layout.addWidget(container)

    def _nearest_lut_name(self, color: str) -> str:
        rgb = hex_to_rgb(color)
        return min(LUTS, key=lambda name: sum((a - b) ** 2 for a, b in zip(rgb, LUTS[name], strict=False)))

    def show_channel_details(self, index: int) -> None:
        if not 0 <= index < len(self.channel_states):
            return
        dialog = ChannelSettingsDialog(self, index)
        dialog.show()

    def set_channel_visible(self, index: int, checked: bool) -> None:
        self.channel_states[index].visible = checked
        self.refresh_image()

    def set_channel_lut(self, index: int, name: str) -> None:
        self.channel_states[index].color = rgb_to_hex(LUTS[name])
        self.refresh_image()

    def set_channel_opacity(self, index: int, value: float) -> None:
        self.channel_states[index].opacity = value
        self.refresh_image()

    def set_channel_low(self, index: int, value: float) -> None:
        self.channel_states[index].low = value
        self.refresh_image()

    def set_channel_high(self, index: int, value: float) -> None:
        self.channel_states[index].high = value
        self.refresh_image()

    def auto_contrast_channel(self, index: int, rebuild_controls: bool = True) -> None:
        if self.stack is None:
            return
        plane = self.stack.plane(index, self.current_z)
        low, high = np.percentile(plane, [0.5, 99.7])
        if high <= low:
            high = low + 1
        self.channel_states[index].low = float(low)
        self.channel_states[index].high = float(high)
        if rebuild_controls:
            self.rebuild_channel_controls()
        self.refresh_image()

    def auto_contrast_all_channels(self, rebuild_controls: bool = True, refresh: bool = True) -> None:
        if self.stack is None:
            return
        for index in range(self.stack.size_c):
            plane = self.stack.plane(index, self.current_z)
            low, high = np.percentile(plane, [0.5, 99.7])
            if high <= low:
                high = low + 1
            self.channel_states[index].low = float(low)
            self.channel_states[index].high = float(high)
        if rebuild_controls:
            self.rebuild_channel_controls()
        if refresh:
            self.refresh_image()

    def set_active_channel(self, index: int) -> None:
        self.active_channel = max(0, index)

    def set_z(self, value: int) -> None:
        self.current_z = int(value)
        self.z_slider.blockSignals(True)
        self.z_spin.blockSignals(True)
        self.z_slider.setValue(self.current_z)
        self.z_spin.setValue(self.current_z)
        self.z_slider.blockSignals(False)
        self.z_spin.blockSignals(False)
        self.refresh_image()
        self.refresh_markers()

    def refresh_all(self) -> None:
        self.rebuild_channel_controls()
        self.refresh_group_table()
        self.refresh_cell_table()
        self.refresh_active_group_combo()
        self.refresh_cell_count()
        self.refresh_image()
        self.refresh_markers()

    def refresh_image(self) -> None:
        if self.stack is None:
            return
        planes = [self.stack.plane(i, self.current_z) for i in range(self.stack.size_c)]
        colors = [hex_to_rgb(state.color) for state in self.channel_states]
        levels = [(state.low, state.high) for state in self.channel_states]
        opacities = [state.opacity for state in self.channel_states]
        visible = [state.visible for state in self.channel_states]
        self.current_rgb_image = composite_rgb(planes, colors, levels, opacities, visible)
        self.viewer.set_image(self.current_rgb_image)
        self.statusBar().showMessage(f"Z {self.current_z + 1}/{self.stack.size_z} | {len(self.project.cells)} cells")

    def annotated_rgb_image(self) -> np.ndarray:
        if self.current_rgb_image is None:
            return np.zeros((1, 1, 3), dtype=np.uint8)
        image = np.ascontiguousarray(self.current_rgb_image.copy())
        height, width = image.shape[:2]
        qimage = QtGui.QImage(image.data, width, height, 3 * width, QtGui.QImage.Format.Format_RGB888).copy()
        painter = QtGui.QPainter(qimage)
        groups = {group.group_id: group for group in self.project.groups if group.visible}
        for cell in self.project.cells:
            group = groups.get(cell.group_id)
            if group is None:
                continue
            color = QtGui.QColor(group.color)
            color.setAlpha(max(25, min(255, int(group.opacity * 255))))
            painter.setPen(QtGui.QPen(color, group.line_width))
            painter.setBrush(QtCore.Qt.BrushStyle.NoBrush)
            radius = group.marker_size / 2.0
            painter.drawEllipse(QtCore.QPointF(cell.x_px, cell.y_px), radius, radius)
            if cell.z_index != self.current_z:
                tri = max(5.0, group.marker_size * 0.7)
                triangle_color = QtGui.QColor(255, 64, 64, max(55, int(group.opacity * 255 * 0.72)))
                painter.setPen(QtGui.QPen(triangle_color, 1.2))
                painter.setBrush(QtGui.QBrush(triangle_color))
                if cell.z_index < self.current_z:
                    points = [
                        QtCore.QPointF(cell.x_px, cell.y_px - tri / 2),
                        QtCore.QPointF(cell.x_px - tri / 2, cell.y_px + tri / 2),
                        QtCore.QPointF(cell.x_px + tri / 2, cell.y_px + tri / 2),
                    ]
                else:
                    points = [
                        QtCore.QPointF(cell.x_px, cell.y_px + tri / 2),
                        QtCore.QPointF(cell.x_px - tri / 2, cell.y_px - tri / 2),
                        QtCore.QPointF(cell.x_px + tri / 2, cell.y_px - tri / 2),
                    ]
                painter.drawPolygon(QtGui.QPolygonF(points))
        painter.end()
        ptr = qimage.bits()
        ptr.setsize(qimage.sizeInBytes())
        return np.frombuffer(ptr, dtype=np.uint8).reshape(height, width, 3).copy()

    def refresh_markers(self) -> None:
        self.viewer.set_markers(self.project, self.current_z, selected_cell_id=self.selected_cell_id)

    def refresh_active_group_combo(self) -> None:
        current = self.active_group_combo.currentData()
        self.active_group_combo.blockSignals(True)
        self.active_group_combo.clear()
        for group in self.project.groups:
            self.active_group_combo.addItem(group.name, group.group_id)
        index = self.active_group_combo.findData(current)
        self.active_group_combo.setCurrentIndex(index if index >= 0 else (0 if self.active_group_combo.count() else -1))
        self.active_group_combo.blockSignals(False)

    def refresh_cell_count(self) -> None:
        if self.cell_count_label is not None:
            self.cell_count_label.setText(f"{len(self.project.cells)} cells")

    def refresh_group_table(self) -> None:
        self._updating_tables = True
        self.group_table.setRowCount(len(self.project.groups))
        for row, group in enumerate(self.project.groups):
            visible = QtWidgets.QTableWidgetItem()
            visible.setFlags(visible.flags() | QtCore.Qt.ItemFlag.ItemIsUserCheckable)
            visible.setCheckState(QtCore.Qt.CheckState.Checked if group.visible else QtCore.Qt.CheckState.Unchecked)
            export = QtWidgets.QTableWidgetItem()
            export.setFlags(export.flags() | QtCore.Qt.ItemFlag.ItemIsUserCheckable)
            export.setCheckState(QtCore.Qt.CheckState.Checked if group.export_enabled else QtCore.Qt.CheckState.Unchecked)
            name = QtWidgets.QTableWidgetItem(group.name)
            color = QtWidgets.QTableWidgetItem(group.color)
            color.setBackground(QtGui.QColor(group.color))
            for col, item in enumerate((name, color, visible, export)):
                item.setData(QtCore.Qt.ItemDataRole.UserRole, group.group_id)
                self.group_table.setItem(row, col, item)
        self._updating_tables = False

    def show_cell_dialog(self) -> None:
        if self.cell_dialog is not None:
            self.cell_dialog.raise_()
            self.cell_dialog.activateWindow()
            return

        dialog = QtWidgets.QDialog(self)
        dialog.setAttribute(QtCore.Qt.WidgetAttribute.WA_DeleteOnClose)
        dialog.setWindowTitle("Registered cells")
        dialog.resize(900, 420)
        layout = QtWidgets.QVBoxLayout(dialog)

        self.cell_table = QtWidgets.QTableWidget(0, 6)
        self.cell_table.setHorizontalHeaderLabels(["ID", "Group", "X", "Y", "Z", "Notes"])
        self.cell_table.horizontalHeader().setSectionResizeMode(5, QtWidgets.QHeaderView.ResizeMode.Stretch)
        self.cell_table.verticalHeader().setVisible(False)
        self.cell_table.itemChanged.connect(self.on_cell_item_changed)
        self.cell_table.doubleClicked.connect(lambda index: self.edit_cell_notes_from_table(index.row(), index.column()))
        layout.addWidget(self.cell_table)

        row = QtWidgets.QHBoxLayout()
        delete_cell = QtWidgets.QPushButton("Delete Selected Cells")
        delete_cell.clicked.connect(self.delete_selected_cells)
        edit_notes = QtWidgets.QPushButton("Edit Notes")
        edit_notes.clicked.connect(self.edit_selected_cell_notes)
        close = QtWidgets.QPushButton("Close")
        close.clicked.connect(dialog.close)
        row.addWidget(delete_cell)
        row.addWidget(edit_notes)
        row.addStretch(1)
        row.addWidget(close)
        layout.addLayout(row)

        dialog.destroyed.connect(self._clear_cell_dialog)
        self.cell_dialog = dialog
        self.refresh_cell_table()
        dialog.show()

    def _clear_cell_dialog(self) -> None:
        self.cell_dialog = None
        self.cell_table = None

    def refresh_cell_table(self) -> None:
        if self.cell_table is None:
            return
        self._updating_tables = True
        self.cell_table.setRowCount(len(self.project.cells))
        for row, cell in enumerate(self.project.cells):
            group = self.project.group_by_id(cell.group_id)
            values = [
                cell.cell_id,
                group.name if group else cell.group_id,
                f"{cell.x_px:.1f}",
                f"{cell.y_px:.1f}",
                str(cell.z_index),
                cell.notes,
            ]
            for col, value in enumerate(values):
                item = QtWidgets.QTableWidgetItem(value)
                item.setData(QtCore.Qt.ItemDataRole.UserRole, cell.cell_id)
                if col in {0, 2, 3, 4, 5}:
                    item.setFlags(item.flags() & ~QtCore.Qt.ItemFlag.ItemIsEditable)
                self.cell_table.setItem(row, col, item)
        self._updating_tables = False

    def on_group_item_changed(self, item: QtWidgets.QTableWidgetItem) -> None:
        if self._updating_tables:
            return
        group = self.project.group_by_id(item.data(QtCore.Qt.ItemDataRole.UserRole))
        if group is None:
            return
        col = item.column()
        if col == 0:
            new_name = item.text().strip() or group.name
            if new_name == group.name:
                return
            self.record_undo("Rename group")
            group.name = new_name
            self.refresh_active_group_combo()
            self.refresh_cell_table()
        elif col == 2:
            visible = item.checkState() == QtCore.Qt.CheckState.Checked
            if visible == group.visible:
                return
            self.record_undo("Change group visibility")
            group.visible = visible
        elif col == 3:
            export_enabled = item.checkState() == QtCore.Qt.CheckState.Checked
            if export_enabled == group.export_enabled:
                return
            self.record_undo("Change group export setting")
            group.export_enabled = export_enabled
        self.refresh_markers()

    def on_group_clicked(self, row: int, column: int) -> None:
        if column != 0:
            return
        item = self.group_table.item(row, 0)
        if item is None:
            return
        group_id = item.data(QtCore.Qt.ItemDataRole.UserRole)
        index = self.active_group_combo.findData(group_id)
        if index >= 0:
            self.active_group_combo.setCurrentIndex(index)
            self.statusBar().showMessage(f"Current group: {item.text()}")

    def show_group_settings(self) -> None:
        group_id = self.current_or_selected_group_id()
        if group_id is None:
            return
        if self.group_settings_dialog is not None:
            self.group_settings_dialog.close()
        self.group_settings_dialog = GroupSettingsDialog(self, group_id)
        self.group_settings_dialog.destroyed.connect(self._clear_group_settings_dialog)
        self.group_settings_dialog.show()

    def _clear_group_settings_dialog(self) -> None:
        self.group_settings_dialog = None

    def current_or_selected_group_id(self) -> str | None:
        selected = self.group_table.currentRow()
        if selected >= 0:
            item = self.group_table.item(selected, 0)
            if item is not None:
                return item.data(QtCore.Qt.ItemDataRole.UserRole)
        return self.active_group_combo.currentData()

    def on_group_double_clicked(self, row: int, column: int) -> None:
        if column != 1:
            return
        item = self.group_table.item(row, column)
        group = self.project.group_by_id(item.data(QtCore.Qt.ItemDataRole.UserRole))
        if group is None:
            return
        color = QtWidgets.QColorDialog.getColor(QtGui.QColor(group.color), self, "Group color")
        if color.isValid() and color.name() != group.color:
            self.record_undo("Change group color")
            group.color = color.name()
            self.refresh_group_table()
            self.refresh_markers()

    def on_cell_item_changed(self, item: QtWidgets.QTableWidgetItem) -> None:
        if self._updating_tables:
            return
        cell_id = item.data(QtCore.Qt.ItemDataRole.UserRole)
        cell = next((entry for entry in self.project.cells if entry.cell_id == cell_id), None)
        if cell is None:
            return
        if item.column() == 1:
            name = item.text().strip()
            group = next((entry for entry in self.project.groups if entry.name == name or entry.group_id == name), None)
            if group and group.group_id != cell.group_id:
                self.record_undo("Move cell to group")
                cell.group_id = group.group_id
        self.refresh_markers()

    def edit_cell_notes_from_table(self, row: int, _column: int) -> None:
        if self.cell_table is None:
            return
        item = self.cell_table.item(row, 0)
        if item is None:
            return
        cell_id = item.data(QtCore.Qt.ItemDataRole.UserRole)
        self.edit_cell_notes(cell_id)

    def edit_cell_notes(self, cell_id: str) -> None:
        cell = next((entry for entry in self.project.cells if entry.cell_id == cell_id), None)
        if cell is None:
            return
        text, ok = QtWidgets.QInputDialog.getMultiLineText(self, "Edit notes", "Notes", cell.notes)
        if ok and text != cell.notes:
            self.record_undo("Edit cell notes")
            cell.notes = text
            self.refresh_cell_table()

    def edit_nearest_cell_notes_at(self, x: float, y: float) -> None:
        cell_id = self.cell_at_position(x, y, padding_px=5.0)
        if cell_id is not None:
            self.ignore_next_click = True
            self.edit_cell_notes(cell_id)

    def edit_selected_cell_notes(self) -> None:
        if self.cell_table is None:
            return
        row = self.cell_table.currentRow()
        if row >= 0:
            self.edit_cell_notes_from_table(row, 0)

    def add_group(self) -> None:
        self.record_undo("Add group")
        group = self.project.add_group(name=f"Group {len(self.project.groups) + 1}", color=self.next_group_color())
        self.refresh_group_table()
        self.refresh_active_group_combo()
        self.active_group_combo.setCurrentIndex(self.active_group_combo.findData(group.group_id))

    def next_group_color(self) -> str:
        used = {group.color.lower() for group in self.project.groups}
        for color in self.GROUP_COLORS:
            if color.lower() not in used:
                return color
        return self.GROUP_COLORS[len(self.project.groups) % len(self.GROUP_COLORS)]

    def delete_selected_group(self) -> None:
        selected = self.group_table.currentRow()
        if selected < 0:
            return
        item = self.group_table.item(selected, 0)
        if item is None:
            return
        group_id = item.data(QtCore.Qt.ItemDataRole.UserRole)
        self.record_undo("Delete group")
        self.project.remove_group(group_id)
        if self.selected_cell_id and not any(cell.cell_id == self.selected_cell_id for cell in self.project.cells):
            self.selected_cell_id = None
        self.refresh_all()

    def delete_selected_cells(self) -> None:
        if self.cell_table is None:
            return
        ids = set()
        for item in self.cell_table.selectedItems():
            cell_id = item.data(QtCore.Qt.ItemDataRole.UserRole)
            if cell_id:
                ids.add(cell_id)
        if not ids:
            return
        self.record_undo("Delete cells")
        if self.selected_cell_id in ids:
            self.selected_cell_id = None
        self.project.remove_cells(ids)
        self.refresh_cell_table()
        self.refresh_cell_count()
        self.refresh_markers()

    def record_undo(self, label: str) -> None:
        active_group_id = self.active_group_combo.currentData() if hasattr(self, "active_group_combo") else None
        self.undo_stack.append((label, deepcopy(self.project.to_dict()), active_group_id, self.selected_cell_id))
        if len(self.undo_stack) > 100:
            del self.undo_stack[0]

    def undo_last_edit(self) -> None:
        if not self.undo_stack:
            self.statusBar().showMessage("Nothing to undo.")
            return
        label, project_data, active_group_id, selected_cell_id = self.undo_stack.pop()
        self.project = Project.from_dict(project_data)
        self.selected_cell_id = selected_cell_id if any(cell.cell_id == selected_cell_id for cell in self.project.cells) else None
        self.refresh_all()
        index = self.active_group_combo.findData(active_group_id)
        if index >= 0:
            self.active_group_combo.setCurrentIndex(index)
        self.statusBar().showMessage(f"Undid: {label}")

    def on_marker_clicked(self, cell_id: str) -> None:
        return

    def on_image_left_pressed(self, x: float, y: float) -> None:
        self.dragging_cell_id = self.cell_at_position(x, y, padding_px=5.0)
        self.drag_started = False
        self.drag_undo_recorded = False
        self.drag_press_pos = (x, y)
        self.viewer.set_dragging_cell(self.dragging_cell_id is not None)

    def on_image_left_dragged(self, x: float, y: float) -> None:
        if self.dragging_cell_id is None:
            return
        if not self.drag_started and self.drag_press_pos is not None:
            if self.viewer.view_distance_in_pixels(self.drag_press_pos[0], self.drag_press_pos[1], x, y) < 3.0:
                return
        if not self.drag_undo_recorded:
            self.record_undo("Move cell")
            self.drag_undo_recorded = True
        self.drag_started = True
        self.move_cell_to(self.dragging_cell_id, x, y)

    def on_image_left_released(self, x: float, y: float) -> None:
        if self.dragging_cell_id is not None and self.drag_started:
            self.move_cell_to(self.dragging_cell_id, x, y)
            self.suppress_next_click_add = True
        self.dragging_cell_id = None
        self.drag_started = False
        self.drag_undo_recorded = False
        self.drag_press_pos = None
        self.viewer.set_dragging_cell(False)

    def on_marker_dragged(self, cell_id: str, x: float, y: float) -> None:
        if not self.drag_undo_recorded:
            self.record_undo("Move cell")
            self.drag_undo_recorded = True
        self.move_cell_to(cell_id, x, y)

    def move_cell_to(self, cell_id: str, x: float, y: float) -> None:
        if self.stack is None:
            return
        cell = next((entry for entry in self.project.cells if entry.cell_id == cell_id), None)
        if cell is None:
            return
        cell.x_px = min(max(0.0, x), float(self.stack.size_x - 1))
        cell.y_px = min(max(0.0, y), float(self.stack.size_y - 1))
        cell.z_index = self.current_z
        self.selected_cell_id = cell_id
        self.refresh_cell_table()
        self.refresh_markers()

    def delete_cells_by_id(self, cell_ids: set[str]) -> None:
        if not cell_ids:
            return
        existing_ids = {cell.cell_id for cell in self.project.cells}
        cell_ids = cell_ids & existing_ids
        if not cell_ids:
            return
        self.record_undo("Delete cells")
        if self.selected_cell_id in cell_ids:
            self.selected_cell_id = None
        self.project.remove_cells(cell_ids)
        self.refresh_cell_table()
        self.refresh_cell_count()
        self.refresh_markers()
        self.statusBar().showMessage(f"Deleted {len(cell_ids)} cell(s)")

    def delete_nearest_cell_at(self, x: float, y: float) -> None:
        nearest_id = self.cell_at_position(x, y, padding_px=5.0)
        if nearest_id is None:
            self.statusBar().showMessage("No visible cell near that click.")
            return
        self.delete_cells_by_id({nearest_id})

    def nearest_visible_cell_id(self, x: float, y: float, max_distance_px: float = 18.0) -> str | None:
        visible_groups = {group.group_id for group in self.project.groups if group.visible}
        best_id: str | None = None
        best_dist = max_distance_px * max_distance_px
        for cell in self.project.cells:
            if cell.group_id not in visible_groups:
                continue
            dist = (cell.x_px - x) ** 2 + (cell.y_px - y) ** 2
            if dist <= best_dist:
                best_dist = dist
                best_id = cell.cell_id
        return best_id

    def cell_at_position(
        self,
        x: float,
        y: float,
        padding_px: float = 0.0,
        include_line_width: bool = True,
    ) -> str | None:
        groups = {group.group_id: group for group in self.project.groups if group.visible}
        best_id: str | None = None
        best_distance = float("inf")
        for cell in self.project.cells:
            group = groups.get(cell.group_id)
            if group is None:
                continue
            distance = self.viewer.view_distance_in_pixels(x, y, cell.x_px, cell.y_px)
            stroke_radius = group.line_width / 2.0 if include_line_width else 0.0
            hit_radius = max(3.0, group.marker_size / 2.0 + stroke_radius) + padding_px
            if distance <= hit_radius and distance < best_distance:
                best_distance = distance
                best_id = cell.cell_id
        return best_id

    def add_cell_from_click(self, x: float, y: float) -> None:
        if self.stack is None:
            return
        if self.ignore_next_click:
            self.ignore_next_click = False
            return
        if self.suppress_next_click_add:
            self.suppress_next_click_add = False
            return
        if self.cell_at_position(x, y, include_line_width=False) is not None:
            return
        if x < 0 or y < 0 or x >= self.stack.size_x or y >= self.stack.size_y:
            return
        group_id = self.active_group_combo.currentData()
        if group_id is None:
            self.statusBar().showMessage("Create a group before adding cells.")
            return
        self.record_undo("Add cell")
        cell = self.project.add_cell(x, y, self.current_z, group_id, None)
        self.selected_cell_id = cell.cell_id
        self.refresh_cell_table()
        self.refresh_cell_count()
        self.refresh_markers()

    def delete_selected_reference_cell(self) -> None:
        if self.selected_cell_id is None:
            self.statusBar().showMessage("No image marker selected.")
            return
        self.delete_cells_by_id({self.selected_cell_id})


def main(argv: list[str] | None = None) -> int:
    _args = list(sys.argv[1:] if argv is None else argv)
    QtWidgets.QApplication.setApplicationName("Cell Map")
    QtWidgets.QApplication.setOrganizationName("Cell Map")
    app = QtWidgets.QApplication(sys.argv[:1])
    if sys.platform.startswith("win"):
        app.setFont(QtGui.QFont("Segoe UI", 9))
    elif sys.platform == "darwin":
        app.setFont(QtGui.QFont("Helvetica Neue", 13))
    else:
        app.setFont(QtGui.QFont("Arial", 10))
    apply_app_appearance(app)
    icon_path = bundled_asset_path("assets/cell_dict_icon.png")
    if icon_path.exists():
        app.setWindowIcon(QtGui.QIcon(str(icon_path)))
    window = MainWindow()
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
