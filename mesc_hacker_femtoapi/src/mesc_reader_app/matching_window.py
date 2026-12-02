"""Recorded-data preview and explicitly scoped, lazy live Match FOV workspace.

Mandatory: Do not modify ANY existing MES program, code, or installation file.
Settings and JSON/PNG/SVG reports belong to private project runtime directories.
MES Z and Thorlabs controls are standalone testers, outside this workspace.
"""
import json
from pathlib import Path
import uuid
import time

import numpy as np
from scipy import ndimage
from PySide6.QtCore import QThreadPool, QTimer, Qt, QSize, QRectF, Signal
from PySide6.QtGui import QPainter
from PySide6.QtSvg import QSvgGenerator
from PySide6.QtWidgets import (QCheckBox,QComboBox,QDialog,QDoubleSpinBox,QFileDialog,
    QFormLayout,QGroupBox,QHBoxLayout,QHeaderView,QLabel,QPushButton,
    QScrollArea,QSizePolicy,QSpinBox,QSplitter,QTableWidget,QTableWidgetItem,QVBoxLayout,QWidget,QToolButton,QPlainTextEdit,QMessageBox,QTextBrowser,QStyle,QButtonGroup,QRadioButton)
import pyqtgraph as pg
import pyqtgraph.exporters

from . import DISPLAY_NAME
from .alignment_preview import PreviewSettings, absolute_match_xyz, run_preview
from .models import CancelledError
from .workers import Worker
from .registration_source import fetch_pair, PROJECT_ROOT
from .match_qc import IterationReview


def match_stop_label(classification):
    return dict(ambiguous_xy_correspondence='XY alignment unconfirmed',
                weak_image_correspondence='Image correspondence unconfirmed').get(classification,'Z peak unconfirmed')


def load_cached_pair(directory):
    directory=Path(directory).resolve()
    if not directory.is_relative_to((PROJECT_ROOT/'runtime').resolve()):
        raise ValueError('Select a private project image cache')
    inputs=json.loads((directory/'inputs.json').read_text(encoding='utf-8'))
    arrays=[]
    for key in ('referenceExport','stackExport'):
        folder=Path(inputs[key]).resolve()
        if not folder.is_relative_to((PROJECT_ROOT/'runtime').resolve()):
            raise ValueError('Only private project image caches may be opened')
        manifest=json.loads((folder/'manifest.json').read_text())
        by_name={c['name']:c for c in manifest['channels']}
        paths=[(folder/by_name[n]['file']).resolve() for n in inputs['channels']]
        if any(not p.is_relative_to(folder) or p.suffix!='.npy' for p in paths):
            raise ValueError('Unexpected cached image path')
        value=np.stack([np.load(p,allow_pickle=False) for p in paths])
        arrays.append(value[:,0] if key=='referenceExport' else value)
    result=json.loads((directory/'result.json').read_text(encoding='utf-8'))
    return (*arrays,inputs,result,directory)


def calibrated_normalize(a):
    a=np.asarray(a,float);finite=np.isfinite(a)
    if not finite.any():return np.zeros_like(a)
    lo,hi=np.percentile(a[finite],[1,99.5])
    return np.where(finite,np.clip((a-lo)/max(hi-lo,1e-12),0,1),0)


def mes_setup_instruction(error):
    """Show the operator action without MATLAB's internal control identifiers."""
    code, _, message = error.partition(': ')
    if code in {'MESLIVE:StackTab', 'MESLIVE:StackTask', 'MESLIVE:NativeCapture', 'MESLIVE:NativeStackSettings', 'MESLIVE:NativeCompletion', 'MESLIVE:Focusing', 'MESLIVE:NotRunning', 'MESZ5:Busy',
                'MESLIVE:ModeRequired', 'MESBridge:NoMatlab', 'MESBridge:SessionCount', 'MESBridge:AutomationUnavailable'}:
        return message
    if code == 'MESZ5:Control' and any(tag in message for tag in ('vfAbsoluteObjective', 'vfAbsoluteFastZ', 'labelSumAbsolute')):
        return 'In MES, open AO Z-stack scan and tick Focusing. Keep Objective, FastZ and Sum visible.'
    return None


class CompactChartAxis(pg.AxisItem):
    """Limit short diagnostic axes to three readable major tick labels."""
    def tickSpacing(self,minVal,maxVal,size):
        span=abs(maxVal-minVal)
        if size>=80 or not np.isfinite(span) or span<=0:
            return super().tickSpacing(minVal,maxVal,size)
        base=10.**np.floor(np.log10(span/2))
        for factor in (1,2,5,10):
            step=base*factor
            count=np.floor(maxVal/step+1e-9)-np.ceil(minVal/step-1e-9)+1
            if 0<count<=3:return [(step,0.)]
        return [(base*10,0.)]


