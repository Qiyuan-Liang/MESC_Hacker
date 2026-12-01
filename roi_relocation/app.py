"""Separate ROI relocation workbench; no import by the main MESC Hacker GUI.
Mandatory: Do not modify ANY existing MES program, code, or installation file.
Only the explicit MES pattern-load button can change runtime Line geometry.
"""
import json,sys
from pathlib import Path
root=Path(__file__).resolve().parents[1];sys.path[:0]=[str(root),str(root/'mesc_hacker_femtoapi/src')]
import numpy as np
from PySide6.QtCore import QThreadPool
from PySide6.QtWidgets import (QApplication,QMainWindow,QWidget,QVBoxLayout,QHBoxLayout,QFormLayout,QComboBox,QPushButton,
    QLabel,QDoubleSpinBox,QPlainTextEdit,QTableWidget,QTableWidgetItem,QFileDialog,QMessageBox,QSplitter)
import pyqtgraph as pg
from mesc_reader_app.workers import Worker
from mesc_reader_app.qt_setup import configure_light_theme
from mesc_reader_app.window import STYLE
from roi_relocation import api
from roi_relocation.core import anchor_transform,center,fit_landmarks
from roi_relocation.matching import match_anchor


class RoiWindow(QMainWindow):
    def __init__(self):
        super().__init__();self.setWindowTitle('ROI Relocation Test — standalone prototype');self.resize(1450,940)
        self.source=None;self.reference=None;self.current=None;self.result=None;self.transform=None;self.visual=None;self.job=None;self.mes=None
        self.pool=QThreadPool(self);self.pool.setMaxThreadCount(1)
        widget=QWidget();self.setCentralWidget(widget);layout=QVBoxLayout(widget)
        title=QLabel('ROI relocation · Recorded scan coordinates → current MES scan coordinates (µm) · No scan/start or stage commands')
        title.setWordWrap(True);layout.addWidget(title)
        split=QSplitter();layout.addWidget(split,1);left=QWidget();settings=QVBoxLayout(left);form=QFormLayout()
        self.connect_button=QPushButton('Read open MESc files (FemtoAPI)');self.connect_button.clicked.connect(self.connect_api);settings.addWidget(self.connect_button)
        self.source_combo=QComboBox();self.target_combo=QComboBox();form.addRow('Old ROI recording',self.source_combo);form.addRow('Recorded target Z stack',self.target_combo)
        self.read_button=QPushButton('Read ROIs and linked anchor');self.read_button.clicked.connect(self.read_source);form.addRow(self.read_button)
        self.match_button=QPushButton('Match anchor to recorded stack');self.match_button.clicked.connect(self.match_recorded);form.addRow(self.match_button)
        notice=QLabel('A recorded target is a software test, not a new physical FOV match. For a no-sample MES load test use current placement below.')
        notice.setWordWrap(True);form.addRow(notice)
        self.delta=[]
        for axis,value in zip('XYZ',(10,-6,4)):
            s=QDoubleSpinBox();s.setRange(-50000,50000);s.setDecimals(3);s.setValue(value);s.setSuffix(' µm');self.delta.append(s);form.addRow('Test Δ'+axis,s)
        self.sim_button=QPushButton('Preview known translation');self.sim_button.clicked.connect(self.simulate);form.addRow(self.sim_button)
        self.landmarks_button=QPushButton('Fit paired 3D landmarks JSON…');self.landmarks_button.clicked.connect(self.landmarks);form.addRow(self.landmarks_button)
        self.mes_button=QPushButton('Read MES placement (read-only)');self.mes_button.clicked.connect(self.prepare_mes);form.addRow(self.mes_button)
        self.load_button=QPushButton('Load into Pattern 2 and keep — review pending');self.load_button.setToolTip('Pattern 2 already contains the20 verified Line ROIs. Automatic writes are paused while native sampling changes are reviewed. Entry1 is reserved for background and must not be offered as a scan destination.');self.load_button.clicked.connect(self.load_mes);form.addRow(self.load_button)
        self.restore_button=QPushButton('Restore original MES pattern');self.restore_button.clicked.connect(self.restore_mes);form.addRow(self.restore_button)
        self.export_button=QPushButton('Export coordinates / transform');self.export_button.clicked.connect(self.export);form.addRow(self.export_button)
        settings.addLayout(form);settings.addStretch();split.addWidget(left)
        right=QWidget();display=QVBoxLayout(right);self.status=QLabel('Read-only until an explicit MES configuration load. Laser COM6/COM7 and Thorlabs COM12 are never accessed.')
        self.status.setWordWrap(True);self.status.setStyleSheet('background:#e9f1f7;padding:10px;font-weight:600');display.addWidget(self.status)
        self.graphics=pg.GraphicsLayoutWidget();self.graphics.setBackground('w');display.addWidget(self.graphics,1)
        self.old_plot=self.graphics.addPlot(row=0,col=0,title='Old anchor + recorded ROIs');self.new_plot=self.graphics.addPlot(row=0,col=1,title='Target / relocated ROIs')
        self.depth_plot=self.graphics.addPlot(row=1,col=0,title='ROI X / Z relative to anchor');self.profile=self.graphics.addPlot(row=1,col=1,title='Axial match quality')
        self.profile.setLabel('bottom','Recorded stack depth',units='µm');self.profile.setLabel('left','ZNCC')
        for plot in (self.old_plot,self.new_plot):plot.setAspectLocked();plot.setLabel('bottom','MES scan X',units='µm');plot.setLabel('left','MES scan Y',units='µm')
        self.depth_plot.setLabel('bottom','X from anchor',units='µm');self.depth_plot.setLabel('left','Z from anchor',units='µm')
        self.table=QTableWidget(0,8);self.table.setHorizontalHeaderLabels(['ROI','Old X','Old Y','Old Z','New X','New Y','New Z','Distance to anchor']);display.addWidget(self.table)
        self.log=QPlainTextEdit();self.log.setReadOnly(True);self.log.setMaximumHeight(110);display.addWidget(self.log);split.addWidget(right);split.setSizes([390,1060]);self.buttons()
    def buttons(self):
        busy=self.job is not None
        for button in (self.connect_button,self.read_button,self.match_button,self.sim_button,self.landmarks_button,self.mes_button,self.load_button,self.restore_button,self.export_button):button.setEnabled(not busy)
        for button in (self.match_button,self.sim_button,self.landmarks_button,self.mes_button):button.setEnabled(not busy and self.source is not None)
        self.read_button.setEnabled(not busy and self.source_combo.currentData() is not None)
        locked=self.mes is not None and (self.mes.loaded or self.mes.unknown)
        if locked:
            for button in (self.connect_button,self.read_button,self.match_button,self.sim_button,self.landmarks_button,self.mes_button):button.setEnabled(False)
        self.load_button.setEnabled(False)
        self.restore_button.setEnabled(not busy and self.mes is not None and self.mes.loaded and not self.mes.unknown)
        self.export_button.setEnabled(not busy and self.result is not None)
    def work(self,fn,receive):
        if self.job:return
        self.job=Worker(lambda cancel,progress:fn());self.job.signals.result.connect(receive);self.job.signals.error.connect(self.failed)
        self.job.signals.finished.connect(self.finished);self.buttons();self.pool.start(self.job)
    def finished(self):self.job=None;self.buttons()
    def failed(self,text):self.status.setText('Stopped: '+text);self.log.appendPlainText(text)
    def connect_api(self):
        def receive(entries):
            self.source_combo.clear();self.target_combo.clear()
            for entry in entries:
                for u in entry['units']:
                    b=u['base'];label=u['handle']+' · '+str(b.get('comment') or b.get('methodType'))
                    if b.get('methodType') in ('multiROILineScan','multiROIMultiCube','multiROIChessboard','multiROITransverseRibbon','multiROILongitudinalRibbon'):
                        self.source_combo.addItem(label,u['handle'])
                    if b.get('methodType')=='zStack':self.target_combo.addItem(label,u['handle'])
            i=self.source_combo.findText('MZ_puff_1',flags=__import__('PySide6.QtCore',fromlist=['Qt']).Qt.MatchFlag.MatchContains)
            if i>=0:self.source_combo.setCurrentIndex(i)
            self.status.setText('Open-file catalog read. Select the source scan; files remain owned by MESc.')
        self.work(api.catalog,receive)
    def read_source(self):
        handle=self.source_combo.currentData()
        def read():
            source=api.read_rois(handle);return source,api.read_anchor(source)
        def receive(value):
            self.source,self.reference=value;self.result=None;self.transform=None;self.visual=None
            self.status.setText(f"Read {len(self.source['rois'])} recorded scan ROIs; linked anchor {self.source['referenceHandle']}. Source is unchanged.")
            self.render()
        self.work(read,receive)
    def accept(self,t,quality,visual=None):
        self.transform=t;self.result=api.proposal(self.source,t,quality);self.visual=visual
        self.status.setText(f"{len(self.result['rois'])} ROI proposals · {t.method} · "+('review required: '+str(quality.get('flags')) if quality.get('flags') else str(quality.get('mode','recorded-image estimate')))+' · Cell identity unverified')
        self.log.appendPlainText(json.dumps(dict(transform=t.as_dict(),quality={k:v for k,v in quality.items() if k!='registration'})))
        self.render();self.buttons()
    def simulate(self):
        a=center(self.reference['identity']['viewport']);t=anchor_transform(a,a+[s.value() for s in self.delta]);self.accept(t,dict(mode='known_translation_simulation',acceptedForCoordinateProposal=False))
    def match_recorded(self):
        handle=self.target_combo.currentData()
        if not handle:return
        def match():
            current=api.read_volume(handle);self.current=current;return match_anchor(self.reference,current)
        self.status.setText('Reading recorded stack and calculating the anchor transform; no microscope operation.')
        self.work(match,lambda value:self.accept(*value))
    def landmarks(self):
        path,_=QFileDialog.getOpenFileName(self,'Paired 3D landmarks JSON',str(api.RUNTIME),'JSON (*.json)')
        if not path:return
        try:
            data=json.loads(Path(path).read_text());t,q=fit_landmarks(data['oldXYZ_um'],data['currentXYZ_um'],data.get('toleranceUm',1));self.accept(t,dict(q,mode='paired_landmarks',acceptedForCoordinateProposal=q['withinTolerance']))
        except Exception as exc:self.failed(str(exc))
    def prepare_mes(self):
        def read():
            from .mes_config import MesPlacementReader
            if self.mes is None:self.mes=MesPlacementReader()
            return self.mes.inspect()
        def receive(r):
            s=r['snapshot'];a=center(self.reference['identity']['viewport'])
            b=np.asarray(s['translation']).reshape(3)+np.asarray(s['rotation'])@[s['width']/2,s['height']/2,0];b[2]=s['objectiveUm']+s['fastZUm']
            self.accept(anchor_transform(a,b),dict(mode='MES_placement_mock',acceptedForCoordinateProposal=False,
                note='Places the old geometry near current reported focus. This is NOT image registration or cell retrieval.'))
        self.work(read,receive)
    def load_mes(self):
        self.status.setText('Pattern2 already contains20 kept Line ROIs. Further native writes are on hold for sampling-coupling review. No background entry write or automatic restoration will run.')
    def restore_mes(self):self.work(self.mes.restore,lambda r:self.status.setText('Original MES pattern collection restored and verified. No scan/start.'))
    def export(self):
        try:self.status.setText('Saved: '+str(api.save_proposal(self.result)))
        except Exception as exc:self.failed(str(exc))
    def render(self):
        if self.reference is None:return
        from mesc_reader_app.matching_window import calibrated_normalize
        for plot in (self.old_plot,self.new_plot,self.depth_plot,self.profile):plot.clear()
        v=self.reference['identity']['viewport'];old=np.asarray(self.reference['pixels'])[0];pitch=self.reference['pixel_size_xy_um']
        self.image(self.old_plot,calibrated_normalize(old),v,pitch)
        if self.visual is not None:self.image(self.new_plot,calibrated_normalize(self.visual['current'][0]),self.visual['currentViewport'],self.visual['pitch'])
        for roi in self.source['rois']:
            p=np.asarray(roi['outlineXYZ_um']);self.old_plot.plot(p[:,0],p[:,1],pen=pg.mkPen('#00a0aa',width=2))
        if self.result:
            self.table.setRowCount(len(self.result['rois']))
            for i,r in enumerate(self.result['rois']):
                p=np.asarray(r['new']['outlineXYZ_um']);self.new_plot.plot(p[:,0],p[:,1],pen=pg.mkPen('#bd3895',width=2))
                a=np.array(r['old']['centerXYZ_um'])-self.transform.old_anchor;b=np.array(r['new']['centerXYZ_um'])-self.transform.new_anchor
                self.depth_plot.plot([a[0]],[a[2]],pen=None,symbol='o',symbolBrush='#00a0aa');self.depth_plot.plot([b[0]],[b[2]],pen=None,symbol='x',symbolBrush='#bd3895')
                for j,value in enumerate([r['number'],*r['old']['centerXYZ_um'],*r['new']['centerXYZ_um'],r['distanceFromNewAnchorUm']]):self.table.setItem(i,j,QTableWidgetItem(str(value) if j==0 else f'{value:.3f}'))
            registration=self.result['quality'].get('registration')
            if registration:self.profile.plot(registration['zPositions_um'],registration['znccProfile'],pen='#246e80',symbol='o')
        else:self.table.setRowCount(0)
        self.table.resizeColumnsToContents()
    @staticmethod
    def image(plot,image,v,pitch):
        from PySide6.QtGui import QTransform
        from scipy.spatial.transform import Rotation
        r=Rotation.from_quat(v['geomTransRot']).as_matrix();t=v['geomTransTransl']
        item=pg.ImageItem(image,axisOrder='row-major')
        item.setTransform(QTransform(r[0,0]*pitch[0],r[1,0]*pitch[0],r[0,1]*pitch[1],r[1,1]*pitch[1],t[0],t[1]));plot.addItem(item)
    def closeEvent(self,event):
        if self.job:event.ignore();self.status.setText('Wait for the current operation; it will not be replayed.');return
        if self.mes:
            if self.mes.loaded:
                QMessageBox.warning(self,'MES pattern still loaded','Restore the original pattern before closing this testing workbench.');event.ignore();return
            try:
                if not self.mes.close():event.ignore();return
            except Exception as exc:self.failed(str(exc));event.ignore();return
        event.accept()


def main():
    app=QApplication(sys.argv);configure_light_theme(app);app.setStyleSheet(STYLE);w=RoiWindow();w.show();return app.exec()
if __name__=='__main__':raise SystemExit(main())
