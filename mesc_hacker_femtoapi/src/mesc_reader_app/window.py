# Mandatory: Do not modify ANY existing MES program, code, or installation file.
from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

import numpy as np
from . import qt_setup
import pyqtgraph as pg
from PySide6.QtCore import QCoreApplication, QRectF, QSettings, Qt, QThreadPool, QTimer, QUrl
from PySide6.QtGui import QAction, QBrush, QColor, QDesktopServices, QKeySequence
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QComboBox, QDialog, QDialogButtonBox,
    QFileDialog, QFormLayout, QGridLayout, QGroupBox, QHBoxLayout, QLabel, QLineEdit, QMainWindow,
    QMessageBox, QMenu, QPlainTextEdit, QProgressBar, QPushButton, QSlider, QSpinBox, QSplitter,
    QTabWidget, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget, QStyledItemDelegate, QSizePolicy)

from .export import export_batch
from .models import CancelledError, ExportRequest, TrialDeletionOutcome, TrialDeletionResult, recording_start_time
from .reader import index_file, load_unit, project, read_image
from .trace_view import TraceDialog
from .workers import Worker,GuiCallbacks
from .file_access import DirectFile, Snapshot, cleanup_backups, cleanup_stale_snapshots, comment_backups, delete_trials, save_comments
from . import APP_NAME, DISPLAY_NAME

STYLE = """
QMainWindow, QDialog { background: #f4f6f8; }
QWidget { font-family: '.AppleSystemUIFont', 'Segoe UI'; font-size: 12px; color: #25364a; }
QPushButton { padding: 7px 13px; background: #ffffff; border: 1px solid #cbd5df; border-radius: 5px; }
QPushButton:hover { background: #e8f1f5; }
QPushButton:disabled { color: #98a4b0; }
QPushButton#primary { background: #147d85; color: white; border: none; font-weight: 600; }
QLabel#heading { font-size: 19px; font-weight: 600; color: #162b43; }
QLabel#previewHeading { font-size: 14px; font-weight: 600; color: #162b43; }
QLabel#muted { color: #657789; }
QLabel#warning { color: #855c16; background: #fff5db; border-radius: 4px; padding: 8px; }
QTreeWidget, QPlainTextEdit, QListWidget { background: white; border: 1px solid #dce3e9; border-radius: 4px; }
QTreeWidget::item { padding: 3px 1px; }
QTreeWidget::item:selected { background: #d5ecee; color: #153e46; }
QHeaderView::section { background: #edf1f5; padding: 6px; border: none; font-weight: 600; }
QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox { background: white; border: 1px solid #ccd6e0; border-radius: 4px; padding: 5px; }
QGroupBox { font-weight: 600; border: 1px solid #dce3e9; border-radius: 5px; margin-top: 12px; padding-top: 12px; }
QGroupBox::title { subcontrol-origin: margin; left: 9px; }
QTabWidget::pane { border: none; }
QTabBar::tab { padding: 8px 12px; }
QProgressBar { border: 1px solid #dce3e9; border-radius: 3px; text-align: center; }
QProgressBar::chunk { background: #74bcc0; }
"""


class CommentDelegate(QStyledItemDelegate):
    def createEditor(self, parent, option, index):
        if index.column() != 1 or not self.parent().edit_comments.isChecked():
            return None
        editor = super().createEditor(parent, option, index)
        # Table row height excludes the global form-field padding. Keep text
        # fully visible and let the editor extend beyond the narrow column.
        editor.setStyleSheet("QLineEdit { padding: 0px 5px; border: 1px solid #147d85; border-radius: 3px; }")
        return editor

    def updateEditorGeometry(self, editor, option, index):
        rect = option.rect
        available = editor.parentWidget().width()-rect.x()-4
        rect.setWidth(min(max(rect.width(), 360), available))
        rect.setHeight(max(rect.height(), editor.fontMetrics().height()+8))
        editor.setGeometry(rect)


