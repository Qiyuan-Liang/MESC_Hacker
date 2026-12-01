# Mandatory: Do not modify ANY existing MES program, code, or installation file.
from __future__ import annotations

import math
from collections import OrderedDict

import numpy as np
from . import qt_setup
import pyqtgraph as pg
from PySide6.QtCore import QSettings, QThreadPool, QTimer, Qt
from PySide6.QtGui import QColor, QDoubleValidator, QIcon, QPixmap
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QComboBox, QDialog, QDoubleSpinBox, QFormLayout, QHBoxLayout,
                               QLabel, QListWidget, QListWidgetItem, QPushButton, QSlider, QSpinBox, QVBoxLayout, QWidget,
                               QAbstractSpinBox, QSizePolicy, QSplitter)

from .reader import check_cancel, iter_chunks, mean_traces
from .workers import Worker
from .motion import motion_envelope

MOTION_COLORS = {"X": "#bf5538", "Y": "#147d85", "Z": "#6656b8"}


class TraceCache:
    """Per-viewer bounded LRU of unfiltered ROI means, never raw image stacks.
    Accessed only by the viewer's single worker thread."""
    def __init__(self, budget=64*1024*1024, tile=4096):
        self.budget, self.tile = budget, tile
        self.entries = OrderedDict()
        self.bytes = 0

    def chunks(self, unit, channel, start, stop, cancel):
        for base in range(start//self.tile*self.tile, stop, self.tile):
            check_cancel(cancel)
            key = (channel.key, base)
            if key in self.entries:
                data = self.entries.pop(key)
                self.entries[key] = data
            else:
                end = min(base+self.tile, unit.layout.samples)
                data = np.concatenate([mean_traces(chunk, unit.rois) for _, chunk in
                                       iter_chunks(unit, channel, cancel, start=base, stop=end)])
                if data.nbytes <= self.budget:
                    while self.bytes+data.nbytes > self.budget and self.entries:
                        _, old = self.entries.popitem(last=False)
                        self.bytes -= old.nbytes
                    self.entries[key] = data
                    self.bytes += data.nbytes
            lo, hi = max(start, base), min(stop, base+len(data))
            yield lo, data[lo-base:hi-base]


def roi_color(index):
    # Stable golden-angle hues; varying lightness reduces similar neighbors.
    return QColor.fromHsvF((.53+index*.61803398875)%1, .72, .62+.13*(index%3)/2)


def default_line_width(logical_dpi):
    """Use one logical pixel on every display; do not scale by screen DPI."""
    return 1.0


class DurationSpinBox(QDoubleSpinBox):
    """Allow complete numeric entry before enforcing the recording's duration.

    QDoubleSpinBox normally rejects intermediate keystrokes above its maximum,
    making an otherwise valid duration impossible to type in some orders.
    """
    def validate(self, text, position):
        suffix = self.suffix()
        numeric = text[:-len(suffix)] if suffix and text.endswith(suffix) else text
        validator = getattr(self, "_typing_validator", None)
        if validator is None:
            validator = QDoubleValidator(0, 1e100, self.decimals(), self)
            self._typing_validator = validator
        validator.setDecimals(self.decimals())
        validator.setLocale(self.locale())
        state, _, _ = validator.validate(numeric, min(position, len(numeric)))
        return state, text, position


def averaged_chunks(unit, channel, start, stop, cancel, mode="off", average=1, cache=None):
    """Average original samples before display decimation. Rolling is trailing;
    block averages are anchored to sample zero, including the final partial bin."""
    n = max(1, int(average)) if mode != "off" else 1
    first_sample = (start//n*n if mode == "downsample" else max(0, start-n+1))
    last_sample = min(unit.layout.samples, math.ceil(stop/n)*n) if mode == "downsample" else stop
    tail = np.empty((0, len(unit.rois)))
    block_start = first_sample
    chunks = cache.chunks(unit, channel, first_sample, last_sample, cancel) if cache else (
        (first, mean_traces(chunk, unit.rois)) for first, chunk in iter_chunks(unit, channel, cancel, start=first_sample, stop=last_sample))
    for first, data in chunks:
        check_cancel(cancel)
        if n == 1:
            indices = np.arange(first, first+len(data))
            keep = indices >= start
            yield indices[keep], data[keep]
            continue
        combined = np.concatenate([tail, data])
        if mode == "downsample":
            full = len(combined)//n
            if full:
                values = combined[:full*n].reshape(full, n, -1).mean(axis=1)
                yield block_start + np.arange(full)*n + (n-1)/2, values
                block_start += full*n
            tail = combined[full*n:]
        else:
            end = np.arange(len(tail)+1, len(combined)+1)
            begin = np.maximum(0, end-n)
            prefix = np.vstack([np.zeros((1, combined.shape[1])), np.cumsum(combined, axis=0)])
            values = (prefix[end]-prefix[begin])/(end-begin)[:, None]
            indices = np.arange(first, first+len(data))
            keep = indices >= start
            yield indices[keep], values[keep]
            tail = combined[-(n-1):] if n > 1 else combined[:0]
    if mode == "downsample" and len(tail):
        yield np.array([block_start+(len(tail)-1)/2]), tail.mean(axis=0, keepdims=True)


def trace_envelope(unit, names, start, stop, cancel, max_bins=3000, mode="off", average=1, cache=None):
    """Min/max decimation follows optional T averaging; CSV exports are unchanged."""
    average = max(1, int(average))
    count = math.ceil(stop/average)-start//average if mode == "downsample" else stop-start
    step = max(1, math.ceil(count/max_bins))
    bins = math.ceil(count/step)
    output = {}
    positions = np.full(bins, np.inf)
    for channel in unit.channels:
        if channel.name not in names:
            continue
        low = np.full((bins, len(unit.rois)), np.inf)
        high = np.full_like(low, -np.inf)
        cursor = 0
        for samples, data in averaged_chunks(unit, channel, start, stop, cancel, mode, average, cache):
            indices = np.arange(cursor, cursor+len(data))//step
            if step == 1:
                low[cursor:cursor+len(data)] = data
                high[cursor:cursor+len(data)] = data
                positions[cursor:cursor+len(data)] = samples
            else:
                np.minimum.at(low, indices, data)
                np.maximum.at(high, indices, data)
                np.minimum.at(positions, indices, samples)
            cursor += len(data)
        output[channel.name] = np.stack([low, high], axis=1).reshape(-1, len(unit.rois))
    t = float(unit.attributes.get("T0InMs", 0))/1000 + positions*unit.interval_s
    if not output:
        return np.array([]), {}
    return np.repeat(t, 2), output


class TraceDialog(QDialog):
    @staticmethod
    def step_row(field, minus, plus):
        """Give numeric display controls the same input/step-button geometry."""
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(6)
        field.setButtonSymbols(QAbstractSpinBox.ButtonSymbols.NoButtons)
        row.addWidget(field, 1)
        for button in (minus, plus):
            button.setAutoDefault(False)
            button.setDefault(False)
            button.setFixedWidth(31)
            button.setMinimumHeight(field.sizeHint().height())
            button.setStyleSheet("QPushButton { padding: 2px; font-size: 15px; }")
            row.addWidget(button)
        return row

    def __init__(self, unit, parent=None, settings: QSettings | None = None):
        super().__init__(parent)
        self.unit = unit
        self.settings = settings
        self.setWindowTitle(f"ROI traces — {unit.title}")
        self.resize(1480, 560)
        self.pool = QThreadPool(self)
        self.pool.setMaxThreadCount(1)
        self.workers = set()
        self.current = None
        self.generation = 0
        self.data = None
        self.motion_data = {}
        self.motion_plot_curves = {}
        self.cache = TraceCache()
        self.curves = {}
        self.reload_pending = False
        self.closing = False
        self.line_width_customized = False
        self._setting_display_default = False
        self._screen_watch = False
        self.y_range_locked = False
        self.y_range_factor = 1.0
        self.sample_interval_s = unit.interval_s if unit.trace_capable else min(c.interval_s for c in unit.motion_curves)
        self.time_origin_s = float(unit.attributes.get("T0InMs", 0))/1000
        spans = [unit.layout.samples*unit.interval_s] if unit.trace_capable else []
        spans.extend(c.start_s+c.samples*c.interval_s-self.time_origin_s for c in unit.motion_curves)
        self.duration = max(self.sample_interval_s, *spans)
        outer = QVBoxLayout(self)
        header = QLabel(f"{unit.title}  •  {unit.mode}  •  {1/self.sample_interval_s:,.2f} Hz")
        header.setObjectName("heading")
        outer.addWidget(header)
        body = QHBoxLayout()
        controls = QWidget()
        form = QFormLayout(controls)
        form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.DontWrapRows)
        form.setLabelAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        self.view_mode = QComboBox()
        for title, mode, enabled in (("ROI traces", "roi", unit.trace_capable),
                                     ("3D-RTMC", "motion", bool(unit.motion_curves)),
                                     ("ROI + 3D-RTMC", "both", unit.trace_capable and bool(unit.motion_curves))):
            if enabled:
                self.view_mode.addItem(title, mode)
        self.view_mode.setToolTip("RTMC shows the recorded total correction in µm, at its own sampling rate.")
        form.addRow("View", self.view_mode)
        self.motion_axis_widget = QWidget()
        self.motion_axis_widget.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        self.motion_axis_label = QLabel("RTMC axes")
        axis_row = QHBoxLayout(self.motion_axis_widget)
        axis_row.setContentsMargins(0, 0, 0, 0)
        self.motion_axes = {}
        for axis in "XYZ":
            box = QCheckBox(axis)
            available = any(c.axis == axis for c in unit.motion_curves)
            box.setChecked(available)
            box.setEnabled(available)
            box.toggled.connect(self.plot_motion)
            axis_row.addWidget(box)
            self.motion_axes[axis] = box
        form.addRow(self.motion_axis_label, self.motion_axis_widget)
        self.channels = {}
        self.channel_widget = QWidget()
        self.channel_widget.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        channel_row = QHBoxLayout(self.channel_widget)
        channel_row.setContentsMargins(0, 0, 0, 0)
        for c in unit.channels:
            if c.name in ("UG", "UR"):
                box = QCheckBox(c.name)
                box.setChecked(c.name == "UG" or not any(ch.name == "UG" for ch in unit.channels))
                box.toggled.connect(self.schedule)
                self.channels[c.name] = box
                channel_row.addWidget(box)
        form.addRow("Channels", self.channel_widget)
        self.roi_list = QListWidget()
        self.roi_list.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.roi_list.setToolTip("Click one ROI; Ctrl/Command-click or Shift-click to select several.")
        for i, r in enumerate(unit.rois):
            item = QListWidgetItem(f"ROI{r.number}  ·  {r.pixel_count} pixels")
            item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsUserCheckable)
            swatch = QPixmap(12, 12)
            swatch.fill(roi_color(i))
            item.setIcon(QIcon(swatch))
            self.roi_list.addItem(item)
        if self.roi_list.count():
            self.roi_list.setCurrentRow(0)
        self.roi_list.itemSelectionChanged.connect(self.plot)
        self.roi_list.setMinimumHeight(75)
        self.roi_list.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        form.addRow(self.roi_list)
        self.slider = QSlider(Qt.Orientation.Horizontal)
        self.slider.setRange(0, 10000)
        self.slider.setToolTip("Move the visible time window through the recording.")
        self.slider.valueChanged.connect(self.slide)
        form.addRow(self.slider)
        self.window = DurationSpinBox()
        self.window.setDecimals(7)
        self.window.setRange(self.sample_interval_s, self.duration)
        self.window.setValue(min(1, self.duration))
        self.window.setSuffix(" s")
        self.window.setKeyboardTracking(False)
        self.window.setToolTip("Enter any duration from one sample to the recording length; press Enter to apply.")
        self.window.valueChanged.connect(self.window_changed)
        self.x_minus = QPushButton("−")
        self.x_plus = QPushButton("+")
        self.x_minus.setToolTip("Shorter time window (÷1.3)")
        self.x_plus.setToolTip("Longer time window (×1.3)")
        self.x_minus.clicked.connect(lambda: self.scale_window(False))
        self.x_plus.clicked.connect(lambda: self.scale_window(True))
        form.addRow("Window", self.step_row(self.window, self.x_minus, self.x_plus))
        self.y_range = QDoubleSpinBox()
        self.y_range.setDecimals(3)
        self.y_range.setRange(0.001, 1_000_000_000)
        self.y_range.setValue(1.0)
        self.y_range.setToolTip("Total visible intensity span; centered automatically on the selected traces.")
        self.y_range.valueChanged.connect(self.y_range_changed)
        self.y_minus = QPushButton("−")
        self.y_plus = QPushButton("+")
        self.y_minus.setToolTip("Narrower intensity range (÷1.3), centered on visible traces")
        self.y_plus.setToolTip("Wider intensity range (×1.3), centered on visible traces")
        self.y_minus.clicked.connect(lambda: self.scale_y(False))
        self.y_plus.clicked.connect(lambda: self.scale_y(True))
        form.addRow("Y range", self.step_row(self.y_range, self.y_minus, self.y_plus))
        self.start = QDoubleSpinBox()
        self.start.setDecimals(4)
        self.start.setRange(0, max(0, self.duration-self.window.value()))
        self.start.setSuffix(" s")
        self.start.setButtonSymbols(QAbstractSpinBox.ButtonSymbols.NoButtons)
        self.start.valueChanged.connect(self.start_changed)
        form.addRow("Start", self.start)
        self.average_mode = QComboBox()
        self.average_mode.addItem("Off", "off")
        self.average_mode.addItem("Rolling mean", "rolling")
        self.average_mode.addItem("Downsample mean", "downsample")
        self.average_mode.setCurrentIndex(1)
        self.average_mode.currentIndexChanged.connect(self.schedule)
        form.addRow("T average", self.average_mode)
        self.average_samples = QSpinBox()
        self.average_samples.setRange(0, 10000)
        self.average_samples.setSingleStep(1)
        self.average_samples.setValue(0)
        self.average_samples.setSpecialValueText("0 (off)")
        self.average_samples.setSuffix(" samples")
        self.average_samples.valueChanged.connect(self.schedule)
        self.average_minus = QPushButton("−")
        self.average_plus = QPushButton("+")
        self.average_minus.setToolTip("Reduce rolling/downsample average size; zero turns it off")
        self.average_plus.setToolTip("Increase average size by one sample")
        self.average_minus.clicked.connect(self.average_samples.stepDown)
        self.average_plus.clicked.connect(self.average_samples.stepUp)
        form.addRow("Average size", self.step_row(self.average_samples, self.average_minus, self.average_plus))
        self.line_width = QDoubleSpinBox()
        self.line_width.setDecimals(1)
        self.line_width.setRange(0.5, 8.0)
        self.line_width.setSingleStep(0.5)
        self.line_width.setValue(default_line_width(72))
        self.line_width.setSuffix(" px")
        self.line_width.setToolTip("Logical screen pixels. Display only; exports are unchanged.")
        self.line_width.valueChanged.connect(self.line_width_changed)
        self.width_minus = QPushButton("−")
        self.width_plus = QPushButton("+")
        self.width_minus.setToolTip("Thinner trace (−0.5 px)")
        self.width_plus.setToolTip("Thicker trace (+0.5 px)")
        self.width_minus.clicked.connect(self.line_width.stepDown)
        self.width_plus.clicked.connect(self.line_width.stepUp)
        form.addRow("Line width", self.step_row(self.line_width, self.width_minus, self.width_plus))
        controls.setMaximumWidth(275)
        body.addWidget(controls)
        self.graph = pg.PlotWidget(background="#ffffff")
        self.graph.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.graph.disableAutoRange()
        self.graph.setLabel("bottom", "Time", units="s")
        self.graph.setLabel("left", "Mean pixel intensity")
        self.legend = self.graph.addLegend(labelTextColor="#34475a", brush=pg.mkBrush(255, 255, 255, 230))
        for name in ("bottom", "left"):
            self.graph.getAxis(name).setTextPen("#617286")
            self.graph.getAxis(name).setPen("#c8d3dd")
        self.graph.showGrid(x=True, y=True, alpha=0.12)
        self.motion_graph = pg.PlotWidget(background="#ffffff")
        self.motion_graph.setLabel("bottom", "Time", units="s")
        self.motion_graph.setLabel("left", "RTMC", units="µm")
        self.motion_graph.setToolTip("Recorded total X/Y/Z correction in µm, at its native sampling interval.")
        self.motion_graph.showGrid(x=True, y=True, alpha=.12)
        self.motion_graph.addLegend(labelTextColor="#34475a", brush=pg.mkBrush(255, 255, 255, 230))
        for name in ("bottom", "left"):
            self.motion_graph.getAxis(name).setTextPen("#617286")
            self.motion_graph.getAxis(name).setPen("#c8d3dd")
        # Linked ranges alone are insufficient: unequal Y tick gutters shift
        # the on-screen X origin. Reserve the same gutter in both PlotItems.
        for plot in (self.graph, self.motion_graph):
            plot.getAxis("left").setWidth(72)
        self.plots = QSplitter(Qt.Orientation.Vertical)
        self.plots.setChildrenCollapsible(False)
        self.plots.addWidget(self.graph)
        self.plots.addWidget(self.motion_graph)
        self.plots.setSizes([330, 165])
        body.addWidget(self.plots, 1)
        outer.addLayout(body, 1)
        self.status = QLabel("Loading…")
        outer.addWidget(self.status)
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.setInterval(40)
        self.timer.timeout.connect(self.load)
        self.graph.scene().sigMouseMoved.connect(self.cursor)
        self.view_mode.currentIndexChanged.connect(self.update_view_mode)
        self.restore_visualization_settings()
        self.update_view_mode()
        self.schedule()

    def update_view_mode(self, *_):
        mode = self.view_mode.currentData()
        show_roi, show_motion = mode in ("roi", "both"), mode in ("motion", "both")
        self.graph.setVisible(show_roi)
        self.motion_graph.setVisible(show_motion)
        self.graph.showAxis("bottom", mode != "both")
        self.motion_graph.setXLink(self.graph if mode == "both" else None)
        self.motion_axis_widget.setVisible(show_motion)
        self.motion_axis_label.setVisible(show_motion)
        self.roi_list.setEnabled(show_roi)
        for box in self.channels.values():
            box.setEnabled(show_roi)
        for control in (self.y_range, self.y_minus, self.y_plus, self.average_mode):
            control.setEnabled(show_roi)
        self.schedule()

    def restore_visualization_settings(self):
        if self.settings is None:
            return
        def number(key, fallback):
            try:
                value = float(self.settings.value(f"trace_view/{key}", fallback))
                return value if math.isfinite(value) else fallback
            except (TypeError, ValueError):
                return fallback
        mode = str(self.settings.value("trace_view/average_mode", "rolling"))
        for index in range(self.average_mode.count()):
            if self.average_mode.itemData(index) == mode:
                self.average_mode.setCurrentIndex(index)
                break
        self.average_samples.setValue(int(number("average_samples", 0)))
        self.line_width.setValue(number("line_width_px", 1.0))
        self.window.setValue(number("window_s", self.window.value()))
        self.y_range_factor = float(np.clip(number("y_range_factor", 1.0), .001, 1000))
        self.y_range_locked = str(self.settings.value("trace_view/y_range_locked", "false")).lower() in ("true", "1")
        if self.y_range_locked:
            self.y_range.blockSignals(True)
            self.y_range.setValue(number("y_range", 1.0))
            self.y_range.blockSignals(False)

    def save_visualization_settings(self):
        if self.settings is None:
            return
        values = {
            "average_mode": self.average_mode.currentData(),
            "average_samples": self.average_samples.value(),
            "line_width_px": self.line_width.value(),
            "window_s": self.window.value(),
            "y_range_locked": self.y_range_locked,
            "y_range": self.y_range.value(),
            "y_range_factor": self.y_range_factor,
        }
        for name, value in values.items():
            self.settings.setValue(f"trace_view/{name}", value)
        self.settings.sync()

    def cursor(self, point):
        if self.graph.sceneBoundingRect().contains(point):
            p = self.graph.plotItem.vb.mapSceneToView(point)
            self.status.setText(f"Cursor: {p.x():.6f} s  ·  {p.y():.3f}")

    def slide(self, value):
        self.start.setValue(value/10000*max(0, self.duration-self.window.value()))

    def window_changed(self, *_):
        self.start.setMaximum(max(0, self.duration-self.window.value()))
        self.start_changed()

    def scale_window(self, increase):
        previous = self.window.value()
        target = min(self.duration, previous*1.3) if increase else max(self.sample_interval_s, previous/1.3)
        self.window.setValue(target)
        # A widened window must not leave the start beyond the available span.
        self.start.setValue(min(self.start.value(), max(0, self.duration-self.window.value())))

    def scale_y(self, increase):
        factor = 1.3 if increase else 1/1.3
        if self.y_range_locked:
            target = self.y_range.value()*factor
            self.y_range.setValue(float(np.clip(target, self.y_range.minimum(), self.y_range.maximum())))
        else:
            # Keep button-based zoom relative to each newly selected time window.
            self.y_range_factor = float(np.clip(self.y_range_factor*factor, .001, 1000))
            self.fit_y()

    def y_range_changed(self, *_):
        self.y_range_locked = True
        self.fit_y()

    def fit_y(self):
        if self.data is None:
            return
        _, values = self.data
        selected = [i for i in range(len(self.unit.rois)) if self.roi_list.item(i).isSelected()]
        active = [data[:, selected] for data in values.values() if selected and data.size]
        if not active:
            return
        minimum = min(float(np.nanmin(data)) for data in active)
        maximum = max(float(np.nanmax(data)) for data in active)
        center = (minimum+maximum)/2
        if not self.y_range_locked:
            span = max((maximum-minimum)*1.1, 2.0)*self.y_range_factor
            self.y_range.blockSignals(True)
            self.y_range.setValue(span)
            self.y_range.blockSignals(False)
        half = self.y_range.value()/2
        self.graph.setYRange(center-half, center+half, padding=0)

    def start_changed(self):
        self.slider.blockSignals(True)
        span = max(self.sample_interval_s, self.duration-self.window.value())
        self.slider.setValue(min(10000, round(self.start.value()/span*10000)))
        self.slider.blockSignals(False)
        self.schedule()

    def schedule(self, *_):
        if hasattr(self, "average_samples"):
            active = self.average_mode.currentData() != "off" and self.view_mode.currentData() in ("roi", "both")
            self.average_samples.setEnabled(active)
            self.average_minus.setEnabled(active)
            self.average_plus.setEnabled(active)
            duration_ms = self.average_samples.value()*self.sample_interval_s*1000
            self.average_samples.setToolTip("ROI averaging off" if self.average_samples.value() == 0 else f"{duration_ms:g} ms; applies to ROI intensity only")
        if hasattr(self, "timer"):
            self.generation += 1
            if self.current:
                self.current.cancel.set()
            self.timer.start()

    def load(self):
        if self.closing:
            return
        if self.workers:
            self.reload_pending = True
            return
        self.reload_pending = False
        token = self.generation
        names = tuple(k for k, v in self.channels.items() if v.isChecked())
        show_roi = self.view_mode.currentData() in ("roi", "both") and self.unit.trace_capable
        show_motion = self.view_mode.currentData() in ("motion", "both")
        start = min(self.unit.layout.samples-1, round(self.start.value()/self.unit.interval_s)) if show_roi else 0
        stop = min(self.unit.layout.samples, start+max(1, round(self.window.value()/self.unit.interval_s))) if show_roi else 0
        time_start = self.time_origin_s+self.start.value()
        time_stop = time_start+self.window.value()
        mode, average = self.average_mode.currentData(), max(1, self.average_samples.value())
        def read(cancel, progress):
            roi = trace_envelope(self.unit, names, start, stop, cancel, mode=mode, average=average, cache=self.cache) if show_roi else (np.array([]), {})
            motion = motion_envelope(self.unit, time_start, time_stop, cancel) if show_motion else {}
            return roi, motion
        worker = Worker(read)
        self.current = worker
        self.workers.add(worker)
        self.status.setText("Loading visible time window…")
        worker.signals.result.connect(lambda result: self.receive(token, result))
        worker.signals.error.connect(self.status.setText)
        def finished():
            self.workers.discard(worker)
            self.current = None
            if self.reload_pending and not self.closing:
                self.timer.start(0)
        worker.signals.finished.connect(finished)
        self.pool.start(worker)

    def receive(self, token, result):
        if self.closing or token != self.generation:
            return
        self.data, self.motion_data = result
        self.plot()
        self.status.setText("Drag to pan · scroll to zoom · double-click axes to fit")

    def plot(self, *_):
        if self.data is None:
            return
        t, values = self.data
        active = set()
        for name, data in values.items():
            for i, roi in enumerate(self.unit.rois):
                if not self.roi_list.item(i).isSelected():
                    continue
                color = roi_color(i)
                style = Qt.PenStyle.SolidLine if name == "UG" else Qt.PenStyle.DashLine
                key = (name, i)
                active.add(key)
                if key not in self.curves:
                    self.curves[key] = self.graph.plot(pen=pg.mkPen(color, width=self.line_width.value(), style=style), name=f"ROI{roi.number} {name}", antialias=False)
                self.curves[key].setData(t, data[:, i])
        for key in list(self.curves):
            if key not in active:
                self.graph.removeItem(self.curves.pop(key))
        self.legend.setVisible(len(active) <= 8)
        left = self.time_origin_s+self.start.value()
        self.graph.setXRange(left, left+self.window.value(), padding=0.01)
        self.fit_y()
        self.plot_motion()

    def plot_motion(self, *_):
        if not hasattr(self, "motion_graph"):
            return
        active = set()
        for axis, (times, values) in self.motion_data.items():
            if not self.motion_axes[axis].isChecked() or not len(times):
                continue
            active.add(axis)
            if axis not in self.motion_plot_curves:
                self.motion_plot_curves[axis] = self.motion_graph.plot(
                    pen=pg.mkPen(MOTION_COLORS[axis], width=self.line_width.value()), name=f"{axis} total", antialias=False)
            self.motion_plot_curves[axis].setData(times, values)
        for axis in list(self.motion_plot_curves):
            if axis not in active:
                self.motion_graph.removeItem(self.motion_plot_curves.pop(axis))
        if self.view_mode.currentData() == "motion":
            left = self.time_origin_s+self.start.value()
            self.motion_graph.setXRange(left, left+self.window.value(), padding=.01)
        self.motion_graph.enableAutoRange(axis="y", enable=True)

    def update_line_width(self, *_):
        for (name, i), curve in self.curves.items():
            style = Qt.PenStyle.SolidLine if name == "UG" else Qt.PenStyle.DashLine
            curve.setPen(pg.mkPen(roi_color(i), width=self.line_width.value(), style=style))
        for axis, curve in self.motion_plot_curves.items():
            curve.setPen(pg.mkPen(MOTION_COLORS[axis], width=self.line_width.value()))

    def line_width_changed(self, *_):
        if not self._setting_display_default:
            self.line_width_customized = True
        self.update_line_width()

    def apply_screen_line_width(self, screen):
        if self.line_width_customized or screen is None:
            return
        self._setting_display_default = True
        try:
            self.line_width.setValue(default_line_width(screen.logicalDotsPerInch()))
        finally:
            self._setting_display_default = False

    def showEvent(self, event):
        super().showEvent(event)
        handle = self.windowHandle()
        if handle is not None and not self._screen_watch:
            handle.screenChanged.connect(self.apply_screen_line_width)
            self._screen_watch = True
        self.apply_screen_line_width(self.screen())

    def closeEvent(self, event):
        self.save_visualization_settings()
        self.closing = True
        self.timer.stop()
        for worker in self.workers:
            worker.cancel.set()
        self.pool.waitForDone()
        self.cache.entries.clear()
        self.cache.bytes = 0
        self.data = None
        self.motion_data.clear()
        self.graph.clear()
        self.motion_graph.clear()
        self.curves.clear()
        self.motion_plot_curves.clear()
        super().closeEvent(event)
