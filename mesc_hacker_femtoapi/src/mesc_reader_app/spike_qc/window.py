"""Compact Spike QC operator window. No acquisition or hardware control."""
from copy import deepcopy
import json
from time import perf_counter
import numpy as np
from .. import qt_setup
import pyqtgraph as pg
from PySide6.QtCore import Qt, QTimer, QObject, QEvent
from PySide6.QtGui import QFont, QColor, QBrush, QPen
from PySide6.QtWidgets import (QDialog, QWidget, QVBoxLayout, QHBoxLayout, QGridLayout,
    QPushButton, QLabel, QComboBox, QSpinBox, QDoubleSpinBox, QSlider, QSplitter,
    QTabWidget, QTableWidget, QTableWidgetItem, QScrollArea, QGroupBox, QCheckBox,
    QFileDialog, QHeaderView, QSizePolicy, QToolButton, QProgressBar, QStyledItemDelegate, QStyleOptionViewItem, QStyle)
from .engine import DEFAULTS, from_unit, analyze, CompletionTracker, RecordingPending
from .serialization import save_detection
from .heatmap import column_zscores, heatmap_rgb

COLORS={'cs':'#26945f','ss':'#e28a24'}


def finite_mean(a):
    a=np.asarray(a);a=a[np.isfinite(a)]
    return float(a.mean()) if len(a) else float('nan')


def waveforms(res,kind,fs):
    half=max(2,round((100 if kind=='cs' else 50)*fs/2000))
    trace=res['stats_source_trace'];valid=res['valid']
    waves=[trace[p-half:p+half+1] for p in res[kind+'_peaks']
           if p>=half and p+half<len(trace) and valid[p-half:p+half+1].all()]
    return np.arange(-half,half+1)*1000/fs,np.asarray(waves).reshape(-1,2*half+1)


def style_plot(plot):
    for side in ('left','bottom'):
        axis=plot.getAxis(side);axis.setTextPen('#405164');axis.setPen('#b9c5cf')
        axis.setStyle(tickFont=QFont('Arial',9),showValues=True)
        axis.setLabel(color='#405164',size='9pt')
        axis.setTickDensity(.65)
    plot.getAxis('left').setWidth(58)
    plot.showGrid(x=False,y=True,alpha=.10)
    plot.setMenuEnabled(False)


class TraceCanvas(pg.GraphicsLayoutWidget):
    def __init__(self,parent=None):
        super().__init__(parent);self.setBackground('w')
        self.toggle=QToolButton(self);self.toggle.setText('Show detection channel')
        self.toggle.setCheckable(True);self.toggle.adjustSize()
    def resizeEvent(self,event):
        super().resizeEvent(event)
        if hasattr(self,'toggle'):self.toggle.move(max(0,self.width()-self.toggle.width()-14),6);self.toggle.raise_()


class DistributionDialog(QDialog):
    def __init__(self,owner):
        super().__init__(owner);self.qc=owner;self.setWindowTitle('Spike QC | Distribution')
        self.resize(1080,740);self.setFont(QFont('Arial',9))
        layout=QVBoxLayout(self);row=QHBoxLayout();layout.addLayout(row)
        row.addWidget(QLabel('ROI'));self.scope=QComboBox();self.scope.setMinimumWidth(150);row.addWidget(self.scope)
        row.addWidget(QLabel('Bins'));self.bins=QSpinBox();self.bins.setRange(5,200);self.bins.setValue(30);self.bins.setFixedWidth(66);row.addWidget(self.bins)
        row.addStretch();self.description=QLabel();row.addWidget(self.description)
        self.tabs=QTabWidget();layout.addWidget(self.tabs,1);self.plots=[]
        for title in ('Waveform, ACG & width','SNR, dF/F & CV2','Rates & time courses'):
            canvas=pg.GraphicsLayoutWidget();canvas.setBackground('w');self.tabs.addTab(canvas,title)
            page=[]
            for r in range(2):
                for c in range(3):
                    plot=canvas.addPlot(row=r,col=c);style_plot(plot);page.append(plot)
            self.plots.append(page)
        self.scope.currentIndexChanged.connect(self.draw);self.bins.valueChanged.connect(self.draw)
        self.refresh()
    def refresh(self):
        out=self.qc.output
        if not out:return
        index=self.scope.currentIndex();self.scope.blockSignals(True);self.scope.clear()
        self.scope.addItems(['All ROIs']+out['recording'].names);self.scope.setCurrentIndex(max(0,min(index,self.scope.count()-1)))
        self.scope.blockSignals(False);self.draw()
    def hist(self,plot,values,title,units,color):
        plot.setTitle(title,color='#26394b',size='11pt');plot.setLabel('bottom',units);plot.setLabel('left','Events')
        a=np.asarray(values);a=a[np.isfinite(a)]
        if a.size:
            counts,edges=np.histogram(a,bins=self.bins.value());plot.plot(edges,counts,stepMode='center',fillLevel=0,brush=pg.mkBrush(color+'60'),pen=color)
    def draw(self,*_):
        out=self.qc.output
        if not out:return
        selected=range(len(out['results'])) if self.scope.currentIndex()==0 else [self.scope.currentIndex()-1]
        rows=[out['results'][i] for i in selected];fs=out['fs'];time=out['recording'].time_ms
        self.description.setText(f"{len(rows)} ROI(s) | {out['settings'].get('channel','UG')}")
        for page in self.plots:
            for p in page:p.clear()
        for j,kind in enumerate(('cs','ss')):
            color=COLORS[kind];label=kind.upper();p=self.plots[0][j*3:j*3+3]
            waves=[];t=None
            for res in rows:
                t,w=waveforms(res,kind,fs)
                if len(w):waves.append(w)
            if waves:
                w=np.concatenate(waves)
                for wave in w[:80]:p[0].plot(t,wave,pen=pg.mkPen(color+'50',width=.6))
                p[0].plot(t,w.mean(axis=0),pen=pg.mkPen(color,width=2))
            p[0].setTitle(label+' waveform',color='#26394b',size='11pt');p[0].setLabel('bottom','Relative time (ms)');p[0].setLabel('left','Amplitude')
            acgs=[r['statistics'][kind]['acg'] for r in rows];edges=acgs[0][0]
            counts=np.sum([a[1] for a in acgs],axis=0);exposure=np.sum([a[2] for a in acgs],axis=0)
            rate=np.divide(counts,exposure,out=np.full(len(counts),np.nan),where=exposure>0)
            p[1].plot((edges[:-1]+edges[1:])/2,rate,pen=color);p[1].setTitle(label+' ACG',color='#26394b',size='11pt');p[1].setLabel('bottom','Lag (ms)');p[1].setLabel('left','Conditional rate (Hz)')
            pooled=lambda key:np.concatenate([r['metrics'][kind][key] for r in rows])
            self.hist(p[2],pooled('width'),label+' FWHM','Width (ms)',color)
            p=self.plots[1][j*3:j*3+3]
            self.hist(p[0],pooled('snr'),label+' amplitude SNR','SNR',color)
            self.hist(p[1],pooled('dff'),label+' dF/F','dF/F (%)',color)
            self.hist(p[2],np.concatenate([r['statistics'][kind]['cv2'] for r in rows]),label+' local CV2','CV2',color)
            p=self.plots[2][j*3:j*3+3]
            self.hist(p[0],[r['metrics'][kind]['rate'] for r in rows],label+' per-ROI rate','Rate (Hz)',color);p[0].setLabel('left','ROIs')
            p[1].setTitle(label+' dF/F over time',color='#26394b',size='11pt');p[1].setLabel('bottom','Time (s)');p[1].setLabel('left','dF/F (%)')
            for res in rows:
                p[1].plot(time[res[kind+'_peaks']]/1000,res['metrics'][kind]['dff'],pen=None,symbol='o',symbolSize=4,symbolBrush=color)
            if kind=='cs':
                p[2].setTitle('CS-triggered SS rate',color='#26394b',size='11pt');p[2].setLabel('bottom','Lag (ms)');p[2].setLabel('left','SS rate (Hz)')
                counts=np.sum([r['peth'][0] for r in rows],axis=0);exposure=np.sum([r['peth'][1] for r in rows],axis=0)
                p[2].plot(np.arange(-19.5,60),np.divide(counts,exposure,out=np.full(len(counts),np.nan),where=exposure>0),pen=COLORS['ss'])
            else:
                p[2].setTitle('SS instantaneous rate',color='#26394b',size='11pt');p[2].setLabel('bottom','Time (s)');p[2].setLabel('left','Rate (Hz)')
                for res in rows:
                    events=time[res['ss_peaks']]
                    if len(events)>1:p[2].plot(events[1:]/1000,1000/np.diff(events),pen=color)