class ExportDialog(QDialog):
    def __init__(self, units, directory, parent=None, settings: QSettings | None = None, source: Path | None = None):
        super().__init__(parent)
        self.units = units
        self.settings = settings
        self.source = Path(source).resolve() if source is not None else None
        try:
            saved = json.loads(settings.value("export_options_v1", "{}")) if settings else {}
            if not isinstance(saved, dict):
                saved = {}
        except (TypeError, ValueError):
            saved = {}
        self.setWindowTitle("Export recordings")
        self.resize(600, 340)
        layout = QVBoxLayout(self)
        title = QLabel(f"Export {len(units)} recording{'s' if len(units) != 1 else ''}")
        title.setObjectName("heading")
        layout.addWidget(title)
        note = QLabel("Choose outputs and channels. Unsupported outputs are skipped and reported.")
        note.setWordWrap(True)
        layout.addWidget(note)
        grid = QGridLayout()
        grid.addWidget(QLabel("Output"), 0, 0)
        grid.addWidget(QLabel("UG · Green"), 0, 1)
        grid.addWidget(QLabel("UR · Red"), 0, 2)
        self.boxes = {}
        available = {c.name for u in units for c in u.channels}
        for row, (key, text) in enumerate([("traces", "ROI traces · CSV"), ("spatial", "Reference image"), ("raw", "Raw pixels · OME-TIFF")], 1):
            grid.addWidget(QLabel(text), row, 0)
            for col, name in enumerate(["UG", "UR"], 1):
                box = QCheckBox()
                box.setAccessibleName(f"{key} {name}")
                box.setEnabled(name in available)
                default = ("UG",) if "UG" in available else ("UR",)
                selected = saved.get(key, default if key != "raw" else ())
                box.setChecked(name in available and name in selected)
                grid.addWidget(box, row, col)
                self.boxes[key, name] = box
        layout.addLayout(grid)
        formats = QHBoxLayout()
        formats.addWidget(QLabel("Reference format"))
        self.reference_png = QCheckBox(".png")
        self.reference_png.setChecked("png" in saved.get("reference_formats", ("png",)))
        self.reference_tiff = QCheckBox(".tiff")
        self.reference_tiff.setChecked("tiff" in saved.get("reference_formats", ("png",)))
        formats.addWidget(self.reference_png)
        formats.addWidget(self.reference_tiff)
        self.roi_overlay = QCheckBox("ROI overlay")
        self.roi_overlay.setChecked(bool(saved.get("roi_overlay", False)) and self.reference_png.isChecked())
        self.roi_overlay.setToolTip("Also save a PNG with the blue measurement geometry, yellow analysis pixels and ROI labels shown in the preview.")
        self.reference_png.toggled.connect(self.png_toggled)
        self.png_toggled(self.reference_png.isChecked())
        formats.addWidget(self.roi_overlay)
        formats.addStretch()
        layout.addLayout(formats)
        self.coordinates = QCheckBox("Export coordinates · CSV (shared between channels)")
        self.coordinates.setChecked(bool(saved.get("coordinates", True)))
        layout.addWidget(self.coordinates)
        self.metadata = QCheckBox("Export metadata · JSON")
        self.metadata.setChecked(bool(saved.get("metadata", True)))
        layout.addWidget(self.metadata)
        info = QLabel("Reference images and metadata are saved in references/.\nFull-frame TIFF keeps stored bit depth; PNG is a display image.")
        info.setObjectName("muted")
        info.setWordWrap(True)
        layout.addWidget(info)
        destination = QHBoxLayout()
        self.directory = QLineEdit(str(directory))
        browse = QPushButton("Choose folder…")
        browse.clicked.connect(self.browse)
        destination.addWidget(self.directory, 1)
        destination.addWidget(browse)
        layout.addLayout(destination)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel)
        self.export_button = buttons.addButton("Export", QDialogButtonBox.ButtonRole.AcceptRole)
        self.export_button.setObjectName("primary")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def browse(self):
        folder = QFileDialog.getExistingDirectory(self, "Export folder", self.directory.text())
        if folder:
            self.directory.setText(folder)

    def png_toggled(self, enabled):
        self.roi_overlay.setEnabled(enabled)
        if not enabled:
            self.roi_overlay.setChecked(False)

    def request(self):
        choices = {key: tuple(name for name in ("UG", "UR") if self.boxes[key, name].isChecked()) for key in ("traces", "spatial", "raw")}
        formats = tuple(name for name, box in [("png", self.reference_png), ("tiff", self.reference_tiff)] if box.isChecked())
        return ExportRequest(self.units, Path(self.directory.text()).expanduser(), coordinates=self.coordinates.isChecked(), metadata=self.metadata.isChecked(), reference_formats=formats, roi_overlay=self.roi_overlay.isChecked(), **choices)

    def accept(self):
        request = self.request()
        if not self.directory.text().strip() or not (request.metadata or request.coordinates or request.traces or request.raw or (request.spatial and request.reference_formats)):
            QMessageBox.information(self, "Choose an output", "Select at least one output channel and a destination folder.")
            return
        if self.settings is not None:
            options = {key: list(getattr(request, key)) for key in ("traces", "spatial", "raw")}
            options.update(reference_formats=list(request.reference_formats), roi_overlay=request.roi_overlay,
                           coordinates=request.coordinates, metadata=request.metadata)
            self.settings.setValue("export_options_v1", json.dumps(options))
            self.settings.setValue("export_folder", str(request.directory))
            if self.source is not None:
                self.settings.setValue("export_source", str(self.source))
            self.settings.sync()
        super().accept()


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(DISPLAY_NAME)
        self.resize(1040, 760)
        self.setMinimumSize(960, 620)
        settings_path = Path(__file__).resolve().parents[2] / "runtime" / "preferences.ini"
        settings_path.parent.mkdir(parents=True, exist_ok=True)
        self.settings = QSettings(str(settings_path), QSettings.Format.IniFormat)
        self.pool = QThreadPool(self)
        self.pool.setMaxThreadCount(2)
        self.workers = set()
        self._closing = False
        self.selection_worker = None
        self.index_worker = None
        self.export_worker = None
        self.cleanup_worker = None
        self.file_token = 0
        self.selection_token = 0
        self.image_token = 0
        self.units = []
        self.items = {}
        self.unit_items = {}
        self.file_units = {}
        self.file_items = {}
        self.snapshot_by_source = {}
        self.open_queue = []
        self.loading_source = None
        self.current_unit = None
        self.images = {}
        self.overlays = []
        self.trace_dialogs = []
        self.last_export_result = None
        self.pending_trace_path = None
        self.snapshots = []
        self.snapshot = None
        self.pending_comments = {}
        self.comment_worker = None
        self.delete_worker = None
        self.deleting = False
        self.last_deletion_result = None
        self.setAcceptDrops(True)
        central = QWidget()
        outer = QVBoxLayout(central)
        outer.setContentsMargins(18, 16, 18, 12)
        top = QHBoxLayout()
        self.file_label = QLabel("Femtonics recordings · browse, inspect and export")
        self.file_label.setObjectName("muted")
        top.addWidget(self.file_label, 1)
        self.open_button = QPushButton("Open .mesc…")
        self.open_button.clicked.connect(self.choose_file)
        top.addWidget(self.open_button)
        self.export_button = QPushButton("Export selected…")
        self.export_button.setObjectName("primary")
        self.export_button.setEnabled(False)
        self.export_button.clicked.connect(self.export_selected)
        top.addWidget(self.export_button)
        outer.addLayout(top)
        splitter = QSplitter()
        self.main_splitter = splitter
        self.details_splitter = QSplitter(Qt.Orientation.Vertical)
        self.details_splitter.setChildrenCollapsible(False)
        left = QWidget()
        left_layout = QVBoxLayout(left)
        left_layout.setContentsMargins(0, 8, 6, 0)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Find recording or comment…")
        self.search.textChanged.connect(self.filter_units)
        left_layout.addWidget(self.search)
        self.show_background = QCheckBox("Show background units")
        self.show_background.setToolTip("Include reference, motion-correction and other auxiliary units (nonzero ImageRole).")
        self.show_background.toggled.connect(self.rebuild_tree)
        options = QHBoxLayout()
        options.addWidget(self.show_background)
        self.edit_comments = QCheckBox("Enable editing")
        self.edit_comments.setToolTip("Allow comment edits and trial deletion. Writing to the original still requires explicit confirmation that Femtonics is closed.")
        self.edit_comments.toggled.connect(self.toggle_comment_editing)
        options.addWidget(self.edit_comments)
        self.save_comments_button = QPushButton("Save comments")
        self.save_comments_button.setStyleSheet("padding: 3px 7px;")
        self.save_comments_button.setEnabled(False)
        self.save_comments_button.hide()
        self.save_comments_button.clicked.connect(self.confirm_save_comments)
        options.addWidget(self.save_comments_button)
        self.temporary_copy = QCheckBox("Temporary copy")
        self.temporary_copy.setChecked(True)
        self.temporary_copy.setToolTip("Applies to newly opened files. A private full-size copy isolates later reads from the original; direct mode saves disk space but opens the original for each operation.")
        options.addWidget(self.temporary_copy)
        options.addStretch()
        left_layout.addLayout(options)
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["Recording", "Comment", "Scan", "Rate", "Duration"])
        self.tree.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.tree.setColumnWidth(0, 115)
        self.tree.setColumnWidth(1, 125)
        self.tree.setColumnWidth(2, 78)
        self.tree.setColumnWidth(3, 83)
        self.tree.setColumnWidth(4, 90)
        self.tree.setItemDelegate(CommentDelegate(self))
        self.tree.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.tree.itemChanged.connect(self.comment_changed)
        self.tree.itemSelectionChanged.connect(self.selection_changed)
        self.tree.currentItemChanged.connect(self.selection_changed)
        self.tree.itemDoubleClicked.connect(self.open_trace)
        self.tree.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self.show_source_menu)
        left_layout.addWidget(self.tree, 1)
        self.selection_label = QLabel("Open a recording file to begin")
        self.selection_label.setObjectName("muted")
        left_layout.addWidget(self.selection_label)
        splitter.addWidget(left)
        center = QWidget()
        center_layout = QVBoxLayout(center)
        center_layout.setContentsMargins(6, 8, 6, 0)
        self.preview_title = QLabel("Reference field of view")
        self.preview_title.setObjectName("previewHeading")
        center_layout.addWidget(self.preview_title)
        toolbar = QHBoxLayout()
        self.channel = QComboBox()
        self.channel.addItems(["Composite", "UG · Green", "UR · Red"])
        self.channel.currentIndexChanged.connect(self.render_image)
        toolbar.addWidget(self.channel)
        self.show_rois = QCheckBox("ROIs")
        self.show_rois.setChecked(True)
        self.show_rois.toggled.connect(self.render_image)
        toolbar.addWidget(self.show_rois)
        self.fit_button = QPushButton("Fit")
        self.fit_button.clicked.connect(self.fit_image)
        toolbar.addWidget(self.fit_button)
        toolbar.addSpacing(8)
        toolbar.addWidget(QLabel("Contrast"))
        self.contrast = QSlider(Qt.Orientation.Horizontal)
        self.contrast.setRange(0, 100)
        self.contrast.setValue(5)
        self.contrast.setMinimumWidth(60)
        self.contrast.setToolTip("Move right for stronger contrast (more highlight saturation). Display only.")
        self.contrast.valueChanged.connect(self.render_image)
        toolbar.addWidget(self.contrast, 1)
        center_layout.addLayout(toolbar)
        self.canvas = pg.GraphicsLayoutWidget()
        self.canvas.setBackground("#ffffff")
        self.canvas.setMinimumHeight(230)
        self.canvas.setMaximumHeight(500)
        self.plot = self.canvas.addPlot()
        self.plot.setAspectLocked(True)
        self.plot.showGrid(x=False, y=False)
        for name in ("bottom", "left"):
            self.plot.hideAxis(name)
        self.plot.setContentsMargins(0, 0, 0, 0)
        self.canvas.ci.layout.setContentsMargins(0, 0, 0, 0)
        self.plot.vb.setDefaultPadding(0.01)
        self.image_item = pg.ImageItem(axisOrder="row-major")
        self.plot.addItem(self.image_item)
        self.plot.vb.sigResized.connect(self.fit_image)
        center_layout.addWidget(self.canvas, 1)
        self.frame_row = QWidget()
        frame_layout = QHBoxLayout(self.frame_row)
        frame_layout.setContentsMargins(0, 0, 0, 0)
        self.frame_label = QLabel("Frame")
        frame_layout.addWidget(self.frame_label)
        self.frame_slider = QSlider(Qt.Orientation.Horizontal)
        self.frame_number = QSpinBox()
        self.frame_slider.valueChanged.connect(self.frame_number.setValue)
        self.frame_number.valueChanged.connect(self.frame_slider.setValue)
        self.frame_number.valueChanged.connect(self.schedule_image)
        frame_layout.addWidget(self.frame_slider, 1)
        frame_layout.addWidget(self.frame_number)
        self.frame_row.hide()
        center_layout.addWidget(self.frame_row)
        self.preview_hint = QLabel("Open a .mesc file, then click a recording.\nDrop a file anywhere in this window to open it.")
        self.preview_hint.setWordWrap(True)
        self.preview_hint.setObjectName("muted")
        center_layout.addWidget(self.preview_hint)
        self.details_splitter.addWidget(center)
        right = QWidget()
        right_layout = QVBoxLayout(right)
        right_layout.setContentsMargins(6, 0, 6, 0)
        tabs = QTabWidget()
        summary_widget = QWidget()
        summary_layout = QVBoxLayout(summary_widget)
        summary_layout.setContentsMargins(0, 8, 0, 0)
        self.summary = QTreeWidget()
        self.summary.setHeaderLabels(["Property", "Value"])
        self.summary.setRootIsDecorated(False)
        self.summary.setColumnWidth(0, 170)
        summary_layout.addWidget(self.summary)
        self.warning = QLabel()
        self.warning.setWordWrap(True)
        self.warning.setObjectName("warning")
        self.warning.hide()
        summary_layout.addWidget(self.warning)
        tabs.addTab(summary_widget, "Summary")
        meta_widget = QWidget()
        meta_layout = QVBoxLayout(meta_widget)
        meta_layout.setContentsMargins(0, 8, 0, 0)
        self.meta_search = QLineEdit()
        self.meta_search.setPlaceholderText("Search all metadata…")
        self.meta_search.textChanged.connect(self.filter_metadata)
        self.meta_search.returnPressed.connect(lambda: self.navigate_metadata(1))
        self.meta_previous = QPushButton("Previous")
        self.meta_next = QPushButton("Next")
        self.meta_previous.clicked.connect(lambda: self.navigate_metadata(-1))
        self.meta_next.clicked.connect(lambda: self.navigate_metadata(1))
        self.meta_match_label = QLabel("0/0")
        self.meta_match_label.setObjectName("muted")
        self.meta_matches = []
        self.meta_match_index = -1
        search_row = QHBoxLayout()
        search_row.setSpacing(5)
        search_row.addWidget(self.meta_search, 1)
        search_row.addWidget(self.meta_match_label)
        for button in (self.meta_previous, self.meta_next):
            button.setStyleSheet("padding: 5px 7px;")
            button.setEnabled(False)
            search_row.addWidget(button)
        meta_layout.addLayout(search_row)
        self.meta_tree = QTreeWidget()
        self.meta_tree.setHeaderLabels(["Field", "Value"])
        self.meta_tree.setTextElideMode(Qt.TextElideMode.ElideMiddle)
        self.meta_tree.setColumnWidth(0, 270)
        meta_layout.addWidget(self.meta_tree)
        tabs.addTab(meta_widget, "All metadata")
        self.tabs = tabs
        right_layout.addWidget(tabs, 1)
        self.trace_button = QPushButton("View ROI traces…")
        self.trace_button.clicked.connect(self.open_trace)
        self.trace_button.setEnabled(False)
        right_layout.addWidget(self.trace_button)
        self.details_splitter.addWidget(right)
        self.details_splitter.setSizes([370, 300])
        splitter.addWidget(self.details_splitter)
        # One recording list and one shared image/metadata detail panel.
        splitter.setSizes([535, 465])
        outer.addWidget(splitter, 1)
        bottom = QHBoxLayout()
        self.status = QLabel("Ready")
        self.status.setMinimumWidth(0)
        self.status.setSizePolicy(QSizePolicy.Policy.Ignored,QSizePolicy.Policy.Preferred)
        bottom.addWidget(self.status, 1)
        self.progress = QProgressBar()
        self.progress.setFixedWidth(180)
        policy=self.progress.sizePolicy();policy.setRetainSizeWhenHidden(True);self.progress.setSizePolicy(policy)
        self.progress.hide()
        bottom.addWidget(self.progress)
        self.cancel_button = QPushButton("Cancel")
        policy=self.cancel_button.sizePolicy();policy.setRetainSizeWhenHidden(True);self.cancel_button.setSizePolicy(policy)
        self.cancel_button.hide()
        self.cancel_button.clicked.connect(self.cancel_operation)
        bottom.addWidget(self.cancel_button)
        outer.addLayout(bottom)
        self.setCentralWidget(central)
        self.image_timer = QTimer(self)
        self.image_timer.setSingleShot(True)
        self.image_timer.setInterval(100)
        self.image_timer.timeout.connect(self.load_image)
        file_menu = self.menuBar().addMenu("File")
        action = QAction("Open…", self)
        action.setShortcut(QKeySequence.StandardKey.Open)
        action.triggered.connect(self.choose_file)
        file_menu.addAction(action)
        export_action = QAction("Export selected…", self)
        export_action.triggered.connect(self.export_selected)
        file_menu.addAction(export_action)
        clean_action = QAction("Clean orphaned temporary copies…", self)
        clean_action.triggered.connect(self.cleanup_previous_copies)
        file_menu.addAction(clean_action)
        self.tools_menu = self.menuBar().addMenu("Tools")
        help_menu = self.menuBar().addMenu("Help")
        about = QAction(f"About {APP_NAME}", self)
        about.triggered.connect(lambda: QMessageBox.about(self, APP_NAME, f"{DISPLAY_NAME}\nFemtonics recording browser and exporter\n\nMES 8.4 and 8.6 Line recordings tested.\nMES 8.6 Chessboard and MES 8.4 Z-stack tested.\nLegacy Chessboard and Ribbon remain experimental.\nMulticube is inspectable; scientific export is unsupported.\nTemporary copy is on by default. Direct mode reads originals. Original comment writes require explicit confirmation."))
        help_menu.addAction(about)

    def start_worker(self, function, receive, error=None, *, autostart=True):
        worker = Worker(function)
        self.workers.add(worker)
        worker.gui_callbacks=GuiCallbacks(self,worker,receive,error)
        worker.signals.result.connect(worker.gui_callbacks.result)
        worker.signals.error.connect(worker.gui_callbacks.failed)
        worker.signals.finished.connect(worker.gui_callbacks.done)
        if autostart:
            self.pool.start(worker)
        return worker

    def busy(self, text):
        self.status.setText(text)
        self.progress.setValue(0)
        self.progress.show()
        self.cancel_button.show()

    def update_progress(self, number, text):
        self.status.setText(text)
        self.progress.setValue(number)

    def finish_busy(self):
        self.progress.hide()
        self.cancel_button.hide()

    def show_error(self, message):
        self.finish_busy()
        self.status.setText(message)
        QMessageBox.warning(self, APP_NAME, message)

    def cleanup_previous_copies(self):
        if self._closing:return
        if self.cleanup_worker is not None:
            return
        def receive(removed):
            if removed:
                self.status.setText(f"Removed {len(removed)} orphaned temporary cop{'y' if len(removed) == 1 else 'ies'} from a previous run")
        worker = self.start_worker(lambda cancel, progress: cleanup_stale_snapshots(cancel=cancel), receive,
                                   lambda message: self.status.setText(f"Temporary-copy cleanup skipped: {message}"))
        self.cleanup_worker = worker
        worker.gui_callbacks.finished_callbacks.append(lambda: setattr(self, "cleanup_worker", None))

    def choose_file(self):
        files, _ = QFileDialog.getOpenFileNames(self, "Open Femtonics recordings", self.settings.value("last_folder", str(Path.home())), "Femtonics recordings (*.mesc);;All files (*)")
        self.open_files(files)

    def open_file(self, file):
        self.open_files([file])

    @staticmethod
    def unit_key(unit):
        return (Path(unit.source_file or unit.file).resolve(), unit.path)

    def open_files(self, files):
        if self.comment_worker or self.export_worker or self.deleting:
            return
        for file in files:
            source = Path(file).expanduser().resolve()
            if source in self.snapshot_by_source:
                self.select_source(source)
            elif source != self.loading_source and source not in self.open_queue:
                self.open_queue.append(source)
        self.start_next_open()

    def start_next_open(self):
        if self.deleting or self.index_worker is not None or not self.open_queue:
            return
        source = self.open_queue.pop(0)
        self.loading_source = source
        loader = Snapshot if self.temporary_copy.isChecked() else DirectFile
        self.busy(f"Opening {source.name}…")
        worker = self.start_worker(lambda cancel, progress: loader(source, cancel, progress),
                                   lambda holder: self.receive_snapshot(source, holder))
        self.index_worker = worker
        worker.signals.progress.connect(self.update_progress)
        worker.signals.finished.connect(self.open_finished)

    def open_finished(self):
        self.index_worker = None
        self.loading_source = None
        self.finish_busy()
        self.start_next_open()

    def receive_snapshot(self, source, snapshot):
        if source in self.snapshot_by_source:
            snapshot.close()
            return
        self.snapshots.append(snapshot)
        self.snapshot_by_source[source] = snapshot
        self.file_units[source] = snapshot.units
        self.units.extend(snapshot.units)
        self.snapshot = snapshot
        self.settings.setValue("last_folder", str(source.parent))
        self.rebuild_tree(preferred_source=source)
        self.status.setText(f"{sum(not u.background for u in self.units)} recordings · {sum(u.background for u in self.units)} background / auxiliary units")

    def select_source(self, source):
        for unit in self.file_units.get(source, []):
            item = self.unit_items.get(self.unit_key(unit))
            if item is not None and not item.isHidden() and not item.parent().isHidden():
                self.tree.setCurrentItem(item)
                return

    def source_for_item(self, item):
        if item is None:
            return None
        unit = item.data(0, Qt.ItemDataRole.UserRole)
        if unit is not None:
            return self.unit_key(unit)[0]
        while item.parent() is not None:
            item = item.parent()
        return next((source for source, root in self.file_items.items() if root is item), None)

    def show_source_menu(self, position):
        item = self.tree.itemAt(position)
        source = self.source_for_item(item)
        if source is None:
            return
        if item.data(0, Qt.ItemDataRole.UserRole) is not None and not item.isSelected():
            self.tree.clearSelection()
            self.tree.setCurrentItem(item)
            item.setSelected(True)
        menu = self.create_source_menu(source)
        menu.exec(self.tree.viewport().mapToGlobal(position))

    def create_source_menu(self, source):
        menu = QMenu(self.tree)
        if self.selected_units():
            delete = menu.addAction("Delete selected trials…")
            delete.setEnabled(self.edit_comments.isChecked() and not self.deleting and all(not u.background for u in self.selected_units()))
            delete.setToolTip("Enable editing first. Deletion requires confirmation that the original files are closed in Femtonics.")
            delete.triggered.connect(self.confirm_delete_trials)
            menu.addSeparator()
        menu.addAction(f"Close {source.name}").triggered.connect(lambda: self.close_source(source))
        return menu

    def confirm_delete_trials(self):
        if not self.edit_comments.isChecked():
            return
        selected = self.selected_units()
        if not selected or any(u.background for u in selected):
            return
        if self.deleting or self.export_worker or self.comment_worker or self.index_worker:
            QMessageBox.information(self, "File is busy", "Wait for the current file operation to finish before deleting trials.")
            return
        grouped = {}
        for unit in selected:
            grouped.setdefault(self.unit_key(unit)[0], []).append(unit.path)
        details = "\n".join(f"{self.unit_key(u)[0].name}: {u.path} — {u.comment or '(no comment)'}" for u in selected)
        answer = QMessageBox.warning(self, "Delete trials from original recordings",
            f"Permanently delete {len(selected)} selected trial{'s' if len(selected) != 1 else ''} from {len(grouped)} original .mesc file{'s' if len(grouped) != 1 else ''}?\n\n"
            "Stop acquisition and close these files in Femtonics and every other program. Keep them closed until deletion finishes.\n\n"
            "Background/reference units are retained. Trial IDs are not renumbered; file size may stay unchanged until repacked in MES. "
            "A recovery copy is removed after verification, or retained if the operation fails. Unsaved comments on deleted trials are discarded.\n\n"
            + details + "\n\nConfirm that the originals are closed and delete now?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel, QMessageBox.StandardButton.Cancel)
        if answer != QMessageBox.StandardButton.Yes:
            return
        self.deleting = True
        self.image_timer.stop()
        self.selection_token += 1
        self.image_token += 1
        self.tree.setEnabled(False)
        self.open_button.setEnabled(False)
        self.export_button.setEnabled(False)
        self.save_comments_button.setEnabled(False)
        for dialog in list(self.trace_dialogs):
            if self.unit_key(dialog.unit)[0] in grouped:
                dialog.close()
                self.trace_dialogs.remove(dialog)
        for worker in list(self.workers):
            worker.cancel.set()
        self.pool.waitForDone()
        QCoreApplication.processEvents()
        holders = {source: self.snapshot_by_source[source] for source in grouped}
        self.last_deletion_result = None
        self.busy("Preparing trial deletion…")
        def run(cancel, progress):
            result = TrialDeletionResult()
            for number, (source, paths) in enumerate(grouped.items()):
                if cancel.is_set():
                    result.cancelled = True
                    break
                try:
                    units = delete_trials(holders[source], paths, cancel,
                                          lambda n, text: progress(round((number+n/100)*100/len(grouped)), text))
                    result.outcomes.append(TrialDeletionOutcome(source, units, tuple(paths)))
                except CancelledError:
                    result.cancelled = True
                    break
                except Exception as exc:
                    result.outcomes.append(TrialDeletionOutcome(source, error=str(exc)))
            result.cancelled = result.cancelled or cancel.is_set()
            return result
        worker = self.start_worker(run, self.receive_deletions)
        self.delete_worker = worker
        worker.signals.progress.connect(self.update_progress)
        def finished():
            self.delete_worker = None
            self.deleting = False
            self.finish_busy()
            self.tree.setEnabled(True)
            self.open_button.setEnabled(True)
            self.selection_changed()
            active = self.snapshot.source if self.snapshot is not None else None
            self.save_comments_button.setEnabled(any(key[0] == active for key in self.pending_comments))
            self.start_next_open()
        worker.gui_callbacks.finished_callbacks.append(finished)

    def receive_deletions(self, result):
        self.last_deletion_result = result
        sources = {outcome.source for outcome in result.outcomes}
        self.units = [u for u in self.units if self.unit_key(u)[0] not in sources]
        errors = []
        for outcome in result.outcomes:
            if outcome.error:
                holder = self.snapshot_by_source.pop(outcome.source)
                self.snapshots.remove(holder)
                try:
                    holder.close()
                except OSError as exc:
                    errors.append(f"Temporary-copy cleanup: {exc}. Retry File → Clean orphaned temporary copies after closing the app.")
                self.file_units.pop(outcome.source)
                if self.snapshot is holder:
                    self.snapshot = None
                errors.append(f"{outcome.source.name}: {outcome.error}\nThis file was closed in MESC Hacker; reopen it after resolving the error.")
            else:
                self.file_units[outcome.source] = outcome.units
                self.units.extend(outcome.units)
                for path in outcome.deleted:
                    self.pending_comments.pop((outcome.source, path), None)
                for unit in outcome.units:
                    key = self.unit_key(unit)
                    if key in self.pending_comments:
                        unit.comment = self.pending_comments[key]
        if self.current_unit and self.unit_key(self.current_unit)[0] in sources:
            self.current_unit = None
            self.images = {}
            self.image_item.clear()
            for overlay in self.overlays:
                self.plot.removeItem(overlay)
            self.overlays.clear()
            self.summary.clear()
            self.meta_tree.clear()
            self.filter_metadata()
            self.trace_button.setEnabled(False)
            self.preview_title.setText("Reference field of view")
        self.pending_trace_path = None
        self.items = {}
        self.rebuild_tree()
        count = sum(len(outcome.deleted) for outcome in result.outcomes)
        self.status.setText(f"{'Cancelled · ' if result.cancelled else ''}{count} trials deleted and verified" + (f" · {len(errors)} file errors" if errors else ""))
        if errors:
            QMessageBox.warning(self, "Trial deletion results", "\n\n".join(errors))

    def close_source(self, source):
        """Release one file only after its readers and trace windows have stopped."""
        source = Path(source).resolve()
        holder = self.snapshot_by_source.get(source)
        if holder is None:
            return False
        if self.deleting or self.export_worker or self.comment_worker or self.index_worker:
            QMessageBox.information(self, "File is busy", "Wait for loading, export, or comment saving to finish (or cancel it) before closing this file.")
            return False
        edits = [key for key in self.pending_comments if key[0] == source]
        if edits and QMessageBox.question(self, "Unsaved comments",
                f"Close {source.name} and discard its {len(edits)} unsaved comment edit{'s' if len(edits) != 1 else ''}?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No) != QMessageBox.StandardButton.Yes:
            return False
        self.image_timer.stop()
        self.selection_token += 1
        self.image_token += 1
        for dialog in list(self.trace_dialogs):
            if self.unit_key(dialog.unit)[0] == source:
                dialog.close()  # Its closeEvent cancels and joins its own readers.
                self.trace_dialogs.remove(dialog)
        for worker in list(self.workers):
            worker.cancel.set()
        self.pool.waitForDone()
        QCoreApplication.processEvents()  # Drain queued worker signals before deleting their source.
        try:
            removed = cleanup_backups(holder)
        except OSError:
            removed = []  # Recovery data is retained if it cannot be verified.
        try:
            retained = comment_backups(source)
        except OSError:
            retained = []
        try:
            holder.close()
        except OSError as exc:
            QMessageBox.warning(self, "Temporary copy retained", f"The file was closed, but its temporary copy could not be deleted:\n{exc}")
        self.snapshots.remove(holder)
        self.snapshot_by_source.pop(source)
        self.file_units.pop(source)
        self.units = [unit for unit in self.units if self.unit_key(unit)[0] != source]
        for key in edits:
            self.pending_comments.pop(key, None)
        if self.pending_trace_path and self.pending_trace_path[0] == source:
            self.pending_trace_path = None
        if self.current_unit and self.unit_key(self.current_unit)[0] == source:
            self.current_unit = None
            self.images = {}
            self.image_item.clear()
            for overlay in self.overlays:
                self.plot.removeItem(overlay)
            self.overlays.clear()
            self.summary.clear()
            self.meta_tree.clear()
            self.filter_metadata()
            self.trace_button.setEnabled(False)
            self.preview_title.setText("Reference field of view")
            self.preview_hint.setText("Select a recording to preview it.")
            self.preview_hint.show()
        if self.snapshot is holder:
            self.snapshot = None
        self.items = {}
        self.rebuild_tree()
        if not self.file_units:
            self.selection_label.setText("Open a recording file to begin")
            self.export_button.setEnabled(False)
            self.save_comments_button.setEnabled(False)
        release = "temporary copy removed" if isinstance(holder, Snapshot) else "direct-read handle released"
        self.status.setText(f"Closed {source.name}; {release}" +
                            (f"; {len(removed)} verified recovery backup{'s' if len(removed) != 1 else ''} removed" if removed else "") +
                            (f"; {len(retained)} unverified recovery backup{'s' if len(retained) != 1 else ''} retained" if retained else ""))
        return True

    def rebuild_tree(self, *_, preferred_source=None):
        current = self.tree.currentItem()
        current_unit = current.data(0, Qt.ItemDataRole.UserRole) if current else None
        selected = {self.unit_key(unit) for unit in self.selected_units()}
        current_key = self.unit_key(current_unit) if current_unit else None
        self.tree.blockSignals(True)
        self.tree.clear()
        self.unit_items = {}
        self.file_items = {}
        grouped = self.show_background.isChecked()
        duplicate_names = Counter(source.name.casefold() for source in self.file_units)
        for source, units in self.file_units.items():
            label = f"{source.name} — {source.parent.name}" if duplicate_names[source.name.casefold()] > 1 else source.name
            root = QTreeWidgetItem(self.tree, [label])
            root.setFirstColumnSpanned(True)
            root.setFlags(root.flags() & ~Qt.ItemFlag.ItemIsSelectable)
            root.setToolTip(0, str(source))
            root.setExpanded(True)
            self.file_items[source] = root
            sessions = {}
            for unit in units:
                # Without auxiliary units, do not spend a row on MSession_0:
                # measurement units sit directly beneath their source file.
                if grouped or unit.background:
                    if unit.session not in sessions:
                        group = QTreeWidgetItem(root, [f"MSession_{unit.session}"])
                        group.setFlags(group.flags() & ~Qt.ItemFlag.ItemIsSelectable)
                        group.setExpanded(True)
                        sessions[unit.session] = group
                    parent = sessions[unit.session]
                else:
                    parent = root
                interval = unit.interval_s
                duration = unit.duration_s
                item = QTreeWidgetItem(parent, [f"MUnit_{unit.unit}", " ".join(unit.comment.split()), unit.mode,
                    f"{1/interval:,.1f} Hz" if interval else "—",
                    f"{duration:.3f} s" if duration is not None else "—"])
                item.setFlags(item.flags() | Qt.ItemFlag.ItemIsEditable)
                item.setToolTip(1, unit.comment)
                item.setData(0, Qt.ItemDataRole.UserRole, unit)
                item.setToolTip(0, f"{source}\n{unit.path}\n{unit.comment}")
                self.unit_items[self.unit_key(unit)] = item
        self.filter_units()
        for key in selected:
            item = self.unit_items.get(key)
            if item is not None and not item.isHidden() and not item.parent().isHidden():
                item.setSelected(True)
        target = None
        if preferred_source is not None:
            target = next((self.unit_items[self.unit_key(u)] for u in self.file_units[preferred_source]
                           if self.unit_key(u) in self.unit_items and not self.unit_items[self.unit_key(u)].isHidden()), None)
        if target is None and current_key is not None:
            target = self.unit_items.get(current_key)
            if target is not None and (target.isHidden() or target.parent().isHidden()):
                target = None
        if target is None:
            target = next((item for item in self.unit_items.values() if not item.isHidden() and not item.parent().isHidden()), None)
        if target is not None:
            self.tree.setCurrentItem(target)
        self.tree.blockSignals(False)
        if not self.file_units:
            self.file_label.setText("Femtonics recordings · browse, inspect and export")
        elif len(self.file_units) == 1:
            self.file_label.setText(next(iter(self.file_units)).name)
        else:
            self.file_label.setText(f"{len(self.file_units)} recording files open")
        self.file_label.setToolTip("\n".join(str(source) + (" · temporary copy" if isinstance(self.snapshot_by_source[source], Snapshot) else " · direct reads") for source in self.file_units))
        self.selection_changed()

    def filter_units(self, *_):
        text = self.search.text().casefold()
        for key, item in self.unit_items.items():
            unit = item.data(0, Qt.ItemDataRole.UserRole)
            visible = (self.show_background.isChecked() or not unit.background) and text in (unit.title+unit.mode+unit.path+key[0].name).casefold()
            item.setHidden(not visible)
            if not visible:
                item.setSelected(False)
        for root in self.file_items.values():
            for j in range(root.childCount()):
                child = root.child(j)
                if child.data(0, Qt.ItemDataRole.UserRole) is None:
                    child.setHidden(all(child.child(k).isHidden() for k in range(child.childCount())))
            root.setHidden(all(root.child(j).isHidden() for j in range(root.childCount())))

    def selected_units(self):
        return [item.data(0, Qt.ItemDataRole.UserRole) for item in self.tree.selectedItems() if item.data(0, Qt.ItemDataRole.UserRole) is not None and not item.isHidden()]

    def selection_changed(self, *_):
        if self.deleting:
            return
        selected = self.selected_units()
        self.selection_label.setText(f"{len(selected)} selected · Ctrl / ⌘ click for multiple")
        self.export_button.setEnabled(bool(selected) and self.export_worker is None)
        item = self.tree.currentItem()
        unit = item.data(0, Qt.ItemDataRole.UserRole) if item else None
        if not unit or not selected:
            return
        source = self.unit_key(unit)[0]
        self.snapshot = self.snapshot_by_source[source]
        self.items = {u.path: self.unit_items[self.unit_key(u)] for u in self.file_units[source]}
        self.save_comments_button.setEnabled(any(key[0] == source for key in self.pending_comments))
        if self.current_unit and self.current_unit.path == unit.path and self.current_unit.file == unit.file:
            return
        if self.selection_worker:
            self.selection_worker.cancel.set()
        self.selection_token += 1
        self.image_token += 1
        token = self.selection_token
        self.current_unit = None
        self.images = {}
        self.trace_button.setEnabled(False)
        self.preview_title.setText("Loading recording…")
        self.selection_worker = self.start_worker(lambda cancel, progress: self.load_unit_for_selection(unit, cancel), lambda result: self.receive_unit(token, result))

    def load_unit_for_selection(self, unit, cancel):
        return load_unit(unit, cancel)

    def receive_unit(self, token, unit):
        if token != self.selection_token:
            return
        key = self.unit_key(unit)
        if key in self.pending_comments:
            unit.comment = self.pending_comments[key]
        unit.attributes["Comment"] = unit.comment
        if unit.metadata:
            unit.metadata["recording"]["attributes"]["Comment"] = unit.comment
        self.current_unit = unit
        self.preview_title.setText(unit.title)
        self.preview_title.setToolTip(unit.comment)
        self.trace_button.setEnabled(unit.viewer_capable)
        self.summary.clear()
        fields = [("Recording start", recording_start_time(unit.attributes)),
                  ("Scan mode", unit.mode), ("Recording", unit.path), ("Channels", ", ".join(c.name for c in unit.channels)),
                  ("Comment", unit.comment.strip() or "—")]
        if unit.layout:
            l = unit.layout
            fields += [("Stored image", f"{l.width} × {l.height} px"), ("Planes" if l.axis == "Z" else "Samples", f"{l.samples:,}")]
            if unit.interval_s and l.axis == "T":
                fields += [("Sampling rate" if unit.method == 6 else "Frame rate", f"{1/unit.interval_s:,.3f} Hz"), ("Duration", f"{l.samples*unit.interval_s:.6f} s")]
            if l.axis == "Z" and l.samples > 1:
                step = abs(float(unit.attributes.get("MaxZ", 0))-float(unit.attributes.get("MinZ", 0)))/(l.samples-1)
                fields.append(("Z step", f"{step:g} µm"))
        fields += [("Measurement ROIs", str(len(unit.measurement_rois))), ("Trace ROIs", str(len(unit.rois)))]
        if unit.viewport:
            v = unit.viewport
            fields += [("Reference FOV", f"{v.width_um:g} × {v.height_um:g} µm"),
                       ("Reference pixel", f"{v.width_um/v.width_px:.5g} × {v.height_um/v.height_px:.5g} µm/px")]
        fields += [("Motion correction", str(unit.metadata.get("recording", {}).get("attributes", {}).get("AOSettingsJSON", {}).get("isMotionCorrectionEnabled", "Unknown")))]
        if unit.motion_curves:
            fields.append(("Recorded RTMC", ", ".join(c.axis for c in unit.motion_curves) + " total corrections (µm)"))
        for c in unit.channels:
            fields.append((f"{c.name} conversion", f"raw × {c.scale:g} {c.offset:+g}"))
        for key, value in fields:
            node = QTreeWidgetItem(self.summary, [key, value])
            node.setToolTip(1, value)
        for r in unit.rois:
            row = QTreeWidgetItem(self.summary, [f"ROI{r.number} · {r.label}", f"{r.pixel_count} pixels · {r.source}"])
            y0, y1, x0, x1 = r.bounds
            for key, value in [("Size", f"{x1-x0} × {y1-y0} px"), ("Pixel scale", f"{r.pixel_size[0]:g} × {r.pixel_size[1]:g} µm/px"),
                               ("Absolute XYZ (µm)", ", ".join(f"{v:.3f}" for v in r.center)),
                               ("Relative XYZ (µm)", ", ".join(f"{v:.3f}" for v in r.center-unit.origin))]:
                QTreeWidgetItem(row, [key, value])
        self.summary.setRootIsDecorated(True)
        warnings = ([unit.error] if unit.error else []) + unit.warnings
        warnings = [w for w in warnings if not w.startswith('Read-only FemtoAPI snapshot.')]
        self.warning.setText("\n".join(warnings))
        self.warning.setVisible(bool(warnings))
        self.meta_tree.clear()
        self.add_metadata(self.meta_tree, unit.metadata)
        self.filter_metadata()
        # Keep values readable even with deeply nested, very long MES keys.
        # Middle elision preserves distinctive suffixes; hover reveals the key.
        self.meta_tree.setColumnWidth(0, min(320, max(200, self.meta_tree.viewport().width()-180)))
        show_frame = unit.method in (1, 2) and unit.layout is not None and unit.layout.samples > 1
        self.frame_row.setVisible(show_frame)
        self.frame_label.setText("Z plane" if unit.method == 2 else "Frame")
        for control in (self.frame_slider, self.frame_number):
            control.blockSignals(True)
            control.setRange(1, unit.layout.samples if unit.layout else 1)
            control.setValue(1)
            control.blockSignals(False)
        self.load_image(fit=True)
        if self.pending_trace_path == key:
            self.pending_trace_path = None
            self.open_trace()

    def add_metadata(self, parent, obj):
        items = obj.items() if isinstance(obj, dict) else enumerate(obj)
        for key, value in items:
            if isinstance(value, (dict, list)):
                node = QTreeWidgetItem(parent, [str(key), f"{len(value)} entries"])
                self.add_metadata(node, value)
            else:
                text = str(value)
                node = QTreeWidgetItem(parent, [str(key), text])
                node.setToolTip(0, str(key))
                node.setToolTip(1, text)

    def filter_metadata(self, *_):
        query = self.meta_search.text().strip().casefold()
        self.meta_matches = []
        self.meta_match_index = -1
        def visit(node):
            match = bool(query and query in (node.text(0)+" "+node.text(1)).casefold())
            node.setHidden(False)
            node.setExpanded(True)
            for column in range(2):
                node.setBackground(column, QBrush(QColor("#fff1b8")) if match else QBrush())
            if match:
                self.meta_matches.append(node)
            for i in range(node.childCount()):
                visit(node.child(i))
        for i in range(self.meta_tree.topLevelItemCount()):
            visit(self.meta_tree.topLevelItem(i))
        for button in (self.meta_previous, self.meta_next):
            button.setEnabled(bool(self.meta_matches))
        self.meta_match_label.setText(f"0/{len(self.meta_matches)}")
        if self.meta_matches:
            self.navigate_metadata(1)

    def navigate_metadata(self, direction):
        if not self.meta_matches:
            return
        self.meta_match_index = (self.meta_match_index+direction) % len(self.meta_matches)
        item = self.meta_matches[self.meta_match_index]
        self.meta_tree.setCurrentItem(item)
        self.meta_tree.scrollToItem(item, QAbstractItemView.ScrollHint.PositionAtCenter)
        self.meta_match_label.setText(f"{self.meta_match_index+1}/{len(self.meta_matches)}")

    def schedule_image(self, *_):
        self.image_timer.start()

    def load_image(self, fit=False):
        unit = self.current_unit
        if unit is None:
            return
        self.image_token += 1
        token = self.image_token
        frame = self.frame_number.value()-1
        def receive(images):
            if token != self.image_token:
                return
            self.images = images
            self.render_image()
            if fit:
                self.fit_image()
        self.start_worker(lambda cancel, progress: read_image(unit, ("UG", "UR"), frame, cancel=cancel), receive)

    def fit_image(self, *_):
        if self.image_item.image is not None:
            height, width = self.image_item.image.shape[:2]
            # Fit the image, not axes or labels; keep a minimal quiet border.
            self.plot.setRange(QRectF(0, 0, width, height), padding=0.01)

    def render_image(self, *_):
        unit = self.current_unit
        if unit is None:
            return
        for overlay in self.overlays:
            self.plot.removeItem(overlay)
        self.overlays.clear()
        selected = self.channel.currentIndex()
        names = ["UG", "UR"] if selected == 0 else ["UG" if selected == 1 else "UR"]
        active = {name: image for name, image in self.images.items() if name in names}
        if not active:
            self.image_item.clear()
            self.preview_hint.setText("No image is available for the selected channel.")
            self.preview_hint.show()
            return
        self.preview_hint.hide()
        shape = next(iter(active.values())).shape
        rgb = np.zeros((*shape, 3), dtype=np.uint8)
        for name, image in active.items():
            if image.shape != shape:
                continue
            lo, hi = np.percentile(image, [1, 100-self.contrast.value()/10])
            scaled = (np.clip((image-lo)/max(hi-lo, 1e-9), 0, 1)*255).astype(np.uint8)
            rgb[:, :, 1 if name == "UG" else 0] = scaled
        self.image_item.setImage(rgb, autoLevels=False, levels=(0, 255))
        viewport = unit.viewport
        self.plot.invertX(viewport.invert_x if viewport else False)
        self.plot.invertY(viewport.invert_y if viewport else False)
        reference = bool(unit.reference_path) or unit.method in (1, 2)
        if self.show_rois.isChecked() and viewport and reference:
            for roi in unit.measurement_rois:
                xy = project(viewport, roi.outline)
                if unit.method != 6:
                    xy = np.vstack([xy, xy[0]])
                item = pg.PlotDataItem(xy[:, 0], xy[:, 1], pen=pg.mkPen("#7dc8ff", width=1.7))
                self.plot.addItem(item)
                self.overlays.append(item)
            for roi in unit.rois:
                center = project(viewport, roi.center)[0]
                label = pg.TextItem(f"{roi.number}", color="#ffffff", anchor=(0.5, 1), fill=pg.mkBrush(15, 30, 45, 180))
                label.setPos(*center)
                self.plot.addItem(label)
                self.overlays.append(label)
                if roi.mask is not None:
                    xy = project(viewport, roi.coordinates[roi.mask])
                    stride = max(1, len(xy)//500)
                    area = unit.method != 6
                    item = pg.ScatterPlotItem(xy[::stride, 0], xy[::stride, 1], size=2 if area else 3, pen=None,
                                             brush=pg.mkBrush(255, 224, 114, 65 if area else 150))
                    self.plot.addItem(item)
                    self.overlays.append(item)
        source = unit.reference_path or unit.path
        self.canvas.setToolTip(f"{source}\nScroll to zoom · drag to pan · Fit to reset.\nBlue: measurement geometry · yellow: saved analysis pixels · labels: trace ROIs.\nExported FOV pixels match this display orientation; absolute XYZ coordinates are unchanged.")

    def open_trace(self, *args):
        if self.deleting:
            return
        if len(args) > 1 and args[1] == 1 and self.edit_comments.isChecked():
            return
        if args and isinstance(args[0], QTreeWidgetItem):
            requested = args[0].data(0, Qt.ItemDataRole.UserRole)
            if requested and (self.current_unit is None or self.unit_key(requested) != self.unit_key(self.current_unit)):
                self.pending_trace_path = self.unit_key(requested)
                return
        if not self.current_unit or not self.current_unit.viewer_capable:
            return
        dialog = TraceDialog(self.current_unit, self, settings=self.settings)
        self.trace_dialogs.append(dialog)
        dialog.show()

    def export_selected(self):
        if self.deleting or not self.selected_units() or self.export_worker is not None:
            return
        source = self.snapshot.source if self.snapshot is not None else None
        dialog = ExportDialog(self.selected_units(), self.export_directory(), self, self.settings, source)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.start_export(dialog.request())

    def export_directory(self):
        """Start beside the loaded file, unless this file has an explicit choice."""
        source = self.snapshot.source if self.snapshot is not None else None
        if source is None:
            return Path(self.settings.value("last_folder", str(Path.home())))
        saved = self.settings.value("export_folder", "")
        if saved and self.settings.value("export_source", "") == str(source):
            return Path(saved)
        return source.parent

    def start_export(self, request, show_result=True):
        if self.deleting:
            return
        self.busy("Starting export…")
        self.export_button.setEnabled(False)
        self.open_button.setEnabled(False)
        self.last_export_result = None
        worker = self.start_worker(lambda cancel, progress: export_batch(self.prepare_export_request(request, cancel), cancel, progress), lambda result: self.export_finished(result, request.directory, show_result))
        self.export_worker = worker
        worker.signals.progress.connect(self.update_progress)
        def finished():
            self.export_worker = None
            self.finish_busy()
            self.open_button.setEnabled(True)
            self.export_button.setEnabled(bool(self.selected_units()))
        worker.gui_callbacks.finished_callbacks.append(finished)

    def prepare_export_request(self, request, cancel):
        return request

    def export_finished(self, result, directory, show_result):
        self.last_export_result = result
        self.status.setText(f"{'Cancelled · ' if result.cancelled else ''}{len(result.files)} files exported to {directory}")
        if show_result:
            box = QMessageBox(self)
            box.setWindowTitle("Export results")
            box.setText(f"{'Export cancelled. ' if result.cancelled else ''}{len(result.files)} files written.")
            box.setInformativeText("\n".join(result.messages[:6]) or str(directory))
            box.setDetailedText("\n".join([str(p) for p in result.files]+result.messages))
            open_folder = box.addButton("Open folder", QMessageBox.ButtonRole.ActionRole)
            box.addButton(QMessageBox.StandardButton.Ok)
            box.exec()
            if box.clickedButton() == open_folder:
                QDesktopServices.openUrl(QUrl.fromLocalFile(str(directory)))

    def cancel_operation(self):
        worker = self.delete_worker or self.export_worker or self.index_worker
        if worker:
            if worker is self.index_worker:
                self.open_queue.clear()
            worker.cancel.set()
            self.status.setText("Cancelling…")

    def dragEnterEvent(self, event):
        if any(url.toLocalFile().lower().endswith(".mesc") for url in event.mimeData().urls()):
            event.acceptProposedAction()

    def dropEvent(self, event):
        self.open_files([url.toLocalFile() for url in event.mimeData().urls() if url.toLocalFile().lower().endswith(".mesc")])

    def closeEvent(self, event):
        if self.deleting or self.comment_worker:
            QMessageBox.information(self, "Saving recording", "Wait for the recording operation to finish before closing.")
            event.ignore()
            return
        if self.pending_comments and QMessageBox.question(self, "Unsaved comments", "Close and discard unsaved comment edits?", QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, QMessageBox.StandardButton.No) != QMessageBox.StandardButton.Yes:
            event.ignore()
            return
        self.image_timer.stop()
        self._closing = True
        self.open_queue.clear()
        for dialog in self.trace_dialogs:
            dialog.close()
        for worker in self.workers:
            worker.cancel.set()
        if self.workers:
            # Let bounded data jobs finish without blocking Qt (or destroying
            # their signal owners). Close again once callbacks retire the jobs.
            self.status.setText('Closing: waiting for the current data request to finish…')
            self.centralWidget().setEnabled(False)
            QTimer.singleShot(100, self.close)
            event.ignore()
            return
        QCoreApplication.processEvents()
        for snapshot in self.snapshots:
            snapshot.close()
        super().closeEvent(event)

    def toggle_comment_editing(self, enabled):
        self.tree.setEditTriggers((QAbstractItemView.EditTrigger.DoubleClicked | QAbstractItemView.EditTrigger.EditKeyPressed) if enabled else QAbstractItemView.EditTrigger.NoEditTriggers)
        self.save_comments_button.setVisible(enabled)

    def comment_changed(self, item, column):
        unit = item.data(0, Qt.ItemDataRole.UserRole)
        if column != 1 or unit is None:
            return
        if not self.edit_comments.isChecked():
            self.tree.blockSignals(True)
            item.setText(1, " ".join(unit.comment.split()))
            self.tree.blockSignals(False)
            return
        text = item.text(1)
        if "\x00" in text:
            self.tree.blockSignals(True)
            item.setText(1, unit.comment)
            self.tree.blockSignals(False)
            return
        unit.comment = text
        key = self.unit_key(unit)
        self.pending_comments[key] = text
        self.save_comments_button.setEnabled(True)
        self.status.setText("Comment edited in memory · original unchanged until Save comments…")
        if self.current_unit and self.unit_key(self.current_unit) == key:
            self.current_unit.comment = text
            self.receive_unit(self.selection_token, self.current_unit)

    def confirm_save_comments(self):
        if not self.edit_comments.isChecked() or self.deleting or not self.snapshot or not self.pending_comments or self.comment_worker:
            return
        source = self.snapshot.source
        edits = {path: text for (origin, path), text in self.pending_comments.items() if origin == source}
        if not edits:
            return
        answer = QMessageBox.warning(self, "Close the recording in Femtonics first",
            "This writes comments to the ORIGINAL .mesc file.\n\nStop acquisition and close this recording in Femtonics and every other program. Do not reopen it until saving finishes. A temporary recovery backup is removed after successful verification.\n\nConfirm that the original is closed and save now?",
            QMessageBox.StandardButton.Save | QMessageBox.StandardButton.Cancel, QMessageBox.StandardButton.Cancel)
        if answer != QMessageBox.StandardButton.Save:
            return
        snapshot = self.snapshot
        self.tree.setEnabled(False)
        self.open_button.setEnabled(False)
        self.save_comments_button.setEnabled(False)
        self.status.setText("Backing up original and saving comments…")
        def receive(backup):
            for path in edits:
                self.pending_comments.pop((source, path), None)
            self.status.setText("Comments saved and verified. Temporary backup removed.")
        worker = self.start_worker(lambda cancel, progress: save_comments(snapshot, edits, cancel), receive)
        self.comment_worker = worker
        def finished():
            self.comment_worker = None
            self.tree.setEnabled(True)
            self.open_button.setEnabled(True)
            active = self.snapshot.source if self.snapshot is not None else None
            self.save_comments_button.setEnabled(any(key[0] == active for key in self.pending_comments))
        worker.gui_callbacks.finished_callbacks.append(finished)
