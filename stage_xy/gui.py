"""Supervised stage proof GUI. Mandatory: Do not modify ANY existing MES
program, code, or installation file. No FOV correction or MES commands.
"""
import sys
from PySide6.QtCore import QObject, Signal, QThread
from PySide6.QtWidgets import (QApplication,QWidget,QVBoxLayout,QHBoxLayout,
    QPushButton,QLabel,QComboBox,QDoubleSpinBox,QPlainTextEdit)
from controller import Controller


class Worker(QThread):
    done=Signal(object,str)
    def __init__(self, fn): super().__init__(); self.fn=fn
    def run(self):
        try: self.done.emit(self.fn(),"")
        except Exception as exc: self.done.emit(None,str(exc))


class Window(QWidget):
    def __init__(self):
        super().__init__(); self.setWindowTitle("MESC Hacker — Thorlabs XY stage tester")
        self.resize(780,480); self.controller=Controller(); self.worker=None
        layout=QVBoxLayout(self)
        layout.addWidget(QLabel("MCM301 • supervised channel jogs • no homing / zeroing / settings writes"))
        self.devices=QComboBox(); self.scan=QPushButton("Scan USB"); self.connect=QPushButton("Connect")
        row=QHBoxLayout(); row.addWidget(self.devices,1); row.addWidget(self.scan); row.addWidget(self.connect); layout.addLayout(row)
        self.readout=QLabel("Disconnected. Stage X/Y direction is not yet optically calibrated.")
        layout.addWidget(self.readout)
        row=QHBoxLayout(); self.step=QDoubleSpinBox(); self.step.setRange(.25,10); self.step.setValue(1); self.step.setSuffix(" µm")
        row.addWidget(QLabel("Step")); row.addWidget(self.step); self.moves=[]
        for slot in (1,2):
            for sign,label in ((-1,"−"),(1,"+")):
                button=QPushButton(f"Ch {slot} {label}"); self.moves.append(button); row.addWidget(button)
                button.clicked.connect(lambda _,s=slot,d=sign:self.move(s,d))
        layout.addLayout(row)
        row=QHBoxLayout(); self.refresh=QPushButton("Read position"); self.stop=QPushButton("STOP current move"); self.stop.setStyleSheet("background:#9e2525;color:white;font-weight:bold;padding:8px")
        self.disconnect=QPushButton("Disconnect"); row.addWidget(self.refresh); row.addWidget(self.stop); row.addWidget(self.disconnect); layout.addLayout(row)
        layout.addWidget(QLabel("Test bounds: ≤10 µm/click, ±100 µm from connection position, intersected with native limits.\nReadback is controller-reported; physical accuracy and image-to-stage signs remain unverified."))
        self.log=QPlainTextEdit(); self.log.setReadOnly(True); layout.addWidget(self.log)
        self.scan.clicked.connect(self.rescan); self.connect.clicked.connect(self.attach)
        self.refresh.clicked.connect(lambda:self.run(self.controller.snapshot,self.show_states))
        self.stop.clicked.connect(self.controller.cancel.set)
        self.disconnect.clicked.connect(lambda:self.run(self.controller.close,lambda _:self.readout.setText("Disconnected")))
        self.rescan()

    def controls(self):
        busy=self.worker is not None; connected=self.controller.h>=0
        self.scan.setEnabled(not busy and not connected); self.connect.setEnabled(not busy and not connected and not self.controller.fault)
        self.devices.setEnabled(not busy and not connected); self.step.setEnabled(not busy)
        for button in self.moves: button.setEnabled(connected and not busy and not self.controller.fault)
        self.refresh.setEnabled(connected and not busy); self.disconnect.setEnabled(connected and not busy)
        self.stop.setEnabled(busy and connected)

    def run(self,fn,success):
        if self.worker is not None: return  # discard extra clicks, never queue
        self.worker=Worker(fn); self.worker.done.connect(lambda value,error:self.finished(value,error,success))
        self.worker.start(); self.controls()

    def finished(self,value,error,success):
        worker=self.worker; worker.wait(); self.worker=None
        if error: self.log.appendPlainText("ERROR: "+error)
        else: success(value)
        worker.deleteLater(); self.controls()

    def rescan(self):
        def show(devices):
            self.devices.clear()
            for d in devices: self.devices.addItem(f'{d["port"]} • {d["serial"]} • MCM301',d)
            self.log.appendPlainText(f"Found {len(devices)} MCM301 device(s). Audit: {self.controller.audit_path}")
        self.run(self.controller.devices,show)

    def attach(self):
        d=self.devices.currentData()
        if d: self.run(lambda:self.controller.connect(d),self.show_states)

    def show_states(self,states):
        text="\n".join(f'Ch {s}  {x["model"]}  {x["position_um"]:.3f} µm  ({x["encoder"]} counts)  status {x["status"]:#x}  enabled {x["enabled"]}' for s,x in states.items())
        self.readout.setText(text); self.log.appendPlainText(text)

    def move(self,slot,sign):
        if self.worker is not None: return
        self.controller.cancel.clear(); step=sign*self.step.value()
        self.log.appendPlainText(f"Request channel {slot}: {step:+g} µm (one dispatch)")
        self.run(lambda:self.controller.move(slot,step),self.show_states)

    def closeEvent(self,event):
        if self.worker is not None:
            self.log.appendPlainText("Wait for the current operation; Stop is available during a move."); event.ignore(); return
        self.controller.close(); event.accept()


if __name__=="__main__":
    app=QApplication(sys.argv); window=Window(); window.show(); sys.exit(app.exec())