class CompactLabel(QLabel):
    """One-line header text; retain complete text through text() and tooltip."""
    def __init__(self,text='',parent=None):
        self.full_text=str(text);super().__init__('',parent)
        self.setSizePolicy(QSizePolicy.Policy.Ignored,QSizePolicy.Policy.Preferred);self.setText(text)
    def setText(self,text):
        self.full_text=str(text);self.setToolTip(self.full_text);self.render_text()
    def text(self):return self.full_text
    def sizeHint(self):
        hint=super().sizeHint();hint.setWidth(self.fontMetrics().horizontalAdvance(self.full_text)+4);return hint
    def render_text(self):
        super().setText(self.fontMetrics().elidedText(self.full_text,Qt.TextElideMode.ElideRight,max(12,self.width())))
    def resizeEvent(self,event):super().resizeEvent(event);self.render_text()


class MetricSelectionDelegate(QStyledItemDelegate):
    """Use an outline for selection so metric heatmaps remain readable."""
    def paint(self,painter,option,index):
        selected=bool(option.state & QStyle.StateFlag.State_Selected)
        brush=index.data(Qt.ItemDataRole.BackgroundRole)
        if not isinstance(brush,QBrush) or brush.style()==Qt.BrushStyle.NoBrush:brush=QBrush(QColor('white'))
        painter.save();painter.fillRect(option.rect,brush);painter.setFont(option.font)
        painter.setPen(QColor('#25364a'))
        alignment=index.data(Qt.ItemDataRole.TextAlignmentRole)
        if alignment is None:alignment=Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        text=index.data(Qt.ItemDataRole.DisplayRole)
        if text is not None:painter.drawText(option.rect.adjusted(4,0,-4,0),int(alignment),str(text))
        if selected:
            painter.setPen(QPen(QColor('#147d85'),1))
            painter.drawLine(option.rect.topLeft(),option.rect.topRight())
            painter.drawLine(option.rect.bottomLeft(),option.rect.bottomRight())
        painter.restore()


class QCLifecycle(QObject):
    """Independent native windows; application close still releases QC UI."""
    def __init__(self,owner,qc):super().__init__(owner);self.owner=owner;self.qc=qc
    def eventFilter(self,watched,event):
        if event.type()==QEvent.Type.Close:QTimer.singleShot(0,self.close_if_accepted)
        return False
    def close_if_accepted(self):
        if self.owner._closing:
            self.qc.poll.stop();self.qc.close()
            if self.qc.distribution_dialog:self.qc.distribution_dialog.close()


