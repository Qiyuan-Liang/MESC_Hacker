"""Offline bead-calibration workbench. No SDK, MATLAB or hardware imports.

Mandatory: Do not modify ANY existing MES program, code, or installation file.
CSV templates and JSON drafts are written only under this project's runtime.
"""
import csv
import io
import json
from pathlib import Path
import sys
import uuid

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from fov_motion.calibration import fit_calibration
from PySide6.QtWidgets import (QApplication,QComboBox,QFileDialog,QFormLayout,
    QHBoxLayout,QLabel,QLineEdit,QPlainTextEdit,QPushButton,QVBoxLayout,QWidget)

RUNTIME=Path(__file__).resolve().parents[1]/'stage_xy'/'runtime'/'calibration'


class CalibrationWindow(QWidget):
    def __init__(self):
        super().__init__();self.setWindowTitle('FOV bead calibration — offline measurements');self.resize(960,720)
        layout=QVBoxLayout(self)
        label=QLabel('Fit direction, scale and coupling from before/after bead images and actual reported travel.\n'
            'No connection, acquisition or movement. Saved calibrations remain drafts until independently validated.')
        label.setWordWrap(True);layout.addWidget(label)
        form=QFormLayout();self.mode=QComboBox();self.mode.addItems(['XY — Thorlabs ch1 / ch2','Z — MES objective','Z — MES AO','XYZ — coupled model'])
        form.addRow('Calibration',self.mode);self.identity=QLineEdit();self.identity.setPlaceholderText('Device/stage serials + objective/zoom + Z route + recording IDs')
        form.addRow('Optical/device identity',self.identity);layout.addLayout(form)
        row=QHBoxLayout();load=QPushButton('Load measurements CSV');load.clicked.connect(self.load_csv)
        template=QPushButton('Save blank CSV template');template.clicked.connect(self.save_template)
        row.addWidget(load);row.addWidget(template);layout.addLayout(row)
        self.measurements=QPlainTextEdit();layout.addWidget(self.measurements,1)
        self.mode.currentIndexChanged.connect(self.update_header);self.update_header()
        fit=QPushButton('Fit calibration draft');fit.clicked.connect(self.fit);layout.addWidget(fit)
        self.result=QPlainTextEdit();self.result.setReadOnly(True);layout.addWidget(self.result,1)
        self.status=QLabel('For each pair, record the actual actuator delta and observed feature shift, all in µm. Include both signs and held-out repeats.')
        self.status.setWordWrap(True);layout.addWidget(self.status)

    def specification(self):
        if self.mode.currentIndex()==0:return ['ch1','ch2'],['image_x_um','image_y_um']
        if self.mode.currentIndex()==1:return ['objective'],['image_z_um']
        if self.mode.currentIndex()==2:return ['ao'],['image_z_um']
        return ['ch1','ch2','z'],['image_x_um','image_y_um','image_z_um']

    def header(self):
        axes,images=self.specification();return [f'axis{i+1}_um' for i in range(len(axes))]+images

    def update_header(self):
        self.measurements.setPlaceholderText(','.join(self.header())+'\nPaste measured before/after displacement pairs here. No synthetic samples are inserted.')

    def load_csv(self):
        path,_=QFileDialog.getOpenFileName(self,'Read measured bead displacements','','CSV (*.csv)')
        if path:
            try:self.measurements.setPlainText(Path(path).read_text(encoding='utf-8-sig'))
            except Exception as exc:self.status.setText(str(exc))

    def save_template(self):
        RUNTIME.mkdir(parents=True,exist_ok=True);path=RUNTIME/(uuid.uuid4().hex+'_measurements.csv')
        path.write_text(','.join(self.header())+'\n',encoding='utf-8')
        self.status.setText('Blank measurement template: '+str(path))

    def fit(self):
        try:
            axes,images=self.specification();rows=list(csv.DictReader(io.StringIO(self.measurements.toPlainText())))
            if not rows or any(k not in rows[0] for k in self.header()):raise ValueError('CSV header must be '+','.join(self.header()))
            a=[[float(row[f'axis{i+1}_um']) for i in range(len(axes))] for row in rows]
            b=[[float(row[k]) for k in images] for row in rows]
            result=fit_calibration(a,b,axes,self.identity.text())
            RUNTIME.mkdir(parents=True,exist_ok=True);path=RUNTIME/(uuid.uuid4().hex+'_draft.json')
            path.write_text(json.dumps(result,indent=2,allow_nan=False),encoding='utf-8')
            self.result.setPlainText(json.dumps(result,indent=2));self.status.setText('Draft saved; actuation remains disabled: '+str(path))
        except Exception as exc:self.status.setText('Calibration not accepted: '+str(exc))


if __name__=='__main__':
    app=QApplication([]);window=CalibrationWindow();window.show();raise SystemExit(app.exec())