class FovMatchDialog(IterationReview,QDialog):
    iteration_ready=Signal(dict)
    hardware_event=Signal(dict)
    roi_match_ready=Signal(dict)
    roi_match_invalidated=Signal()
    close_accepted=Signal()

    def __init__(self,parent=None,reference_handle='',reference_title='',stack_options=(),identities=None,channel_names=(),reference_plane_index0=None,reference_loader=None):
        super().__init__(parent, Qt.WindowType.Window | Qt.WindowType.WindowSystemMenuHint |
                         Qt.WindowType.WindowMinMaxButtonsHint | Qt.WindowType.WindowCloseButtonHint)
        self.setWindowTitle(DISPLAY_NAME+' — Match FOV');self.resize(800,800)
        self.reference_handle=reference_handle;self.identities=identities or {}
        self.reference_plane_index0=reference_plane_index0
        self.job=None;self.data=None;self.raw_cache=None;self.rows=[];self.live_services=None
        self.checking_connections = False
        self.releasing_owner = False
        self.close_requested = False
        self.owner_released = False
        self.loading_rois = False
        self.display_mode='preview';self.live_result=None;self.live_visual=None;self.hardware_fault=False;self.service_reference_handle=None
        self.pool=QThreadPool(self);self.pool.setMaxThreadCount(1)
        self.iteration_ready.connect(self.update_iteration)
        self.hardware_event.connect(self.report_hardware_event)
        root=QVBoxLayout(self)
        self.banner=QLabel('RECORDED-DATA PREVIEW · No acquisition or movement · Iterations use virtual recentering')
        self.banner.setStyleSheet('background:#e8f3f4;color:#14565c;padding:9px;font-weight:600;')
        self.banner.setWordWrap(True);self.banner.hide()
        plane_label=f' · Z plane {reference_plane_index0+1}' if reference_plane_index0 is not None else ''
        self.reference_label=QLabel(f'Reference: {reference_handle} · {reference_title}{plane_label}')
        self.reference_label.setWordWrap(True)
        splitter=QSplitter();root.addWidget(splitter,1)
        left=QWidget();left_layout=QVBoxLayout(left)
        self.settings_panel=QWidget();settings_layout=QVBoxLayout(self.settings_panel);settings_layout.setContentsMargins(0,0,0,0)
        settings_layout.addWidget(self.reference_label)
        source=QGroupBox('Recorded-stack preview');form=self.form(source);self.preview_layout=form
        self.stack_combo=QComboBox();self.stack_combo.setMinimumContentsLength(15)
        self.stack_combo.setPlaceholderText('Not required for live Match FOV')
        same=reference_handle.split(',')[0]
        for h,t in sorted(stack_options,key=lambda p:(p[0].split(',')[0]!=same,tuple(map(int,p[0].split(','))))):
            self.stack_combo.addItem(h+' · '+t,h)
        if self.stack_combo.count():self.stack_combo.setCurrentIndex(0)
        form.addRow('Preview stack',self.stack_combo)
        self.cache_button=QPushButton('Load cached images…');self.cache_button.clicked.connect(self.choose_cache)
        form.addRow(self.cache_button)
        if reference_handle.startswith('capture:') and not stack_options:source.setVisible(False)
        routing=QGroupBox('Actuators');form=self.form(routing)
        self.xy_route=QComboBox();self.xy_route.addItems(['Thorlabs stage','AO XY'])
        self.z_route=QComboBox();self.z_route.addItems(['Objective Z','AO FastZ'])
        for combo in (self.xy_route,self.z_route):
            combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
            combo.setMinimumContentsLength(10)
        form.addRow('XY actuator',self.xy_route)
        form.addRow('Z focus',self.z_route)
        settings_layout.addWidget(routing)
        search=QGroupBox('Automatic alignment');form=self.form(search)
        self.z_step=self.spin(4,.1,10)
        self.z_step.setToolTip('Live sampling: up to 10 µm between planes, using bounded intermediate focus moves. Native Z-stack: up to 4 µm. Total span at most 100 µm. A single interior peak refines the next step on the actuator grid; within-tolerance Z keeps the search center.')
        self.z_planes=QSpinBox();self.z_planes.setRange(3,101);self.z_planes.setValue(7)
        self.z_planes.setToolTip('Includes both endpoints. Odd counts include the starting focus; even counts center between two planes. Unsupported actuator grids are rejected before motion.')
        self.z_range_label=QLabel();self.z_range_label.setWordWrap(True)
        self.z_range_label.setToolTip('Total span = (planes − 1) × step. The scan is centered on the current focus; in recorded preview it uses the recorded stack center.')
        self.z_step.valueChanged.connect(self.update_z_range);self.z_planes.valueChanged.connect(self.update_z_range)
        self.update_z_range()
        self.iterations=QSpinBox();self.iterations.setRange(1,20);self.iterations.setValue(5)
        self.tolerance=self.spin(1,.1,100)
        form.addRow('Starting Z step',self.z_step);form.addRow('Number of Z planes',self.z_planes)
        form.addRow('Calculated Z range',self.z_range_label)
        form.addRow('Target tolerance',self.tolerance)
        settings_layout.addWidget(search)
        self.channels_group=QGroupBox('Alignment channel');self.channels_layout=QHBoxLayout(self.channels_group)
        self.channel_button_group=QButtonGroup(self);self.channel_button_group.setExclusive(True)
        self.channel_checks={};self.set_channels(channel_names or ['UG','UR']);settings_layout.addWidget(self.channels_group)
        self.advanced_toggle=QToolButton();self.advanced_toggle.setText('Advanced settings');self.advanced_toggle.setCheckable(True)
        self.advanced_toggle.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon);self.advanced_toggle.setArrowType(Qt.ArrowType.RightArrow)
        advanced_controls=QHBoxLayout();advanced_controls.addWidget(self.advanced_toggle)
        self.tips_button=QPushButton('Tips');self.tips_button.clicked.connect(self.show_tips)
        advanced_controls.addWidget(self.tips_button);advanced_controls.addStretch()
        settings_layout.addLayout(advanced_controls)
        self.advanced_panel=QWidget();advanced_layout=QVBoxLayout(self.advanced_panel);advanced_layout.setContentsMargins(0,0,0,0)
        self.advanced_panel.setVisible(False);self.advanced_toggle.toggled.connect(self.toggle_advanced)
        convergence=QGroupBox('Convergence');form=self.form(convergence)
        form.addRow('Maximum iterations',self.iterations)
        advanced_layout.addWidget(convergence)
        acquisition=QGroupBox('Image acquisition');form=self.form(acquisition)
        self.acquisition_method=QComboBox()
        self.acquisition_method.addItem('Live sampling','live')
        self.acquisition_method.addItem('Native Z-stack','native')
        self.acquisition_method.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.acquisition_method.setMinimumContentsLength(18)
        self.acquisition_method.setToolTip('Live uses current native frame timing and averaging. Native Z-stack requires the AO Z-stack scan page and an observable completion state; it creates a recording and restores original settings after verification. The new completion wait is offline-tested only; validate with disposable data first.')
        form.addRow('Method',self.acquisition_method);advanced_layout.addWidget(acquisition)
        travel=QGroupBox('XYZ displacement limits');form=self.form(travel)
        self.limit_spins=[self.spin(100,.1,10000) for _ in range(3)]
        for axis,spin in zip('XYZ',self.limit_spins):spin.setPrefix('± ');form.addRow(axis+' from starting center',spin)
        note=QLabel('Cumulative planning bounds in image axes, not hardware travel settings. Native limits and calibration remain separate.')
        note.setWordWrap(True);form.addRow(note)
        advanced_layout.addWidget(travel)
        matching=QGroupBox('Matching methods');form=self.form(matching)
        self.xy_method=QComboBox()
        self.xy_method.addItem('Overlap ZNCC','zncc')
        self.xy_method.addItem('Phase-assisted ZNCC','phase_zncc')
        self.xy_method.setToolTip('Use phase correlation to propose XY on equal image grids, then check overlap ZNCC. Other grids use overlap ZNCC.')
        self.z_metric=QComboBox()
        self.z_metric.addItem('Feature ZNCC','zncc')
        self.z_metric.addItem('Gradient ZNCC','gradient_zncc')
        self.z_metric.setToolTip('Score each Z plane using the chosen image features or their edge strength. Both scores use the registered common area.')
        form.addRow('XY translation',self.xy_method);form.addRow('Z similarity',self.z_metric)
        advanced_layout.addWidget(matching)
        advanced=QGroupBox('Image preprocessing');form=self.form(advanced)
        self.preprocess_combo=QComboBox()
        for label,key in [('Automatic / bandpass','bandpass'),('Intensity','intensity'),('Edges / gradient','gradient')]:
            self.preprocess_combo.addItem(label,key)
        self.preprocess_combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.preprocess_combo.setMinimumContentsLength(14)
        self.preprocess_combo.setToolTip('ZNCC handles global brightness/contrast changes. Local normalization helps uneven illumination; gradient mode emphasizes structural edges.')
        self.smooth=self.spin(.8,0,10,suffix=' px');self.background=self.spin(16,1,200,suffix=' px')
        self.clip_low=self.spin(.2,0,49,suffix=' %');self.clip_high=self.spin(99.8,51,100,suffix=' %')
        self.local_normalize=QCheckBox('Normalize uneven local contrast')
        self.overlap=self.spin(50,25,100,suffix=' %')
        form.addRow('Feature mode',self.preprocess_combo);form.addRow('Denoising σ',self.smooth)
        form.addRow('Background scale σ',self.background);form.addRow('Lower intensity clip',self.clip_low)
        form.addRow('Upper intensity clip',self.clip_high);form.addRow(self.local_normalize)
        form.addRow('Minimum overlap',self.overlap)
        reset=QPushButton('Restore preprocessing defaults');reset.clicked.connect(self.reset_preprocessing);form.addRow(reset)
        advanced_layout.addWidget(advanced);settings_layout.addWidget(self.advanced_panel);settings_layout.addStretch(1)
        self.recorded_preview_group=source;source.setParent(self);source.hide() # Legacy offline tooling only.
        scroll=QScrollArea();scroll.setWidgetResizable(True);scroll.setWidget(self.settings_panel)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setMinimumWidth(246);left_layout.addWidget(scroll,1)
        self.run_button=QPushButton('Run matching preview');self.run_button.clicked.connect(self.run_match)
        self.run_button.setMinimumHeight(35);self.preview_layout.addRow(self.run_button)
        self.live_button=QPushButton('RUN')
        self.live_button.setObjectName('primary')
        self.live_button.setMinimumHeight(35)
        self.live_button.clicked.connect(self.run_or_cancel)
        self.live_button.setToolTip('Run alignment with the selected actuators and travel limits.')
        left_layout.addWidget(self.live_button)
        splitter.addWidget(left)
        right=QWidget();right_layout=QVBoxLayout(right)
        status_panel=QWidget();status_layout=QHBoxLayout(status_panel);status_layout.setContentsMargins(0,0,0,0)
        self.iteration_status=QLabel('Iteration —')
        self.iteration_status.setMinimumWidth(124)
        self.iteration_status.setStyleSheet('background:#e9f1f7;color:#163f5f;padding:10px;font-weight:600;')
        self.iteration_status.setSizePolicy(QSizePolicy.Policy.Minimum,QSizePolicy.Policy.Expanding)
        status_layout.addWidget(self.iteration_status)
        self.status=QLabel('Ready for recorded preview.')
        self.status.setStyleSheet('background:#e9f1f7;color:#163f5f;padding:10px;font-size:14px;font-weight:600;')
        self.status.setWordWrap(True);status_layout.addWidget(self.status,1)
        right_layout.addWidget(status_panel)
        self.graphics=pg.GraphicsLayoutWidget();self.graphics.setBackground('w');right_layout.addWidget(self.graphics,1)
        self.graphics.setMinimumHeight(310)
        self.history_plot=self.graphics.addPlot(row=1,col=0,axisItems={'left':CompactChartAxis('left')})
        self.set_residual_heading(replay=True)
        self.history_plot.setLabel('bottom','Iteration');self.history_plot.setLabel('left','Residual',units='µm')
        self.profile_plot=self.graphics.addPlot(row=1,col=1,axisItems={'left':CompactChartAxis('left')})
        self.profile_plot.setTitle('Z match score',size='9pt')
        self.profile_plot.setLabel('bottom','Depth offset',units='µm');self.profile_plot.setLabel('left','ZNCC')
        for plot in (self.history_plot,self.profile_plot):
            plot.setMinimumHeight(110);plot.setMaximumHeight(110)
            plot.getAxis('left').setWidth(53)
            plot.showGrid(x=True,y=True,alpha=.2)
            for name in ('left','bottom'):
                axis=plot.getAxis(name);axis.enableAutoSIPrefix(False)
                axis.setTickDensity(.3 if name=='left' else .65);axis.setStyle(maxTickLevel=0)
        self.image_items=[];self.image_plots=[]
        for title in ['Normalized difference']:
            plot=self.graphics.addPlot(row=0,col=0,colspan=2)
            plot.setTitle(title, size='9pt')
            plot.setLabel('bottom','Viewport X',units='µm');plot.setLabel('left','Viewport Y',units='µm')
            plot.getViewBox().setAspectLocked();plot.getViewBox().invertY(False)
            for name in ('left','bottom'):plot.getAxis(name).enableAutoSIPrefix(False)
            item=pg.ImageItem(axisOrder='row-major');plot.addItem(item)
            self.image_items.append(item);self.image_plots.append(plot)
        self.graphics.ci.layout.setColumnStretchFactor(0,1);self.graphics.ci.layout.setColumnStretchFactor(1,1)
        self.graphics.ci.layout.setRowStretchFactor(0,1)
        reference_plot = self.image_plots[0]
        reference_plot.setMinimumWidth(0)
        self.graphics.ci.layout.setAlignment(reference_plot, Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop)
        self._reference_panel_size = None
        self._square_view_timer = QTimer(self)
        self._square_view_timer.setSingleShot(True)
        self._square_view_timer.timeout.connect(self.resize_reference_view)
        self.graphics.ci.geometryChanged.connect(self.queue_reference_resize)
        self.graphics.sigDeviceRangeChanged.connect(self.queue_reference_resize)
        reference_plot.getViewBox().sigResized.connect(self.queue_reference_resize)
        self.table=QTableWidget(0,7);self.table.setHorizontalHeaderLabels(['Iteration','Z search (µm)','ΔX (µm)','ΔY (µm)','ΔZ (µm)','ZNCC','Result'])
        self.table.horizontalHeaderItem(1).setToolTip('Z offsets from this iteration’s search center. Absolute search coordinates remain in the report and log.')
        self.table.horizontalHeaderItem(4).setToolTip('Best acquired plane Z minus search center Z. Tolerance uses the absolute residual.')
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.verticalHeader().hide()
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(6,QHeaderView.ResizeMode.Stretch)
        self.table.setFixedHeight(117);right_layout.addWidget(self.table)
        self.activity_log=QPlainTextEdit();self.activity_log.setReadOnly(True);self.activity_log.setMaximumBlockCount(300)
        self.activity_log.setPlaceholderText('Activity log')
        self.activity_log.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self.activity_log.setFixedHeight(self.activity_log.fontMetrics().lineSpacing()*3+14);right_layout.addWidget(self.activity_log)
        review_controls=QHBoxLayout()
        self.channel_combo=QComboBox();self.channel_combo.currentIndexChanged.connect(self.render_images)
        self.previous_iteration=QPushButton('←');self.previous_iteration.setToolTip('Previous iteration')
        self.next_iteration=QPushButton('→');self.next_iteration.setToolTip('Next iteration')
        self.previous_iteration.setIcon(self.style().standardIcon(QStyle.StandardPixmap.SP_ArrowLeft))
        self.next_iteration.setIcon(self.style().standardIcon(QStyle.StandardPixmap.SP_ArrowRight))
        self.previous_iteration.setText('');self.next_iteration.setText('')
        for button in (self.previous_iteration,self.next_iteration):button.setFixedWidth(26)
        self.previous_iteration.clicked.connect(lambda:self.review_iteration(-1))
        self.next_iteration.clicked.connect(lambda:self.review_iteration(1))
        self.review_label=QLabel()
        review_controls.addWidget(self.previous_iteration);review_controls.addWidget(self.review_label);review_controls.addWidget(self.next_iteration)
        self.review_label.setMaximumWidth(80)
        review_controls.setSpacing(4)
        self.channel_combo.setFixedWidth(54)
        self.export_button=QPushButton('Export report');self.export_button.clicked.connect(self.export_report)
        self.export_button.setText('Export')
        self.export_button.setToolTip('Export alignment report')
        self.comparison_combo=QComboBox();self.comparison_combo.addItems(['Normalized difference','Reference contours','Checkerboard'])
        self.comparison_combo.setFixedWidth(148)
        self.comparison_combo.setToolTip('Normalized difference: red shows stronger current detail, blue stronger reference detail, white agreement or no overlap. Each image is contrast-scaled separately.')
        self.comparison_combo.currentIndexChanged.connect(self.render_images)
        self.apply_xy=QCheckBox('Preview shift',self);self.apply_xy.setChecked(False);self.apply_xy.toggled.connect(self.render_images)
        self.apply_xy.setToolTip('Apply the measured shift to the display only.')
        self.apply_xy.hide() # Recorded display-warp compatibility; no live UI control.
        self.translated_rois_button = QPushButton('Review ROIs…',self)
        self.translated_rois_button.setToolTip('Review translated ROIs')
        self.translated_rois_button.hide()
        review_controls.addWidget(self.comparison_combo)
        review_controls.addStretch()
        review_controls.addWidget(self.channel_combo)
        review_controls.addWidget(self.export_button)
        right_layout.addLayout(review_controls)
        self.reset_review()
        splitter.addWidget(right)
        splitter.setStretchFactor(0,0);splitter.setStretchFactor(1,1)
        splitter.setSizes([264,514])
        self.xy_route.currentIndexChanged.connect(self.routing_changed);self.z_route.currentIndexChanged.connect(self.routing_changed)
        self.update_buttons()
        if self.reference_handle:
            from .match_runtime import services_for
            kwargs = {}
            if reference_plane_index0 is not None:
                kwargs['reference_plane_index0'] = reference_plane_index0
            if reference_loader is not None:
                kwargs['reference_loader'] = reference_loader
            services = services_for(self.reference_handle, self.identities, **kwargs)
            if services:self.configure_live_services(services)
            if services and not self.reference_handle.startswith('capture:'):
                self.display_mode='live'
                self.banner.setText('MATCH FOV · Selected reference · New images and movement start only on an explicit Run')
                self.status.setText('Ready to run.')
                self.set_residual_heading()

    def show_tips(self):
        dialog=QDialog(self);dialog.setWindowTitle('Match FOV tips');dialog.resize(460,440)
        layout=QVBoxLayout(dialog)
        text=QTextBrowser();text.setOpenExternalLinks(False);text.setHtml(
            '<b>Reference</b><br>Select the old plane or a special scan’s linked background. '
            'Use the same sample and overlapping tissue.<br><br>'
            '<b>Actuators and search</b><br>Choose XY and Z separately. Seven planes at 4 µm '
            'search ±12 µm around the starting focus. Start wider if needed, within clearance. '
            'If Z is outside tolerance, the highest-scoring acquired plane becomes the next center. A single interior '
            'peak halves the next step/range; multiple peaks, slopes or flat profiles keep them unchanged.<br><br>'
            '<b>Tolerance</b><br>Applies separately to X, Y and Z. Within-tolerance Z keeps '
            'the search center; no extra fine stack is required. An out-of-tolerance correction '
            'needs another measured iteration. Every success requires fresh XY verification.<br><br>'
            '<b>Methods</b><br>Start with Overlap ZNCC + Feature ZNCC. Phase-assisted proposes '
            'XY using Fourier phase. Gradient Z compares edges. Z residual is best acquired '
            'plane minus search center. Channel/region differences are diagnostics. '
            'Peak shape controls refinement, not acceptance within tolerance.<br><br>'
            '<b>Image and timing</b><br>Difference: red = current stronger, blue = reference '
            'stronger, white = small difference or no overlap. Live waits for frame time × '
            '(display average + 1), plus movement and transfer time.<br><br>'
            '<b>MES</b><br>Use AO 2P mode and stop Live/recording before RUN. Focusing may '
            'remain collapsed for Live sampling. Native Z-stack needs the AO Z-stack page '
            'and creates a recording. Cancel stops further commands and releases the owned Live task.')
        layout.addWidget(text)
        close=QPushButton('Close');close.clicked.connect(dialog.accept);layout.addWidget(close)
        self.tips_dialog=dialog;dialog.show()

    @staticmethod
    def form(group):
        form=QFormLayout(group);form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        return form

    def queue_reference_resize(self):
        self._square_view_timer.start(0)

    def set_residual_heading(self, replay=False):
        title = 'XYZ residual (replay)' if replay else 'XYZ residual'
        key = ' &nbsp; '.join(f'<span style="color:{color}">● {axis}</span>'
                              for axis, color in zip('XYZ', ('#2577b8', '#299551', '#c3505c')))
        self.history_plot.setTitle(f'{title} &nbsp; {key}', size='9pt')

    def resize_reference_view(self):
        plot = self.image_plots[0]
        view = plot.getViewBox().geometry()
        frame = plot.geometry()
        viewport = self.graphics.viewport().size()
        layout = self.graphics.ci.layout
        left, top, right, bottom = layout.getContentsMargins()
        column_width = max(0, int((viewport.width() - left - right - layout.horizontalSpacing()) / 2))
        if getattr(self, '_plot_column_width', None) != column_width:
            self._plot_column_width = column_width
            for column, chart in enumerate((self.history_plot, self.profile_plot)):
                chart.titleLabel.setMaximumWidth(column_width)
                chart.setMinimumWidth(0)
                chart.setMaximumWidth(column_width)
                layout.setColumnFixedWidth(column, column_width)
        axes_width = max(0., frame.width() - view.width())
        axes_height = max(0., frame.height() - view.height())
        chart_height = max(self.history_plot.minimumHeight(), self.profile_plot.minimumHeight())
        side = min(viewport.height() - top - bottom - chart_height - layout.verticalSpacing() - axes_height,
                   viewport.width() - left - right - axes_width)
        if side <= 0:
            return
        size = (round(side + axes_width), round(side + axes_height))
        if self._reference_panel_size == size:
            return
        self._reference_panel_size = size
        plot.titleLabel.setMaximumWidth(round(side))
        plot.setMaximumWidth(size[0])
        plot.setMaximumHeight(size[1])

    @staticmethod
    def spin(value,low,high,suffix=' µm'):
        spin=QDoubleSpinBox();spin.setRange(low,high);spin.setDecimals(2);spin.setValue(value);spin.setSuffix(suffix)
        spin.setKeyboardTracking(False);return spin

    def set_channels(self,names):
        selected=next((n for n,c in self.channel_checks.items() if c.isChecked()),None)
        for c in self.channel_checks.values():
            self.channel_button_group.removeButton(c);self.channels_layout.removeWidget(c);c.deleteLater()
        self.channel_checks={}
        chosen=selected if selected in names else 'UG' if 'UG' in names else next(iter(names),None)
        for name in names:
            check=QRadioButton(name);self.channel_button_group.addButton(check);check.setChecked(name==chosen)
            self.channel_checks[name]=check;self.channels_layout.addWidget(check)

    def reset_preprocessing(self):
        self.preprocess_combo.setCurrentIndex(0);self.smooth.setValue(.8);self.background.setValue(16)
        self.clip_low.setValue(.2);self.clip_high.setValue(99.8);self.local_normalize.setChecked(False);self.overlap.setValue(50)

    def settings(self):
        return PreviewSettings(max_iterations=self.iterations.value(),tolerance_um=self.tolerance.value(),
            x_limit_um=self.limit_spins[0].value(),y_limit_um=self.limit_spins[1].value(),z_limit_um=self.limit_spins[2].value(),
            minimum_overlap=self.overlap.value()/100,initial_z_step_um=self.z_step.value(),initial_z_plane_count=self.z_planes.value())

    def update_z_range(self,*_):
        span=(self.z_planes.value()-1)*self.z_step.value()
        self.z_range_label.setText(f'±{span/2:g} µm  ·  {span:g} µm total')

    def toggle_advanced(self,shown):
        self.advanced_panel.setVisible(shown)
        self.advanced_toggle.setArrowType(Qt.ArrowType.DownArrow if shown else Qt.ArrowType.RightArrow)

    def log_action(self,text,when=None):
        self.activity_log.appendPlainText(time.strftime('%H:%M:%S  ',time.localtime(time.time() if when is None else when))+text)

    def preprocessing(self):
        return dict(mode=self.preprocess_combo.currentData(),smoothSigmaPx=self.smooth.value(),
            backgroundSigmaPx=self.background.value(),clipPercentiles=[self.clip_low.value(),self.clip_high.value()],
            localNormalize=self.local_normalize.isChecked())

    def registration_methods(self):
        return dict(xy_method=self.xy_method.currentData(),z_metric=self.z_metric.currentData())

    def choose_cache(self):
        path,_=QFileDialog.getOpenFileName(self,'Load private FOV image cache',str(PROJECT_ROOT/'runtime'),'FOV inputs (inputs.json)')
        if path:
            try:self.show_result(load_cached_pair(Path(path).parent))
            except Exception as exc:self.status.setText('Cache could not be loaded: '+str(exc))

    def update_buttons(self):
        busy=self.job is not None
        self.run_button.setEnabled(not busy and bool(self.raw_cache or (self.reference_handle and self.stack_combo.count())))
        self.settings_panel.setEnabled(not busy)
        self.export_button.setEnabled(not busy and (self.live_result is not None if self.display_mode=='live' else self.data is not None))
        ready=self.live_services is not None and self.service_reference_handle==self.reference_handle and self.live_services['supports'](self.selected_routes())
        cancelling = busy and self.job.cancel.is_set()
        show_cancel = busy and not self.checking_connections and not self.releasing_owner
        self.live_button.setText(('Stopping…' if cancelling else 'Cancel') if show_cancel else 'RUN')
        self.live_button.setStyleSheet(
            'QPushButton#primary {background:#b12d39;color:white;font-weight:600;}'
            'QPushButton#primary:disabled {background:#876469;}' if show_cancel else '')
        retry_supported = self.live_services and 'has_retained_owner' in self.live_services
        self.live_button.setEnabled((show_cancel and not cancelling) or (
            not busy and ready and (not self.hardware_fault or retry_supported) and not self.loading_rois))
        self.translated_rois_button.setEnabled(not busy and not self.loading_rois)

    def selected_routes(self):
        return dict(xy='thorlabs' if self.xy_route.currentIndex()==0 else 'ao',
                    z='objective' if self.z_route.currentIndex()==0 else 'ao')

    def check_connections(self):
        if self.job or not self.isVisible():return
        self.checking_connections = True
        self.log_action('Checking connections…')
        def work(cancel,progress):
            if self.live_services is not None:
                if 'check_connections' not in self.live_services:raise RuntimeError('Live services own the drivers; their read-only status contract is not available')
                return self.live_services['check_connections']()
            import importlib.util
            path=PROJECT_ROOT.parent/'fov_motion'/'inspect_runtime.py'
            spec=importlib.util.spec_from_file_location('match_fov_connection_check',path)
            module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
            return module.inspect()
        def receive(r):
            mes=r.get('mes',{});snap=mes.get('snapshot') or {};stage=r.get('stageSnapshot')
            mes_error = r.get('mesError', '')
            instruction = mes_setup_instruction(mes_error)
            if instruction:
                self.status.setText(instruction)
            elif snap and not snap.get('stopped'):
                self.status.setText('Stop Live or recording in MES before running Match FOV.')
            mes_text=('reachable / '+str(snap.get('state','unknown'))) if snap else ('unavailable: '+(instruction or mes_error or 'unknown'))
            xy_text='reachable, stationary' if stage and all((p['status']&0x2F0)==0 for p in stage.values()) else r.get('stageError','unavailable or busy')
            ownership='Existing control owners retained' if r.get('connectionsRetained') else 'Inspection handles released'
            api_text = 'reachable' if r.get('femtoapiReachable') else r.get('femtoapiError', 'not checked')
            self.log_action('MES: '+mes_text+'  |  MESc API: '+api_text+'  |  Thorlabs: '+xy_text+'  |  '+ownership)
        self.job=Worker(work);self.job.signals.result.connect(receive)
        self.job.signals.error.connect(lambda t:self.log_action('Connection check failed: '+t))
        self.job.signals.finished.connect(self.job_finished);self.update_buttons();self.pool.start(self.job)

    def run_or_cancel(self):
        if self.job:
            self.cancel_analysis()
        else:
            self.run_live_match()

    def routing_changed(self):
        if self.xy_route.currentIndex()==1:
            self.status.setText('Live AO XY is unavailable.')
        elif not self.job and self.live_result is None and self.live_services:
            self.status.setText('Ready to run.')
        self.update_buttons()

    def configure_live_services(self,services):
        """Trusted integration hook, never populated from cached JSON.

        services contains supports(routes), run(settings,routes,cancel,report,options).
        The external integration component owns drivers and enforces real native
        clearance/calibration/profile checks. Merely selecting an actuator never
        connects or moves. Existing manual tester GUIs remain outside this app.
        """
        if self.job:raise RuntimeError('Cannot replace an active Match FOV service')
        self.live_services=services;self.service_reference_handle=services.get('reference_handle',self.reference_handle);self.hardware_fault=False
        self.owner_released = False
        self.service_reference_plane_index0=services.get('reference_plane_index0',self.reference_plane_index0)
        self.update_buttons()

    def run_live_match(self):
        if self.job or self.loading_rois or self.live_services is None:return
        if self.service_reference_handle!=self.reference_handle or self.service_reference_plane_index0!=self.reference_plane_index0:
            self.status.setText('Live reference differs from the reviewed service. Reopen Match FOV with the intended reference; no command sent.');return
        routes=self.selected_routes()
        if not self.live_services['supports'](routes):
            self.status.setText('Selected actuator route is not validated. No fallback or command was sent.');return
        settings=self.settings()
        options=dict(preprocessing=self.preprocessing(),registration=self.registration_methods(),
            channels=[n for n,c in self.channel_checks.items() if c.isChecked()],operator_initiated=True,
            acquisition=self.acquisition_method.currentData())
        try:
            settings.validate()
            if self.live_services.get('validate_plan'):self.live_services['validate_plan'](settings,routes,options)
        except ValueError as exc:self.status.setText(str(exc));return
        self.roi_match_invalidated.emit()
        self.owner_released = False
        self.hardware_fault = False
        self.rows=[];self.table.setRowCount(0);self.draw_history()
        self.reset_review()
        self.display_mode='live';self.live_result=None;self.live_visual=None
        self.iteration_status.setText('Iteration —')
        self.current_live_search=None
        self.current_live_iteration=1
        self.status.setText('Preparing alignment…')
        self.set_residual_heading()
        self.profile_plot.clear();self.profile_plot.setTitle('Z match score',size='9pt')
        self.image_items[0].clear();self.image_plots[0].setTitle('Waiting for image…', size='9pt')
        self.banner.setText('LIVE MATCH FOV · Selected actuators only · Final focus must be verified at the matched plane')
        self.log_action(f"Starting Match FOV · XY: {self.xy_route.currentText()} · Z: {self.z_route.currentText()}")
        services=self.live_services
        def work(cancel,progress):return services['run'](settings,routes,cancel,self.hardware_event.emit,options)
        self.job=Worker(work);self.job.signals.result.connect(self.live_finished)
        self.job.signals.error.connect(lambda text:self.report_hardware_event(dict(action='stopped_error_no_retry',reason=text)))
        self.job.signals.finished.connect(self.job_finished);self.update_buttons();self.pool.start(self.job)

    def report_hardware_event(self,event):
        if event.get('action')=='overlay':
            if not self.remember_review(event,'overlay'):return
            self.live_visual=event
            names=event['channels']
            if [self.channel_combo.itemText(i) for i in range(self.channel_combo.count())]!=names:
                self.channel_combo.blockSignals(True);self.channel_combo.clear();self.channel_combo.addItems(names);self.channel_combo.blockSignals(False)
            self.render_images();return
        if event.get('action')=='depth_profile':
            r=event['result']
            if self.remember_review(event,'profile'):self.draw_depth_profile(event)
            assessment=r.get('axialPeakAssessment',{})
            if assessment.get('channelPlateauConfirmed'):
                self.log_action('Broad channel peaks support one depth across consecutive stacks. Fresh-frame verification follows.')
            elif assessment.get('repeatedStackPeakAccepted'):
                self.log_action(f"Z peaks agree across two stacks within {assessment['consecutiveDepthDifference_um']:.2f} µm. Verifying at the fitted plane.")
            elif assessment.get('refinedBroadPeakAccepted'):
                self.log_action('Refined broad single Z peak accepted: tiles/channels and previous depth agree. Fresh-frame verification is still required.')
            return
        action=event.get('action','status');text=action.replace('_',' ').upper()
        if action=='reference_plane_pinned':
            s=event['selection'];self.reference_label.setText(f"Reference: {self.reference_handle} · Z plane {s['planeNumber1']} · recorded center XYZ (µm): "+', '.join(f'{v:.3f}' for v in s['planeCenterXYZ_um']))
        if action=='acquiring_stack':self.current_live_iteration=event['iteration'];self.current_live_search=event
        if event.get('iteration') is not None:
            self.iteration_status.setText(f"Iteration {event['iteration']} of {self.iterations.value()}")
        if action=='iteration_discarded_external_move':
            self.qc_results.pop(event['iteration'],None)
            if self.qc_selected==event['iteration']:self.qc_selected=None
            self.update_review_buttons()
            kept=[row for row in self.rows if row['iteration']!=event['iteration']]
            self.rows=[];self.table.setRowCount(0)
            for row in kept:self.update_iteration(row,log=False)
            self.live_visual=None;self.image_items[0].clear()
            self.profile_plot.clear();self.profile_plot.setTitle('Discarded Z profile · external actuator movement')
        messages=dict(loading_reference_read_only='Loading reference…',
            connecting_existing_mes='Connecting to MES…',
            mes_connected='MES connected.',
            connecting_thorlabs_stage='Connecting to Thorlabs…',
            current_pose_accepted_within_original_bounds='Starting position checked.',
            stage_connected='Thorlabs connected.',
            connections_ready='Ready to align.',
            starting_native_live='Starting Live in MES…',
            baseline_capture_and_geometry_check='Capturing the baseline frame…',
            acquiring_stack='Preparing the Z stack…',
            matching_images='Calculating XYZ alignment…',
            waiting_native_completion='Waiting for native stack completion…',
            verifying_fresh_frame='Verifying alignment with a fresh frame…',
            stopped_no_peak='Stopped: Z peak unconfirmed.',
            matched='Alignment verified.',
            iteration_limit='Iteration limit reached.',
            connections_released='Connections released.')
        human=messages.get(action,event.get('connections') or text)
        if action in ('stopped_error_no_retry','hardware_state_unresolved','baseline_discarded_external_move'):
            reason = event.get('reason', 'See run details.')
            instruction = mes_setup_instruction(reason)
            human = instruction or f"{text.capitalize()}: {reason}"
            if instruction:
                self.log_action(reason,event.get('time'))
        if action=='reference_plane_pinned':human=f"Reference plane {event['selection']['planeNumber1']} pinned at recorded Z {event['selection']['planeCenterXYZ_um'][2]:.3f} µm."
        if action=='sampling_plane':human=f"Acquiring plane {event['plane']} of {event['planes']} at Z {event['target_z_um']:+.2f} µm."
        if action=='live_sampling_timing':
            human=(f"Live: {event['frameSeconds']*1000:.2f} ms/frame · average {event['displayAverage']:g} · "
                f"300 ms movement allowance · minimum {event['planeIntervalSeconds']*1000:.1f} ms + native/transfer overhead.")
        if action=='plane_sampled':human=f"Plane {event['plane']}/{event['planes']} read in {event['elapsedSeconds']:.2f} s."
        if action=='native_stack_experimental':human='Native Z-stack · new completion wait needs microscope validation.'
        if action=='acquiring_native_stack':human=f"{event['axis'].capitalize()} stack · {event['planes']} planes · {event['averageFrames']:g} frames/plane"
        if action=='mode_change_required':
            human='Switch the microscope hardware/lightpath back to AO 2P mode in MES before matching.'
            QMessageBox.warning(self,'AO 2P mode required',human+'\nPython will not switch the hardware mode.')
        if action=='reference_geometry_required':human='REFERENCE CHECK — '+event['reason']
        if action=='focusing_matched_plane':human=f"Setting {self.z_route.currentText()} to {event['target_z_um']:+.2f} µm."
        if action=='z_within_tolerance':human=f"Z within tolerance; keeping search center {event['target_z_um']:+.2f} µm."
        if action=='live_z_label_offset':human=f"Live Z label offset {event['difference_um']:+.3f} µm; using stable precise MES focus (limit {event['limit_um']:.3f} µm)."
        if action=='correcting_xy':human='Correcting XY · '+', '.join(f'{v:+.2f}' for v in event['delta_xy_um'])+' µm'
        if action=='moving_stage_channel':human=f"Moving stage CH{event['channel']} by {event['step_um']:+.2f} µm."
        if action=='stage_step_verified':human=f"Stage CH{event['channel']}: {event['position_um']:.3f} µm verified."
        if action=='peak_found':
            human='Best plane XYZ offset '+', '.join(f'{v:+.2f}' for v in event['residual_xyz_um'])+' µm.'
            if event.get('nextZStepScale')==1:
                human+=' Z step unchanged: '+event.get('peakClassification','unresolved profile').replace('_',' ')+'.'
        if action=='iteration_discarded_external_move':human=f"External movement. Discarded iteration {event['iteration']}."
        if action=='waiting_for_external_motion_to_settle':human=f"Waiting for movement to settle ({event['restart']}/{event['maximum']})…"
        if action=='restarting_iteration':human=f"RESTARTING iteration {event['iteration']} · attempt {event['attempt']}"
        if action=='recentering_edge_z':
            human=f"Clear Z slope. Moving to {event['edge_z_um']:.2f} µm and repeating at {event['z_step_um']:g} µm steps."
        if action=='stopped_no_peak' and event.get('classification'):
            if event['classification']=='ambiguous_xy_correspondence':human='Stopped: XY alignment unconfirmed.'
            elif event['classification']=='weak_image_correspondence':human='Stopped: image correspondence unconfirmed.'
            advice=dict(peak_at_search_edge='Peak is at the search edge; review focus or choose a larger starting range within the limits.',
                ambiguous_xy_correspondence='Several XY matches have similar scores; choose more distinctive features or a different alignment channel.',
                weak_image_correspondence='Check the reference, selected channel and image signal.',
                flat_or_insufficient_axial_information='Too little axial information; review the alignment channels and image features.',
                competing_or_irregular_peaks='Multiple/irregular candidates; review the reference and tissue features.',
                tile_or_channel_depth_disagreement='Image regions/channels disagree on depth; review the overlay and channels.')
            reason=event.get('reason')
            if event['classification']=='peak_at_search_edge' and reason and reason!='Axial optimum is at the stack boundary':
                human+='  '+reason
            else:
                human+='  '+advice.get(event['classification'],event['classification'].replace('_',' '))
        self.status.setText(human);self.log_action(human,event.get('time'))
        if action in ('stopped_no_peak','stopped_error_no_retry','iteration_limit','hardware_state_unresolved'):
            self.status.setStyleSheet('background:#fff0e7;color:#883a18;padding:10px;font-size:14px;font-weight:600;')
            if action in ('stopped_error_no_retry','hardware_state_unresolved'):self.hardware_fault=True;self.update_buttons()
        elif action=='matched':
            self.status.setStyleSheet('background:#e5f4e9;color:#215d35;padding:10px;font-size:14px;font-weight:600;')
        elif action in ('iteration_discarded_external_move','waiting_for_external_motion_to_settle'):
            self.status.setStyleSheet('background:#fff4d6;color:#775b13;padding:10px;font-size:14px;font-weight:600;')
        elif action=='restarting_iteration':
            self.status.setStyleSheet('background:#e9f1f7;color:#163f5f;padding:10px;font-size:14px;font-weight:600;')
        if action=='peak_found':
            search=getattr(self,'current_live_search',None) or {}
            center=event.get('search_center_xyz_um',search.get('center_xyz_um',
                [0,0,event['target_xyz_um'][2]-event['residual_xyz_um'][2]]))[2]
            row=dict(iteration=event['iteration'],searchMinZFromOrigin_um=center-event['z_half_range_um'],
                searchMaxZFromOrigin_um=center+event['z_half_range_um'],searchCenterZFromOrigin_um=center,residualXYZ_um=event['residual_xyz_um'],
                jointZncc=event.get('jointZncc'),qualityFlags=[],attempt=event.get('attempt',1),
                status='best plane; same Z step' if event.get('nextZStepScale')==1 else 'best plane; refine Z step')
            self.update_iteration(row,log=False)
        if action=='recentering_edge_z':
            center=event['from_z_um'];half=event['z_half_range_um']
            self.update_iteration(dict(iteration=event['iteration'],searchMinZFromOrigin_um=center-half,
                searchMaxZFromOrigin_um=center+half,searchCenterZFromOrigin_um=center,residualXYZ_um=[None,None,None],jointZncc=event.get('jointZncc'),
                qualityFlags=[],attempt=event.get('attempt',1),status='clear edge slope; repeating same step'),log=False)
        if action=='stopped_no_peak' and getattr(self,'current_live_search',None):
            search=self.current_live_search;center=search['center_xyz_um'][2];half=search['z_half_range_um']
            self.update_iteration(dict(iteration=event['iteration'],searchMinZFromOrigin_um=center-half,
                searchMaxZFromOrigin_um=center+half,searchCenterZFromOrigin_um=center,
                residualXYZ_um=[None,None,event.get('candidate_z_residual_um')],jointZncc=event.get('jointZncc'),
                qualityFlags=[event.get('reason','Z peak unconfirmed')],status=match_stop_label(event.get('classification'))),log=False)

    def draw_depth_profile(self,event):
        r=event['result'];self.profile_plot.clear()
        self.profile_plot.setTitle('Z match score',size='9pt')
        metric='Gradient ZNCC' if r.get('zMetric')=='gradient_zncc' else 'Feature ZNCC'
        self.profile_plot.titleLabel.setToolTip(metric+' · '+r.get('quality','review').replace('_',' '))
        origin=r['stackCenterZ_um'];z=np.asarray(r['zPositions_um'])-origin
        self.profile_plot.setLabel('bottom','Z from center',units='µm')
        self.profile_plot.plot(z,np.asarray(r['znccProfile'],float),pen=pg.mkPen('#246e80',width=2),symbol='o',symbolSize=4)
        self.profile_plot.addItem(pg.InfiniteLine(0,pen=pg.mkPen('#a8b2bb',style=Qt.PenStyle.DashLine)))
        self.profile_plot.addItem(pg.InfiniteLine(r['matchedZ_um']-origin,pen=pg.mkPen('#c3505c')))

    def live_finished(self,result):
        self.live_result=result
        state=result.get('state','unknown')
        if state=='reference_geometry_required':
            self.status.setText('REFERENCE CHECK — '+result['reason'])
            return
        if state=='mode_change_required':
            self.status.setText('Select AO 2P mode in MES, then run again.')
            return
        label=match_stop_label(result.get('stopClassification')) if state=='stopped_no_peak' else state.replace('_',' ')
        if self.table.rowCount():self.table.setItem(self.table.rowCount()-1,6,QTableWidgetItem(label))
        self.log_action('Live Match FOV finished: '+state)
        if state=='matched':
            if not result.get('requiresHardwareReconciliation'):
                self.roi_match_ready.emit(result)
            self.status.setText(f"MATCHED · Z {result['final_xyz_um'][2]:.2f} µm")
            stage=result.get('rawStageFinalPositionUm',{})
            stage_text=(' Thorlabs absolute ch1/ch2 readback: '+', '.join(f"{stage[k]:.3f}" for k in ('1','2'))+' µm.') if all(k in stage for k in ('1','2')) else ''
            coordinates=', '.join(f'{v:.3f}' for v in result['final_xyz_um'])
            self.log_action('FOV center (run frame): ('+coordinates+') µm.'+stage_text)
            if result.get('requiresHardwareReconciliation'):
                self.status.setText('Image matched. Check the MES connection state.')
        elif state=='z_matched_xy_limit':
            self.status.setText('Z matched. XY travel limit reached.')
            self.log_action('Final XYZ (run frame): '+str(result['final_xyz_um'])+' µm')
        elif state=='stopped_no_peak':
            self.status.setText('Stopped · '+label)
            if result.get('stopReason'):self.log_action(result['stopReason'])
        else:
            self.status.setText('Stopped · '+state.removeprefix('stopped_').replace('_',' '))

    def run_match(self):
        if self.job:return
        self.display_mode='preview';self.live_visual=None
        self.set_residual_heading(replay=True)
        self.banner.setText('RECORDED-DATA PREVIEW · No acquisition or movement · Iterations use virtual recentering')
        settings=self.settings();preprocessing=self.preprocessing();registration=self.registration_methods()
        names=[n for n,c in self.channel_checks.items() if c.isChecked()]
        try:
            settings.validate()
            if not names:raise ValueError('Select at least one alignment channel')
        except ValueError as exc:self.status.setText(str(exc));return
        ref_handle=self.reference_handle;stack_handle=self.stack_combo.currentData()
        cached=self.raw_cache
        if cached and cached[2]['stackHandle']!=stack_handle:cached=None
        z_route=self.z_route.currentText();xy_route=self.xy_route.currentText()
        self.log_action(f'Starting recorded-data Match FOV. XY: {xy_route}; Z: {z_route}. Hardware remains disconnected.')
        self.rows=[];self.table.setRowCount(0);self.draw_history();self.iteration_status.setText('Iteration —')
        def work(cancel,progress):
            def check():
                if cancel.is_set():raise CancelledError()
            if cached:
                reference,stack,inputs,_,source=cached
                z=np.asarray(inputs['stackMetadata']['BaseUnitMetadata']['minZ'])+np.arange(stack.shape[1])*float(inputs['stackMetadata']['BaseUnitMetadata']['pixelSizeZ'][0])
            else:
                def reading(n,text):check();progress(int(n*.25),text)
                reference,stack,z,inputs,source=fetch_pair(ref_handle,stack_handle,reading,expected=self.identities)
            check()
            channels=[inputs['channels'].index(n) for n in names if n in inputs['channels']]
            if len(channels)!=len(names):raise ValueError('Selected channel is unavailable in these images: '+', '.join(set(names)-set(inputs['channels'])))
            result=run_preview(reference,stack,inputs['pixelSizeXY_um'],z,settings,preprocessing,channels,
                progress=lambda n,t:progress(25+int(.74*n),t),on_iteration=self.iteration_ready.emit,cancel=cancel,
                registration=registration)
            result.update(inputManifest=str(source/'inputs.json'),channels=inputs['channels'],
                selectedChannels=names,readOnly=True,referenceMeasurementHandle=inputs['referenceMeasurementHandle'],
                referenceImageHandle=inputs['referenceImageHandle'],stackHandle=inputs['stackHandle'],
                futureRoutes=dict(xy=xy_route,z=z_route),
                absoluteMatchedCenterXYZ_um=absolute_match_xyz(inputs,result['iterations'][-1]['matchedOffsetXYZ_um']))
            check();directory=PROJECT_ROOT/'runtime'/'fov_previews'/uuid.uuid4().hex;directory.mkdir(parents=True)
            (directory/'result.json').write_text(json.dumps(result,indent=2,allow_nan=False),encoding='utf-8')
            return reference,stack,inputs,result,directory
        self.job=Worker(work);self.job.signals.progress.connect(self.update_progress)
        self.job.signals.result.connect(self.show_result);self.job.signals.error.connect(lambda t:self.status.setText('Preview failed: '+t))
        self.job.signals.finished.connect(self.job_finished);self.update_buttons();self.pool.start(self.job)

    def update_progress(self,n,text):
        self.status.setText(text)

    def job_finished(self):
        cancelled=self.job.cancel.is_set() if self.job else False
        checking = self.checking_connections
        self.checking_connections = False
        self.job=None;self.update_buttons()
        if cancelled and not checking and not self.hardware_fault:
            self.status.setText('Match FOV cancelled after the current native operation. Review the last confirmed hardware state; no automatic return.' if self.display_mode=='live' else 'Analysis cancelled. No hardware command was sent.')
        if self.close_requested and not self.releasing_owner:
            self.close_requested = False
            QTimer.singleShot(0, self.close)

    def cancel_analysis(self):
        if self.job:
            self.job.cancel.set()
            self.update_buttons()
            if self.checking_connections:
                return
            self.status.setText('Stopping Match FOV. MES may ask whether to keep an incomplete stack.' if self.display_mode=='live' else 'Cancelling analysis…')

    def update_iteration(self,row,log=True):
        if self.display_mode=='preview':
            self.iteration_status.setText(f"Iteration {row['iteration']} of {self.iterations.value()}")
        def value(v):return f'{v:+.2f}' if v is not None and np.isfinite(v) else '—'
        if log:self.log_action(f"Iteration {row['iteration']}: Z [{row['searchMinZFromOrigin_um']:+.2f}, {row['searchMaxZFromOrigin_um']:+.2f}] µm; residual XYZ "+
            ', '.join(value(v) for v in row['residualXYZ_um'])+' µm; '+row['status'])
        self.rows.append(row);i=self.table.rowCount();self.table.insertRow(i)
        label=str(row['iteration'])+(f" (try {row['attempt']})" if row.get('attempt',1)>1 else '')
        center=row.get('searchCenterZFromOrigin_um',
            (row['searchMinZFromOrigin_um']+row['searchMaxZFromOrigin_um'])/2)
        values=[label,f"{row['searchMinZFromOrigin_um']-center:+.1f} … {row['searchMaxZFromOrigin_um']-center:+.1f}",
            *(value(v) for v in row['residualXYZ_um']),f"{row['jointZncc']:.3f}" if row.get('jointZncc') is not None else '—',row['status']]
        for j,value in enumerate(values):
            item=QTableWidgetItem(value);item.setToolTip('; '.join(row['qualityFlags']) or ('Measured from newly captured native frames; not independent physical metrology' if self.display_mode=='live' else 'Predicted residual after virtual recentering; no fresh acquisition'))
            if j==1:item.setToolTip(f"Relative to search center {center:+.3f} µm; range {row['searchMinZFromOrigin_um']:+.3f} … {row['searchMaxZFromOrigin_um']:+.3f} µm in the report coordinate frame.")
            self.table.setItem(i,j,item)
            if j == 6:
                item.setToolTip(str(value))
        self.draw_history()

    def draw_history(self):
        self.history_plot.clear()
        iterations = [row['iteration'] for row in self.rows]
        for axis,color in enumerate(['#2577b8','#299551','#c3505c']):
            values = np.asarray([row['residualXYZ_um'][axis] for row in self.rows], dtype=float)
            if np.any(np.isfinite(values)):
                self.history_plot.plot(iterations,values,pen=pg.mkPen(color,width=2),symbol='o',
                    symbolSize=5,symbolPen=color,symbolBrush=color,name='XYZ'[axis])
        for sign in (-1,1):self.history_plot.addItem(pg.InfiniteLine(sign*self.tolerance.value(),angle=0,pen=pg.mkPen('#9caf9c',style=Qt.PenStyle.DashLine)))
        self.history_plot.getAxis('bottom').setTicks([[(r['iteration'],str(r['iteration'])) for r in self.rows]])

    def show_result(self,data):
        self.display_mode='preview'
        self.banner.setText('RECORDED-DATA PREVIEW · No acquisition or movement · Iterations use virtual recentering')
        self.set_residual_heading(replay=True)
        self.data=data;reference,stack,inputs,result,directory=data
        source=Path(result['inputManifest']).parent if result.get('inputManifest') else directory
        self.raw_cache=reference,stack,inputs,result,source
        self.reference_handle=inputs['referenceMeasurementHandle']
        base=inputs.get('referenceMeasurementMetadata',{});file=inputs.get('fileMetadata',{}).get(self.reference_handle.split(',')[0],{})
        if base.get('uuid') or file.get('uuid'):
            self.identities[self.reference_handle]=dict(unitUuid=base.get('uuid'),fileUuid=file.get('uuid'))
        if self.stack_combo.findData(inputs['stackHandle'])<0:self.stack_combo.addItem(inputs['stackHandle']+' · cached stack',inputs['stackHandle'])
        self.stack_combo.setCurrentIndex(self.stack_combo.findData(inputs['stackHandle']))
        self.set_channels(inputs['channels'])
        self.reference_label.setText(f"Reference: {inputs['referenceMeasurementHandle']} → image {inputs['referenceImageHandle']} · stack {inputs['stackHandle']} · recorded images")
        self.log_action('Recorded image cache loaded.')
        offset=[*result['referenceCenterOffsetXY_um'],result['zOffsetFromStackCenter_um']]
        absolute=result.get('absoluteMatchedCenterXYZ_um') or absolute_match_xyz(inputs,offset)
        world='unknown (missing viewport calibration)' if absolute is None else ', '.join(f'{a} {v:+.2f}' for a,v in zip('XYZ',absolute))+' µm'
        title='Candidate (unaccepted)' if result.get('qualityFlags') else 'Matched reference-center offset'
        self.log_action(title+': '+', '.join(f'{a} {v:+.2f}' for a,v in zip('XYZ',offset))+
            f" µm · ZNCC {result['jointZncc']:.3f}. Recorded absolute center: {world}.")
        self.channel_combo.blockSignals(True);self.channel_combo.clear();self.channel_combo.addItems(inputs['channels']);self.channel_combo.blockSignals(False)
        self.rows=[];self.table.setRowCount(0)
        for row in result.get('iterations',[]):self.update_iteration(row,log=False)
        self.draw_history();self.profile_plot.clear()
        z=np.asarray(result['zPositions_um'])-result['stackCenterZ_um']
        self.profile_plot.plot(z,np.asarray(result['znccProfile'],float),pen=pg.mkPen('#246e80',width=2),symbol='o',symbolSize=4)
        self.profile_plot.addItem(pg.InfiniteLine(result['zOffsetFromStackCenter_um'],pen=pg.mkPen('#c3505c')))
        stop=result.get('stopReason')
        messages=dict(no_peak='NO VALID PEAK — Match FOV stopped. No correction or final-focus command is allowed.',
            finer_stack_required='Finer Z sampling required to evaluate the target tolerance.',
            preview_within_tolerance='Predicted residual is within tolerance; physical convergence is unverified.',
            review_required='Review required; proposed correction stopped.',maximum_iterations='Maximum preview iterations reached.')
        suggestion=''
        if result.get('iterations') and stop=='finer_stack_required':
            row=result['iterations'][-1]
            suggestion=f" Next planned stack: ±{row['nextZHalfRange_um']:g} µm at {row['suggestedNextZStep_um']:g} µm spacing."
        self.status.setText((messages.get(stop,'Cached baseline loaded. Run preview to apply the settings.')+suggestion+
            (' '+ '; '.join(result['qualityFlags']) if result.get('qualityFlags') else '')+' No hardware commands sent.'))
        self.render_images();self.update_buttons()
        self.log_action(self.status.text())

    def render_images(self,*_):
        if self.display_mode=='live':
            if self.live_visual is None:return
            v=self.live_visual;c=max(self.channel_combo.currentIndex(),0)
            self.draw_plane_pair(v['reference'][c],v['current'][c],v['pixel_size_xy_um'],v.get('shiftYX_px',(0.,0.)),v.get('origin_xy_um',(0.,0.)))
            return
        if self.data is None:return
        reference,stack,inputs,r,_=self.data;c=max(self.channel_combo.currentIndex(),0)
        index=float(np.clip(r['interpolatedPlaneIndex0'],0,stack.shape[1]-1));i=int(index);f=index-i
        matched=(1-f)*stack[c,i].astype(float)+f*stack[c,min(i+1,stack.shape[1]-1)]
        origin=(0.,0.)
        view=inputs.get('stackMetadata',{}).get('ReferenceViewport',{}).get('viewports',[{}])[0]
        q=view.get('geomTransRot')
        if q is not None and (np.allclose(q,[0,0,0,1]) or np.allclose(q,[0,0,0,-1])):
            origin=view.get('geomTransTransl',[0.,0.,0.])[:2]
        self.draw_plane_pair(reference[c],matched,inputs['pixelSizeXY_um'],r['shiftReferenceToStackYX_px'],origin)

    def draw_plane_pair(self,reference,matched,pitch,shift,origin=(0.,0.)):
        yy,xx=np.indices(matched.shape);dy,dx=shift if self.apply_xy.isChecked() else (np.asarray(matched.shape)-np.asarray(reference.shape))/2
        aligned=ndimage.map_coordinates(np.asarray(reference,float),[yy-dy,xx-dx],order=1,mode='constant',cval=np.nan)
        valid=np.isfinite(aligned)&np.isfinite(matched);refn=calibrated_normalize(aligned);sn=calibrated_normalize(matched)
        mode=self.comparison_combo.currentText()
        if mode=='Normalized difference':
            diff=np.where(valid,sn-refn,0)
            positive=np.clip(diff,0,1);negative=np.clip(-diff,0,1)
            comparison=np.dstack([1-negative,1-np.abs(diff),1-positive])
            title='Normalized difference'
            tooltip='Red: current stronger. Blue: reference stronger. White: agreement or outside overlap. Stronger colors indicate larger differences after separate contrast scaling.'
        elif mode=='Checkerboard':
            tiles=((yy//32+xx//32)%2).astype(bool);comparison=np.where(tiles,sn,refn);title='Current/reference checkerboard'
            tooltip='Alternating tiles show current and reference.'
        else:
            smooth=ndimage.gaussian_filter(refn,1.2)
            gradient=np.hypot(ndimage.sobel(smooth,axis=0),ndimage.sobel(smooth,axis=1))
            threshold=np.percentile(gradient[valid],88) if valid.any() else 1.
            edges=valid&(gradient>max(threshold,1e-6))
            comparison=np.repeat(sn[...,None],3,axis=2);comparison[edges]=[0.,1.,1.]
            title='Current gray · Reference cyan'
            tooltip='Cyan contours should follow the gray tissue edges.'
        comparison[~valid]=1 if mode=='Normalized difference' else 0
        images=[comparison]
        px,py=pitch
        for plot,item,image in zip(self.image_plots,self.image_items,images):
            rect=QRectF(float(origin[0]),float(origin[1]),image.shape[1]*px,image.shape[0]*py)
            item.setImage(image,autoLevels=False,levels=(0,1));item.setRect(rect)
            plot.getViewBox().setRange(rect,padding=.02)
        self.image_plots[0].setTitle(title, size='9pt')
        self.image_plots[0].setToolTip(tooltip)

    def export_report(self):
        if self.display_mode=='live':
            if self.live_result is None:return
            result=self.live_result;directory=PROJECT_ROOT/'runtime'/'match_fov_runs'/uuid.uuid4().hex
            directory.mkdir(parents=True)
        else:
            if self.data is None:return
            result=self.data[3];directory=self.data[-1]
        if self.display_mode!='live' and not result.get('preview'):
            directory=PROJECT_ROOT/'runtime'/'fov_previews'/uuid.uuid4().hex;directory.mkdir(parents=True)
        exporter=pg.exporters.ImageExporter(self.graphics.scene());exporter.parameters()['width']=2200
        exporter.export(str(directory/'registration.png'))
        rect=self.graphics.scene().sceneRect();height=int(2200*rect.height()/rect.width())
        svg=QSvgGenerator();svg.setFileName(str(directory/'registration.svg'));svg.setSize(QSize(2200,height));svg.setViewBox(QRectF(0,0,2200,height))
        painter=QPainter(svg)
        try:self.graphics.scene().render(painter,QRectF(0,0,2200,height),rect)
        finally:painter.end()
        (directory/'report.json').write_text(json.dumps(dict(result=result,
            inputManifest=str(self.raw_cache[-1]/'inputs.json') if self.raw_cache else None,viewChannel=self.channel_combo.currentText(),
            reviewedIteration=self.qc_selected if self.qc_selected is not None else max(self.qc_results,default=None),
            comparison=self.comparison_combo.currentText(),applyXYAlignment=self.apply_xy.isChecked()),indent=2,allow_nan=False),encoding='utf-8')
        for iteration,record in self.qc_results.items():
            if 'overlay' in record:
                v=record['overlay']
                np.savez(directory/f'iteration_{iteration}_images.npz',reference=v['reference'],current=v['current'],channels=v['channels'],
                    pixel_size_xy_um=v['pixel_size_xy_um'],shiftYX_px=v.get('shiftYX_px',[0,0]),origin_xy_um=v.get('origin_xy_um',[0,0]))
            if 'profile' in record:(directory/f'iteration_{iteration}_profile.json').write_text(json.dumps(record['profile'],indent=2),encoding='utf-8')
        self.status.setText('Report saved: '+str(directory));return directory/'registration.png'

    def closeEvent(self,event):
        if self.job:
            if not self.releasing_owner:
                self.close_requested = True
                self.cancel_analysis()
            event.ignore()
            return
        services = self.live_services or {}
        if (self.owner_released or 'close' not in services
                or not services.get('has_retained_owner', lambda: True)()):
            event.accept()
            self.close_accepted.emit()
            return

        event.ignore()
        self.releasing_owner = True
        self.status.setText('Checking whether MES can release the Match FOV connection…')

        def receive(released):
            self.owner_released = released is not False
            if not self.owner_released:
                self.status.setText('MES still holds the previous operation. Check its native status or dialog, then close this window again.')

        def failed(message):
            self.status.setText('Could not release the connection. Check that MES is stopped and review the last operation. ' + message)

        def finished():
            self.releasing_owner = False
            self.job_finished()
            if self.owner_released:
                self.close()

        self.job = Worker(lambda cancel, progress: services['close']())
        self.job.signals.result.connect(receive)
        self.job.signals.error.connect(failed)
        self.job.signals.finished.connect(finished)
        self.update_buttons()
        self.pool.start(self.job)