class SpikeQCDialog(QDialog):
    def __init__(self,owner):
        super().__init__(None,Qt.WindowType.Window | Qt.WindowType.WindowMinimizeButtonHint | Qt.WindowType.WindowMaximizeButtonHint | Qt.WindowType.WindowCloseButtonHint)
        self.setAttribute(Qt.WidgetAttribute.WA_QuitOnClose,False)
        self.owner=owner;self.worker=None;self.recording=None;self.output=None;self.source_unit=None
        self.lifecycle=QCLifecycle(owner,self);owner.installEventFilter(self.lifecycle)
        self.stage_text='';self.job_started=0.;self._applying_preset=False;self.custom_preset=None
        self.capture_next=0.;self.capture_status=''
        self.pending=False;self.auto_queue=[];self.auto_attempts={};self.auto_notice='';self.tracker=CompletionTracker(stable_seconds=0.0);self.distribution_dialog=None
        self.setWindowTitle('MESC Hacker | Spike QC');self.setFont(QFont('Arial',9));self.resize(1180,860)
        self.setMinimumSize(1040,700)
        layout=QVBoxLayout(self);layout.setContentsMargins(12,10,12,10);layout.setSpacing(7)
        self.splitter=QSplitter(Qt.Orientation.Vertical);layout.addWidget(self.splitter,1)
        top=QWidget();tl=QVBoxLayout(top);tl.setContentsMargins(0,0,0,0);tl.setSpacing(7);self.splitter.addWidget(top)
        row=QHBoxLayout();row.setSpacing(10);tl.addLayout(row)
        self.recording_label=CompactLabel('Select a recording');self.recording_label.setStyleSheet('font-weight:600;color:#26394b')
        self.recording_label.setMinimumWidth(80);self.recording_label.setMaximumWidth(175);self.recording_label.setSizePolicy(QSizePolicy.Policy.Maximum,QSizePolicy.Policy.Preferred);row.addWidget(self.recording_label)
        self.summary_label=QLabel('');self.summary_label.setStyleSheet('color:#52687a');row.addWidget(self.summary_label)
        self.status=CompactLabel('Ready');self.status.setStyleSheet('color:#52687a;font-size:8pt');row.addWidget(self.status,3)
        self.stage_progress=QProgressBar();self.stage_progress.setFixedSize(70,10);self.stage_progress.setTextVisible(False);self.stage_progress.hide();row.addWidget(self.stage_progress)
        self.load_selected=QPushButton('Analyze selected recording');self.load_selected.clicked.connect(self.selected);row.addWidget(self.load_selected)
        self.auto=QCheckBox('Real-time QC');self.auto.setToolTip('Analyze NEW completed Line/Chessboard recordings as soon as finalized inactive data is discovered. No active-recording pixel reads.');self.auto.toggled.connect(self.arm);row.addWidget(self.auto)
        if getattr(owner,'background_api_hold',True):
            self.auto.setEnabled(False)
        self.save_button=QPushButton('Save detection');self.save_button.setEnabled(False);self.save_button.clicked.connect(self.save_npz);row.addWidget(self.save_button)
        self.preset_box=QComboBox();self.preset_box.addItems(['Default','Microzone','1 PC','Customize']);self.preset_box.setFixedWidth(110);self.preset_box.setToolTip('Detection preset; edits become Customize');row.addWidget(self.preset_box);self.preset_box.currentTextChanged.connect(self.select_preset)
        row=QHBoxLayout();row.setSpacing(5);tl.addLayout(row)
        self.roi=QComboBox();self.roi.setFixedWidth(80);self.roi.currentIndexChanged.connect(self.draw_trace)
        self.channel=QComboBox();self.channel.addItems(['UG','UR']);self.channel.setFixedWidth(58);self.channel.currentTextChanged.connect(self.schedule)
        self.frames=QSpinBox();self.frames.setRange(0,10000);self.frames.setValue(3);self.frames.setFixedWidth(51);self.frames.valueChanged.connect(self.schedule)
        self.frame_mode=QComboBox();self.frame_mode.addItems(['Rolling','Mean']);self.frame_mode.setFixedWidth(76);self.frame_mode.currentTextChanged.connect(self.schedule)
        self.baseline=QComboBox();self.baseline.addItems(['Median','Percentile','Disable']);self.baseline.setFixedWidth(88);self.baseline.currentTextChanged.connect(self.schedule)
        self.base_ms=QDoubleSpinBox();self.base_ms.setRange(.1,1e6);self.base_ms.setDecimals(1);self.base_ms.setValue(30);self.base_ms.setSuffix(' ms');self.base_ms.setFixedWidth(76);self.base_ms.valueChanged.connect(self.schedule)
        self.window=QDoubleSpinBox();self.window.setRange(1,1e7);self.window.setValue(1000);self.window.setDecimals(0);self.window.setSuffix(' ms');self.window.setFixedWidth(88);self.window.valueChanged.connect(self.draw_trace)
        self.nav=QSlider(Qt.Orientation.Horizontal);self.nav.setRange(0,10000);self.nav.setMinimumWidth(100);self.nav.valueChanged.connect(self.draw_trace)
        for label,widgets in [('ROI',[self.roi]),('Channel',[self.channel]),('Avg',[self.frames,self.frame_mode]),('Baseline',[self.baseline,self.base_ms]),('View',[self.window])]:
            row.addWidget(QLabel(label))
            for w in widgets:row.addWidget(w)
            row.addSpacing(5)
        row.addWidget(self.nav,1)
        self.tracks=TraceCanvas();self.tracks.setMinimumHeight(195);tl.addWidget(self.tracks,1)
        self.tracks.toggle.toggled.connect(self.rebuild_tracks);self.rebuild_tracks()
        self.tabs=QTabWidget();self.splitter.addWidget(self.tabs);self.splitter.setSizes([315,510])
        summary=QWidget();sl=QVBoxLayout(summary);sl.setContentsMargins(5,5,5,5);sl.setSpacing(0);self.tabs.addTab(summary,'ROI statistics')
        corner=QWidget();corner_row=QHBoxLayout(corner);corner_row.setContentsMargins(4,0,4,0);corner_row.setSpacing(8)
        self.waveform_check=QCheckBox('Waveform');self.waveform_check.setChecked(True)
        self.waveform_check.setToolTip('Show/hide both CS and SS waveform columns.')
        self.waveform_check.toggled.connect(self.change_table_view);corner_row.addWidget(self.waveform_check)
        self.waveform_checks={'cs':self.waveform_check,'ss':self.waveform_check}
        corner_row.addSpacing(6);legend=QLabel('Heatmap:');legend.setToolTip('Within each CS/SS column: blue = low, orange = high, white = mean; +/-2 SD. Relative values, not a biological quality verdict.');corner_row.addWidget(legend)
        self.heatmap_checks={}
        for key,label in [('rate','Rate'),('snr','SNR'),('dff','dF/F'),('width','FWHM')]:
            box=QCheckBox(label);box.setToolTip('Color this metric by column z-score across all ROIs, separately for CS and SS. Blue low / orange high; missing values uncolored.')
            box.toggled.connect(self.change_table_view);self.heatmap_checks[key]=box;corner_row.addWidget(box)
        self.export_roi_button=QPushButton('Export ROI');self.export_roi_button.setEnabled(False)
        self.export_roi_button.clicked.connect(self.export_rois);corner_row.addWidget(self.export_roi_button)
        self.distribution_button=QPushButton('Distribution');self.distribution_button.clicked.connect(self.show_distribution);corner_row.addWidget(self.distribution_button)
        self.tabs.setCornerWidget(corner,Qt.Corner.TopRightCorner)
        self.table=QTableWidget(0,11);self.table.setHorizontalHeaderLabels(['ROI','CS\nWaveform','CS\nRate (Hz)','CS\nSNR','CS\ndF/F (%)','CS\nFWHM (ms)','SS\nWaveform','SS\nRate (Hz)','SS\nSNR','SS\ndF/F (%)','SS\nFWHM (ms)'])
        self.table.verticalHeader().hide();self.table.horizontalHeader().setFixedHeight(38)
        self.table.setItemDelegate(MetricSelectionDelegate(self.table))
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers);self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QTableWidget.SelectionMode.ExtendedSelection)
        header=self.table.horizontalHeader();header.setMinimumSectionSize(61)
        for col in range(11):header.setSectionResizeMode(col,QHeaderView.ResizeMode.ResizeToContents)
        for col in (1,6):header.setSectionResizeMode(col,QHeaderView.ResizeMode.Stretch)
        self.table.cellClicked.connect(lambda row,col:self.roi.setCurrentIndex(row));sl.addWidget(self.table,1)
        self.build_settings()
        self.debounce=QTimer(self);self.debounce.setSingleShot(True);self.debounce.setInterval(350);self.debounce.timeout.connect(self.run)
        self.poll=QTimer(self);self.poll.setInterval(250);self.poll.timeout.connect(self.tick);self.poll.start();self.restore_preferences()

    def rebuild_tracks(self,*_):
        expanded=self.tracks.toggle.isChecked();self.tracks.clear()
        self.event_plot=self.tracks.addPlot(row=0,col=0);style_plot(self.event_plot)
        self.event_plot.setLabel('left','Fluorescence');self.event_plot.setLabel('bottom','Time (s)')
        self.event_plot.addLegend(offset=(8,5),labelTextColor='#405164',labelTextSize='9pt',colCount=4,brush=pg.mkBrush('#ffffffed'),pen=pg.mkPen('#ffffff00'))
        self.detection_plots={}
        if expanded:
            self.event_plot.hideAxis('bottom')
            for row,kind in enumerate(('ss','cs'),1):
                plot=self.tracks.addPlot(row=row,col=0);style_plot(plot);plot.setXLink(self.event_plot)
                plot.setLabel('left',kind.upper()+' detection');self.detection_plots[kind]=plot
                if row==1:plot.hideAxis('bottom')
                else:plot.setLabel('bottom','Time (s)')
        self.tracks.toggle.setText('Hide detection channel' if expanded else 'Show detection channel');self.tracks.toggle.adjustSize()
        if hasattr(self,'tabs'):self.splitter.setSizes([450,375] if expanded else [315,510])
        self.draw_trace()

    def spin(self,key,default=None):
        value=DEFAULTS[key] if default is None else default
        w=QDoubleSpinBox();w.setDecimals(2);w.setRange(0,1e6);w.setValue(value);w.setFixedWidth(90)
        if 'ORDER' in key or 'GROUPS' in key or 'COMPONENTS' in key:w.setRange(1,20);w.setDecimals(0)
        w.valueChanged.connect(self.schedule);self.controls[key]=w;return w

    def build_settings(self):
        panel=QWidget();outer=QVBoxLayout(panel);outer.setContentsMargins(0,0,0,0);self.tabs.addTab(panel,'Detection settings')
        scroll=QScrollArea();scroll.setWidgetResizable(True);scroll.setFrameShape(QScrollArea.Shape.NoFrame);outer.addWidget(scroll)
        body=QWidget();grid=QGridLayout(body);grid.setContentsMargins(10,8,10,8);grid.setSpacing(10);scroll.setWidget(body);self.controls={}
        left=QGroupBox('Preprocessing and timing');lg=QGridLayout(left);lg.setVerticalSpacing(8);grid.addWidget(left,0,0,2,1,Qt.AlignmentFlag.AlignTop)
        self.polarity=QComboBox();self.polarity.addItems(['Negative-going','Positive-going']);self.polarity.currentIndexChanged.connect(self.schedule)
        lg.addWidget(QLabel('Polarity'),0,0);lg.addWidget(self.polarity,0,1)
        self.percentile=QDoubleSpinBox();self.percentile.setRange(0,100);self.percentile.setValue(20);self.percentile.setFixedWidth(90);self.percentile.setSuffix(' %');self.percentile.valueChanged.connect(self.schedule)
        lg.addWidget(QLabel('Baseline percentile'),1,0);lg.addWidget(self.percentile,1,1)
        self.baseline.currentTextChanged.connect(lambda text:self.percentile.setEnabled(text=='Percentile'));self.percentile.setEnabled(self.baseline.currentText()=='Percentile')
        note=QLabel('Baseline and averaging controls are above the trace.');note.setWordWrap(True);lg.addWidget(note,2,0,1,2)
        fields=[('INITIAL_BLANK_MS','Initial blank (ms)'),('FINAL_BLANK_MS','Final blank (ms)'),('CS_MIN_DIST_MS','CS min spacing (ms)'),('SS_MIN_DIST_MS','SS min spacing (ms)'),('SS_MASK_PRE_MS','SS exclusion before CS (ms)'),('SS_MASK_POST_MS','SS exclusion after CS (ms)')]
        for row,(key,label) in enumerate(fields,3):lg.addWidget(QLabel(label),row,0);lg.addWidget(self.spin(key),row,1)
        save=QPushButton('Save settings');save.clicked.connect(self.save_settings);load=QPushButton('Load settings');load.clicked.connect(self.load_settings);lg.addWidget(save,9,0);lg.addWidget(load,9,1)
        self.method_tabs=QTabWidget();grid.addWidget(self.method_tabs,0,1)
        combo=QLabel('Combo: automatic');combo.setContentsMargins(6,0,6,0);combo.setToolTip('Template matching uses per-ROI threshold seeds automatically.');self.method_tabs.setCornerWidget(combo)
        threshold=QWidget();g=QVBoxLayout(threshold);g.setContentsMargins(8,6,8,6);g.setSpacing(6);self.method_tabs.addTab(threshold,'Threshold')
        for kind in ('CS','SS'):
            group=QGroupBox(kind);cg=QGridLayout(group);cg.setHorizontalSpacing(12)
            for row,col,key,label in [(0,0,'LOW_CUT_HZ','High-pass (Hz)'),(0,2,'HIGH_CUT_HZ','Low-pass (Hz)'),(1,0,'FILTER_ORDER','Filter order'),(1,2,'THRESHOLD_SIGMA','Seed (sigma)')]:
                cg.addWidget(QLabel(label),row,col);cg.addWidget(self.spin(kind+'_'+key),row,col+1)
            cg.setColumnStretch(1,1);cg.setColumnStretch(3,1);g.addWidget(group)
        template=QWidget();g=QGridLayout(template);g.setContentsMargins(12,10,12,10);g.setVerticalSpacing(10);self.method_tabs.addTab(template,'Template matching')
        self.match_method=QComboBox();self.match_method.addItems(['Amplitude-fit LLR (Gaussian)','Normalized similarity']);self.match_method.setMaximumWidth(350);self.match_method.currentIndexChanged.connect(self.schedule)
        g.setColumnStretch(1,1)
        g.addWidget(QLabel('Matching score'),0,0);g.addWidget(self.match_method,0,1)
        for row,kind in enumerate(('CS','SS'),1):
            g.addWidget(QLabel(kind+' match response / noise MAD'),row,0);g.addWidget(self.spin('TEMPLATE_'+kind+'_SIGMA'),row,1)
        g.addWidget(QLabel('SS matching low-pass (Hz)'),3,0);g.addWidget(self.spin('TEMPLATE_SS_LOWPASS_HZ'),3,1)
        for row,kind in enumerate(('CS','SS'),4):
            g.addWidget(QLabel(kind+' similarity'),row,0);w=self.spin('TEMPLATE_'+kind+'_SIMILARITY');w.setRange(0,1);w.setSingleStep(.01);g.addWidget(w,row,1)
        def show_score(*_):
            normalized=self.match_method.currentIndex()==1
            for row in (1,2,4,5):
                for col in (0,1):g.itemAtPosition(row,col).widget().setVisible(normalized if row>=4 else not normalized)
            self.fit_method()
        self.match_method.currentIndexChanged.connect(show_score)
        self.method_tabs.currentChanged.connect(self.schedule);self.method_tabs.currentChanged.connect(self.fit_method)
        self.method_tabs.setSizePolicy(QSizePolicy.Policy.Preferred,QSizePolicy.Policy.Fixed)
        group=QGroupBox('Spike QC');cg=QGridLayout(group);grid.addWidget(group,1,1,Qt.AlignmentFlag.AlignTop)
        for row,kind in enumerate(('CS','SS')):
            cg.addWidget(QLabel(kind),row,0)
            for col,(suffix,label) in enumerate([('MIN_AMPLITUDE_SNR','Min SNR'),('MIN_FWHM_MS','Min FWHM'),('MAX_FWHM_MS','Max FWHM')]):
                cg.addWidget(QLabel(label),row,1+col*2);w=self.spin(kind+'_'+suffix)
                if 'FWHM' in suffix:w.setSuffix(' ms')
                cg.addWidget(w,row,2+col*2)
        grid.setColumnStretch(1,1);grid.setRowStretch(2,1);show_score()

    def fit_method(self,*_):
        page=self.method_tabs.currentWidget()
        self.method_tabs.setFixedHeight(page.sizeHint().height()+self.method_tabs.tabBar().sizeHint().height()+10)

    def settings(self):
        p=dict(DEFAULTS)
        for key,w in self.controls.items():p[key]=w.isChecked() if isinstance(w,QCheckBox) else w.value()
        template=self.method_tabs.currentIndex()==1
        p.update(NEGATIVE_GOING=self.polarity.currentIndex()==0,DETECTION_METHOD='Template Matching' if template else 'Threshold',COMBO_DETECTION=template,TEMPLATE_MATCH_METHOD='Normalized Similarity' if self.match_method.currentIndex() else 'LLR Probability Vector')
        return dict(params=p,baseline=dict(method=self.baseline.currentText(),window_ms=self.base_ms.value(),percentile=self.percentile.value()),frames=self.frames.value(),frame_mode='Downsampling frames' if self.frame_mode.currentIndex() else 'Rolling average',templates={},channel=self.channel.currentText())

    def select_preset(self,name):
        from .presets import preset
        if self._applying_preset:return
        if name=='Customize':
            if self.custom_preset:self.apply_config(self.custom_preset)
            else:self.preset_changed()
            return
        # Presets affect detection/preprocessing, not the selected acquisition channel.
        value=preset(name);value['channel']=self.channel.currentText();self.apply_config(value)

    def preset_changed(self):
        if self._applying_preset:return
        from .presets import identify
        name=identify(self.settings())
        self.preset_box.blockSignals(True);self.preset_box.setCurrentText(name);self.preset_box.blockSignals(False)
        if name=='Customize':self.custom_preset=self.config()
        self.owner.settings.setValue('spike_qc/preset',name)
        self.owner.settings.setValue('spike_qc/config',json.dumps(self.config()))
        if self.custom_preset:self.owner.settings.setValue('spike_qc/custom_preset',json.dumps(self.custom_preset))

    def schedule(self,*_):
        if hasattr(self,'controls') and hasattr(self,'percentile') and hasattr(self,'match_method'):self.preset_changed()
        if hasattr(self,'debounce'):
            self.pending=True;self.debounce.start();self.save_button.setEnabled(False)
            if self.recording:self.status.setText('Settings changed | updating detection...')

    def run(self):
        if self.worker or self.owner._closing:return
        self.pending=False
        if self.recording is None:return
        self.automatic_read=False
        if self.source_unit is not None and self.source_unit.api_handle and not any(n.endswith('_'+self.channel.currentText()) for n in self.recording.names):
            if getattr(self.owner,'background_api_hold',True):
                self.status.setText('Channel data is not cached. Stop MES acquisition, then click Analyze selected recording.');return
            self.load_unit(self.source_unit);return
        settings=deepcopy(self.settings());recording=self.recording
        self.launch(lambda cancel,progress:analyze(recording,settings,cancel,progress),self.receive)

    def launch(self,work,receive,kind="analysis"):
        self.job_kind=kind;self.job_failed=False;self.job_started=perf_counter();self.stage_text='Preparing '+('save' if kind=='save' else 'recording read')
        self.stage_progress.setValue(0);self.stage_progress.show()
        self.status.setText('Reading / analyzing...');self.load_selected.setEnabled(False);self.save_button.setEnabled(False)
        self.worker=self.owner.start_worker(work,receive,self.failed,autostart=False)
        self.worker.gui_callbacks.progress_callback=self.update_progress
        self.worker.signals.progress.connect(self.worker.gui_callbacks.progress)
        self.worker.gui_callbacks.finished_callbacks.append(self.finished);self.owner.pool.start(self.worker)

    def update_progress(self,value,text):
        self.stage_text=text;self.stage_progress.setValue(value)
        self.status.setText(f"{text} | {perf_counter()-self.job_started:.1f} s")

    def finished(self):
        self.stage_progress.hide();self.stage_text=""
        self.worker=None;self.load_selected.setEnabled(True);self.save_button.setEnabled(self.output is not None and not self.pending and not self.job_failed)
        if self.pending:self.debounce.start()

    def failed(self,message):
        self.job_failed=True
        self.status.setText('Spike QC: '+message)
        if getattr(self, 'automatic_read', False):
            self.owner.stop_automatic_api(message)
        if getattr(self,'job_kind',None)=='analysis' and not getattr(self,'automatic_read',False):
            self.output=None;self.table.setRowCount(0);self.event_plot.clear()
            for p in self.detection_plots.values():p.clear()
        self.save_button.setEnabled(False)

    def receive(self,output):
        self.auto_notice=''
        self.output=output;self.recording=output.get('input_recording',output['recording'])
        index=max(0,self.roi.currentIndex());self.roi.blockSignals(True);self.roi.clear()
        self.roi.addItems([n.rsplit('_',1)[0] for n in output['recording'].names]);self.roi.setCurrentIndex(min(index,len(output['results'])-1));self.roi.blockSignals(False)
        self.recording_label.setText(output['recording'].title);self.recording_label.setToolTip(output['recording'].source_id or output['recording'].title)
        self.update_progress(99,'Displaying ROI traces and statistics')
        self.populate();self.draw_trace();channel=output['settings'].get('channel','UG')
        self.summary_label.setText(f"{len(output['results'])} ROIs | {channel}")
        self.status.setText(('Settings changed | updating...' if self.pending else 'QC complete')+f" | {channel} | "+output['results'][0]['det_method'])
        self.save_button.setEnabled(not self.pending and self.worker is None)
        self.owner.settings.setValue('spike_qc/config',json.dumps(self.config()))
        if self.distribution_dialog:self.distribution_dialog.refresh()

    def selected(self):
        if self.worker:return
        units=self.owner.selected_units()
        if len(units)!=1:self.failed('Select exactly one temporal recording in the browser.');return
        self.load_unit(units[0])

    def load_unit(self,unit,automatic=False):
        if automatic and getattr(self.owner,'background_api_hold',True):
            self.status.setText('Automatic API QC is on hold. Analyze selected recording manually when MES is idle.');return
        blockers=[u for u in self.owner.units if u.api_handle and u.attributes.get('IsBeingRecorded') is True]
        self.automatic_read=automatic
        if automatic:self.auto_notice=''
        settings=deepcopy(self.settings());self.pending=False;self.debounce.stop()
        if not automatic:
            self.output=None;self.recording=None;self.roi.clear();self.table.setRowCount(0)
            self.event_plot.clear();self.recording_label.setText(unit.title)
        def work(cancel,progress):
            try:
                if automatic and getattr(self.owner,'completed_auto_enabled',False):
                    self.owner.repository.validate_automatic_read(unit,cancel)
                # Manual analysis verifies this exact target's fresh API state;
                # an unrelated cached active flag must not veto it. While such
                # flags exist, require binary and never escalate to JSON pixels.
                return analyze(from_unit(unit,self.owner.repository,cancel,channel=settings['channel'],progress=progress,
                    **({'binary_only':True} if blockers or automatic else {})),settings,cancel,progress)
            except RecordingPending as exc:
                if not automatic:raise
                return dict(awaiting_recording=True,reason=str(exc))
            except Exception:
                if automatic:self.owner.repository.disconnect()
                raise
        def receive(value):
            if isinstance(value,dict) and value.get('awaiting_recording'):
                key=CompletionTracker.key(unit);attempt=self.auto_attempts.get(key,0)+1;self.auto_attempts[key]=attempt
                if attempt<3:
                    if getattr(self.owner,'completed_auto_enabled',False):self.owner.repository.defer_automatic_read(unit)
                    self.tracker.defer(unit)
                    self.status.setText(f'Waiting for {unit.title}: {value["reason"]} (read {attempt}/3; last valid result retained)')
                else:
                    self.auto_notice=f'{unit.title} did not stabilize after 3 reads. Analyze selected recording when MES is idle. Last valid result retained.'
                    self.status.setText(self.auto_notice)
            else:
                self.auto_attempts.pop(CompletionTracker.key(unit),None);self.source_unit=unit;self.receive(value)
        self.launch(work,receive)
        if automatic:self.status.setText('Reading '+unit.title+' | last valid result retained until the new read passes')

    def arm(self,enabled):
        self.auto_notice=''
        if enabled and not self.owner.set_auto_detection(True):
            self.auto.blockSignals(True);self.auto.setChecked(False);self.auto.blockSignals(False)
            self.status.setText('Connect FemtoAPI while MES is idle before enabling Real-time QC.');return
        self.tracker.update(self.owner.units,False);self.tracker.update(self.owner.units,enabled)
        self.capture_status='';self.capture_next=0.
        if not enabled:
            self.auto_queue.clear()
            from .active_capture import clear
            clear(self.owner.repository)

    def tick(self):
        if self.owner._closing:self.poll.stop();return
        self.refresh_export_state()
        if getattr(self.owner,'background_api_hold',True):
            self.auto_queue.clear()
            if self.auto.isChecked():
                self.auto.blockSignals(True);self.auto.setChecked(False);self.auto.blockSignals(False)
            return
        connected=self.owner.femto_connected
        self.auto_queue.extend(self.tracker.update(self.owner.units,self.auto.isChecked() and connected))
        if not connected:
            self.auto_queue.clear()
            from .active_capture import clear
            clear(self.owner.repository)
            if self.auto.isChecked() and not self.worker:self.status.setText('Real-time QC: waiting for FemtoAPI connection')
        if self.worker:
            if self.stage_text:self.status.setText(f'{self.stage_text} | {perf_counter()-self.job_started:.1f} s')
            return
        match=self.owner.matching_dialog
        if match and (match.job or (match.live_services or {}).get('has_retained_owner',lambda:False)()):
            if self.auto.isChecked():self.status.setText('Real-time QC: waiting for Match FOV to release its operation')
            return
        if self.auto.isChecked() and connected and self.owner.workers:
            self.status.setText('Real-time QC: waiting for the recording browser read to finish')
        if not self.auto.isChecked() or not connected or self.worker or self.owner.workers or self.pending:return
        if self.auto.isChecked() and connected and not self.auto_queue and not self.pending:
            discovery=getattr(self.owner.repository,'discovery',None)
            latest=discovery.latest_unit_status() if discovery is not None else None
            hint=f' | Latest MESc unit {latest["handle"]}: {latest["status"]}' if latest else ''
            unseen=[u for u in self.owner.units if u.api_handle and u.method in (6,8) and not u.background and CompletionTracker.key(u) not in self.tracker.seen]
            if self.output is not None:
                self.status.setText(self.auto_notice or 'Real-time QC: last result ready · '+self.recording_label.text()+' | watching for new completed recordings'+hint)
            elif unseen:
                u=unseen[-1];state='Waiting for this recording to finish; acquisition-time pixel reads are suspended' if u.attributes.get('IsBeingRecorded') is True else 'Waiting for finalized temporal data'
                candidate=self.tracker.candidates.get(CompletionTracker.key(u))
                if candidate is not None:state+=f' ({max(0.,self.tracker.stable_seconds-(self.tracker.clock()-candidate[1])):.1f} s)' 
                self.status.setText(f'Real-time QC: {state} | {u.title}')
            elif self.output is None:self.status.setText('Real-time QC: waiting for a new recording')
        if self.auto_queue:
            available={CompletionTracker.key(u):u for u in self.owner.units}
            self.auto_queue=[available[CompletionTracker.key(u)] for u in self.auto_queue if CompletionTracker.key(u) in available]
            for index,unit in enumerate(self.auto_queue):
                if not CompletionTracker.ready(unit):continue
                if getattr(self.owner,'completed_auto_enabled',False) and not self.owner.repository.automatic_ready(unit):continue
                self.auto_queue.pop(index);self.show();self.load_unit(unit,automatic=True);return
            if self.auto_queue:self.status.setText('Real-time QC: queued targets await their own finalized data; completed targets take priority.')

    def populate(self):
        out=self.output;self.table.setRowCount(len(out['results']))
        for row,res in enumerate(out['results']):
            self.table.setItem(row,0,QTableWidgetItem(out['recording'].names[row].rsplit('_',1)[0]));self.table.setRowHeight(row,68)
            for offset,kind in ((1,'cs'),(6,'ss')):
                m=res['metrics'][kind];t,w=waveforms(res,kind,out['fs']);plot=pg.PlotWidget(background='w');plot.hideAxis('left');plot.setMouseEnabled(False,False);plot.setMenuEnabled(False)
                if len(w):plot.plot(t,w.mean(axis=0),pen=pg.mkPen(COLORS[kind],width=1.5))
                else:plot.addItem(pg.TextItem('No spikes',color='#7b8997',anchor=(0,0)))
                axis=plot.getAxis('bottom');axis.setTextPen('#52687a');axis.setPen('#d4dde5')
                axis.setStyle(tickFont=QFont('Arial',8),tickLength=-2)
                axis.setHeight(19)
                half=50 if kind=='cs' else 25
                axis.setTicks([[(-half,str(-half)),(0,'0'),(half,str(half)+' ms')]])
                plot.setXRange(float(t[0]),float(t[-1]),padding=.12)
                self.table.setCellWidget(row,offset,plot)
                for col,value in enumerate([m['rate'],*[finite_mean(m[k]) for k in ('snr','dff','width')]],offset+1):
                    item=QTableWidgetItem(f'{value:.3g}' if np.isfinite(value) else '--');item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                    item.setData(Qt.ItemDataRole.UserRole,float(value))
                    item.setToolTip(f"{m['count']} {kind.upper()} events; {np.count_nonzero(~np.isfinite(m['width']))} uncertain widths");self.table.setItem(row,col,item)
        self.apply_table_view()

    def table_view(self):
        return dict(waveforms={k:w.isChecked() for k,w in self.waveform_checks.items()},
                    heatmaps={k:w.isChecked() for k,w in self.heatmap_checks.items()})

    def change_table_view(self,*_):
        if not hasattr(self,'table'):return
        self.apply_table_view()
        self.owner.settings.setValue('spike_qc/table_view',json.dumps(self.table_view()))

    def apply_table_view(self):
        for kind,col in [('cs',1),('ss',6)]:
            visible=self.waveform_checks[kind].isChecked();self.table.setColumnHidden(col,not visible)
            for row in range(self.table.rowCount()):
                widget=self.table.cellWidget(row,col)
                if widget is not None:widget.setVisible(visible)
        row_height=68 if any(w.isChecked() for w in self.waveform_checks.values()) else 30
        for row in range(self.table.rowCount()):self.table.setRowHeight(row,row_height)
        header=self.table.horizontalHeader()
        for col in range(self.table.columnCount()):header.setSectionResizeMode(col,QHeaderView.ResizeMode.ResizeToContents)
        if any(w.isChecked() for w in self.waveform_checks.values()):
            for kind,col in [('cs',1),('ss',6)]:
                if self.waveform_checks[kind].isChecked():header.setSectionResizeMode(col,QHeaderView.ResizeMode.Stretch)
        else:
            for col in range(1,self.table.columnCount()):
                if col not in (1,6):header.setSectionResizeMode(col,QHeaderView.ResizeMode.Stretch)
        for key,columns in [('rate',(2,7)),('snr',(3,8)),('dff',(4,9)),('width',(5,10))]:
            for col in columns:
                items=[self.table.item(row,col) for row in range(self.table.rowCount())]
                values=[item.data(Qt.ItemDataRole.UserRole) if item is not None else np.nan for item in items]
                scores=column_zscores(values)
                for item,z in zip(items,scores):
                    if item is None:continue
                    rgb=heatmap_rgb(z) if self.heatmap_checks[key].isChecked() else None
                    item.setBackground(QBrush(QColor(*rgb)) if rgb is not None else QBrush())
                    tip=item.toolTip().split('\nHeatmap:')[0]
                    if self.heatmap_checks[key].isChecked():
                        tip+='\nHeatmap: '+(f'z={z:.2f}; blue low / orange high, relative to this CS/SS column (not a QC verdict).' if np.isfinite(z) else 'missing value; no color')
                    item.setToolTip(tip)
        self.table.doItemsLayout()

    def apply_view_config(self,view):
        values=view.get('waveforms',{})
        if values:
            self.waveform_check.blockSignals(True);self.waveform_check.setChecked(any(values.values()));self.waveform_check.blockSignals(False)
        for group,boxes in [('heatmaps',self.heatmap_checks)]:
            for key,box in boxes.items():
                if key in view.get(group,{}):
                    box.blockSignals(True);box.setChecked(bool(view[group][key]));box.blockSignals(False)
        self.apply_table_view()

    def refresh_export_state(self):
        from .cell_map_export import open_maps
        available=bool(open_maps(self.owner))
        spatial=bool(self.output and self.output['recording'].roi_geometry)
        self.export_roi_button.setEnabled(available and spatial and not self.worker)
        self.export_roi_button.setToolTip('Select ROI rows (Ctrl/Shift for multiple), then export to a Cell Map group.' if available and spatial else
            'Open a Cell Map with a volume first.' if not available else 'Analyze a MES recording with recorded ROI coordinates first.')

    def export_rois(self):
        self.refresh_export_state()
        if not self.export_roi_button.isEnabled():return
        from .cell_map_export import ExportROIDialog
        self.roi_export_dialog=ExportROIDialog(self);self.roi_export_dialog.exec()

    def draw_trace(self,*_):
        if not self.output or self.roi.currentIndex()<0:return
        out=self.output;res=out['results'][self.roi.currentIndex()];t=out['recording'].time_ms/1000
        width=self.window.value()/1000;start=t[0]+self.nav.value()/10000*max(0,t[-1]-t[0]-width);stop=min(t[-1],start+width)
        lo=max(0,np.searchsorted(t,start)-1);hi=min(len(t),np.searchsorted(t,stop)+1);sl=slice(lo,hi)
        plot=self.event_plot;plot.clear();values=res['processed'][sl];base=res['display_baseline'][sl]
        plot.plot(t[sl],values,pen=pg.mkPen('#2676a3',width=1),name='Trace')
        plot.plot(t[sl],base,pen=pg.mkPen('#697886',width=1,style=Qt.PenStyle.DashLine),name='Baseline')
        low,high=float(min(values.min(),base.min())),float(max(values.max(),base.max()));span=max(high-low,1e-6)
        negative=out['settings']['params']['NEGATIVE_GOING'];lane=low-.12*span if negative else high+.12*span
        peaks=res['ss_peaks'];peaks=peaks[(peaks>=lo)&(peaks<hi)];xs=np.repeat(t[peaks],3);ys=np.tile([lane-.025*span,lane+.025*span,np.nan],len(peaks));xs[2::3]=np.nan
        plot.plot(xs,ys,pen=pg.mkPen(COLORS['ss'],width=1.6),connect='finite',name='SS')
        bars=[]
        for row in res.get('event_widths_cs',[]):
            peak=row['candidate_index']
            if not lo<=peak<hi:continue
            left,right=row.get('left_index'),row.get('right_index')
            if left is None or right is None or not np.isfinite(row['fwhm_ms']):left,right=peak-.5,peak+.5
            bars.extend([(t[0]+left/out['fs'],lane),(t[0]+right/out['fs'],lane),(np.nan,np.nan)])
        a=np.asarray(bars).reshape(-1,2);plot.plot(a[:,0],a[:,1],pen=pg.mkPen(COLORS['cs'],width=3),connect='finite',name='CS')
        plot.setXRange(start,max(start+1e-6,stop),padding=0);plot.setYRange(min(low,lane)-.08*span,max(high,lane)+.22*span,padding=0)
        for kind,p in self.detection_plots.items():
            p.clear();signal=res.get(kind+'_similarity_trace',res[kind+'_trace']);p.plot(t[sl],signal[sl],pen=COLORS[kind])
            threshold=res.get(kind+'_threshold_trace',res.get(kind+'_threshold_used'))
            if threshold is not None:
                if np.ndim(threshold):p.plot(t[sl],threshold[sl],pen=pg.mkPen('#7b8997',style=Qt.PenStyle.DashLine))
                elif np.isfinite(threshold):p.addLine(y=threshold,pen=pg.mkPen('#7b8997',style=Qt.PenStyle.DashLine))
            vals=signal[sl];lower,upper=float(np.nanmin(vals)),float(np.nanmax(vals));pad=max((upper-lower)*.1,1e-6);p.setYRange(lower-pad,upper+pad,padding=0)

    def show_distribution(self):
        if not self.output:self.failed('Analyze a recording first.');return
        if self.distribution_dialog is None:self.distribution_dialog=DistributionDialog(self)
        self.distribution_dialog.refresh();self.distribution_dialog.show();self.distribution_dialog.raise_()

    def save_npz(self):
        if self.output is None or self.worker or self.pending:return
        import re
        name=re.sub(r'[<>:"/\\|?*]','_',self.output['recording'].title)+'_'+self.output['settings'].get('channel','UG')+'_analyzed.npz'
        path,_=QFileDialog.getSaveFileName(self,'Save detection',name,'Spike Detector NPZ (*.npz)')
        if not path:return
        if not path.lower().endswith('.npz'):path+='.npz'
        output=self.output
        self.launch(lambda cancel,progress:save_detection(path,output),lambda result:self.status.setText('Saved detection: '+str(result)),kind='save')

    def config(self):
        s=self.settings();s.pop('templates');s['channel']='UG';s['table_view']=self.table_view();return s
    def apply_config(self,s):
        self._applying_preset=True
        try:self._apply_config(s)
        finally:self._applying_preset=False
        self.preset_changed();self.schedule()

    def _apply_config(self,s):
        self.apply_view_config(s.get('table_view',{}))
        p=s['params']
        for key,w in self.controls.items():
            if key in p:
                if isinstance(w,QCheckBox):w.setChecked(bool(p[key]))
                else:w.setValue(p[key])
        self.method_tabs.setCurrentIndex(int(p.get('DETECTION_METHOD')=='Template Matching' or p.get('COMBO_DETECTION',False)))
        self.polarity.setCurrentIndex(0 if p.get('NEGATIVE_GOING',True) else 1);self.match_method.setCurrentIndex(int(p.get('TEMPLATE_MATCH_METHOD')=='Normalized Similarity'))
        base=s['baseline'];self.baseline.setCurrentText('Disable' if base['method']=='None' else base['method']);self.base_ms.setValue(base['window_ms']);self.percentile.setValue(base['percentile']);self.frames.setValue(s['frames']);self.frame_mode.setCurrentIndex(int('Downsampling' in s['frame_mode']));self.channel.setCurrentText(s.get('channel','UG'))
    def restore_preferences(self):
        try:
            custom=self.owner.settings.value('spike_qc/custom_preset','')
            if custom:self.custom_preset=json.loads(custom)
            value=self.owner.settings.value('spike_qc/config','')
            if value:self.apply_config(json.loads(value))
            view=self.owner.settings.value('spike_qc/table_view','')
            if view:self.apply_view_config(json.loads(view))
        except Exception as e:self.failed('Saved settings unavailable: '+str(e))
    def save_settings(self):
        path,_=QFileDialog.getSaveFileName(self,'Save QC settings','','JSON (*.json)')
        if path:
            try:
                with open(path,'w',encoding='utf-8') as f:json.dump(self.settings()|{'templates':{},'table_view':self.table_view()},f,indent=2)
            except Exception as e:self.failed(str(e))
    def load_settings(self):
        path,_=QFileDialog.getOpenFileName(self,'Load QC settings','','JSON (*.json)')
        if path:
            try:
                with open(path,encoding='utf-8') as f:self.apply_config(json.load(f))
            except Exception as e:self.failed(str(e))


def install(owner):
    owner.spike_qc_dialog=SpikeQCDialog(owner);button=QPushButton('Spike QC');owner.spike_qc_button=button
    button.clicked.connect(lambda:(owner.spike_qc_dialog.show(),owner.spike_qc_dialog.raise_()))
    top=owner.centralWidget().layout().itemAt(0).layout();top.insertWidget(top.indexOf(owner.match_fov_button),button)
