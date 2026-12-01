"""Standalone test GUI for Z focus and independent AO acquisition.

Mandatory: Do not modify ANY existing MES program, code, or installation file.
All control uses the project-only short-call backend; UI checks are supplementary
to server-side limits, identity/state checks and no-replay rules.
"""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path
import time

from PySide6.QtCore import QObject, QRunnable, QThreadPool, QTimer, Signal, Qt
from PySide6.QtWidgets import (QApplication, QComboBox, QDialog, QDoubleSpinBox,
    QFormLayout, QGridLayout, QGroupBox, QHBoxLayout, QLabel, QPlainTextEdit,
    QPushButton, QSpinBox, QVBoxLayout)
from mesc_reader_app import DISPLAY_NAME

CONTROL_ROOT = Path(__file__).resolve().parent
_spec = importlib.util.spec_from_file_location("mes_control_backend_v5", CONTROL_ROOT / "controller.py")
_backend = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_backend)
MesController = _backend.MesController


class JobSignals(QObject):
    done = Signal(object)
    failed = Signal(str)
    finished = Signal()


class Job(QRunnable):
    def __init__(self, function):
        super().__init__()
        self.function = function
        self.signals = JobSignals()

    def run(self):
        try:
            self.signals.done.emit(self.function())
        except Exception as exc:
            self.signals.failed.emit(str(exc))
        finally:
            self.signals.finished.emit()


class ZControlDialog(QDialog):
    acquisition_verified = Signal(object)

    def __init__(self, parent=None, controller=None, auto_connect=True, reference=""):
        super().__init__(parent)
        self.setWindowTitle(DISPLAY_NAME + " — Z control")
        self.resize(720, 680)
        self.controller = controller or MesController()
        self.auto_connect = auto_connect
        self.pool = QThreadPool(self)
        self.pool.setMaxThreadCount(1)
        self.job = None
        self.job_kind = None
        self.waiting_intent = None
        self.last_reply = {}
        self.local_plan = None
        self.prepared_positions = None
        self.active_operation = None
        self.checked_results = set()
        self.reported_results = set()
        self.close_when_idle = False
        self.connected = False
        self.error_state = False
        self.center_initialized = False
        layout = QVBoxLayout(self)
        self.reference_label = QLabel("Match FOV reference: " + reference)
        self.reference_label.setVisible(bool(reference))
        layout.addWidget(self.reference_label)
        self.connection = QLabel("Connecting to the existing MES…" if auto_connect else "Disconnected")
        self.connection.setWordWrap(True)
        row = QHBoxLayout()
        row.addWidget(self.connection, 1)
        self.connect_button = QPushButton("Connect MES")
        self.connect_button.clicked.connect(self.connect_mes)
        row.addWidget(self.connect_button)
        self.refresh_button = QPushButton("Read position")
        self.refresh_button.clicked.connect(self.refresh)
        row.addWidget(self.refresh_button)
        layout.addLayout(row)
        self.positions = QLabel("Objective: —     AO FastZ: —     Sum: —")
        self.positions.setStyleSheet("font-size: 17px; font-weight: 600; padding: 8px;")
        layout.addWidget(self.positions)
        self.limits = QLabel("Limits will be read from MES and intersected with the approved travel window.")
        self.limits.setWordWrap(True)
        layout.addWidget(self.limits)

        focus = QGroupBox("Focus plane")
        focus_layout = QHBoxLayout(focus)
        self.axis = QComboBox()
        self.axis.addItem("Objective Z", "objective")
        self.axis.addItem("AO FastZ", "ao")
        self.jog_step = QDoubleSpinBox()
        self.jog_step.setRange(0.1, 50)
        self.jog_step.setDecimals(1)
        self.jog_step.setSingleStep(0.1)
        self.jog_step.setValue(1)
        self.jog_step.setSuffix(" µm")
        focus_layout.addWidget(self.axis)
        focus_layout.addWidget(QLabel("Step"))
        focus_layout.addWidget(self.jog_step)
        self.minus = QPushButton("− Z")
        self.plus = QPushButton("+ Z")
        self.minus.clicked.connect(lambda: self.jog(-1))
        self.plus.clicked.connect(lambda: self.jog(1))
        focus_layout.addWidget(self.minus)
        focus_layout.addWidget(self.plus)
        layout.addWidget(focus)

        stack = QGroupBox("AO Z-stack")
        stack_layout = QGridLayout(stack)
        self.center = QDoubleSpinBox()
        self.center.setRange(-1000, 1000)
        self.center.setDecimals(1)
        self.center.setSuffix(" µm")
        self.stack_step = QDoubleSpinBox()
        self.stack_step.setRange(0.1, 100)
        self.stack_step.setDecimals(1)
        self.stack_step.setValue(5)
        self.stack_step.setSuffix(" µm")
        self.layers = QSpinBox()
        self.layers.setRange(2, 1001)
        self.layers.setValue(21)
        self.average = QSpinBox()
        self.average.setRange(1, 50)
        self.average.setValue(1)
        fields = [("AO center", self.center), ("Z step", self.stack_step),
                  ("Planes", self.layers), ("Average", self.average)]
        for k, (name, widget) in enumerate(fields):
            stack_layout.addWidget(QLabel(name), k // 2, (k % 2) * 2)
            stack_layout.addWidget(widget, k // 2, (k % 2) * 2 + 1)
            widget.valueChanged.connect(self.parameters_changed)
        self.use_current = QPushButton("Center at current focus")
        self.use_current.clicked.connect(self.center_current)
        self.geometry_label = QLabel()
        self.geometry_label.setWordWrap(True)
        stack_layout.addWidget(self.use_current, 2, 0, 1, 2)
        stack_layout.addWidget(self.geometry_label, 2, 2, 1, 2)
        self.apply_button = QPushButton("Apply parameters")
        self.start_button = QPushButton("Start AO stack")
        self.capture_button = QPushButton("Capture frame")
        self.stop_button = QPushButton("Stop acquisition")
        self.apply_button.clicked.connect(self.prepare)
        self.start_button.clicked.connect(self.start_stack)
        self.capture_button.clicked.connect(self.capture)
        self.stop_button.clicked.connect(self.stop_owned)
        stack_layout.addWidget(self.apply_button, 3, 0)
        stack_layout.addWidget(self.start_button, 3, 1)
        stack_layout.addWidget(self.capture_button, 3, 2)
        stack_layout.addWidget(self.stop_button, 3, 3)
        self.effective = QLabel("Enter the geometry, then Apply. Starting is a separate action.")
        self.effective.setWordWrap(True)
        stack_layout.addWidget(self.effective, 4, 0, 1, 4)
        layout.addWidget(stack)
        self.activity = QLabel("Supervised mock operation: laser and PMTs remain OFF.")
        self.activity.setWordWrap(True)
        layout.addWidget(self.activity)
        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setMaximumBlockCount(300)
        layout.addWidget(self.log, 1)
        footer = QLabel("MES remains the hardware owner. Closing this window never quits MATLAB or moves an axis.\n"
                        "Position feedback is the native MES readback; independent encoder/optical calibration is not established.")
        footer.setWordWrap(True)
        footer.setStyleSheet("color: #666;")
        layout.addWidget(footer)
        self.timer = QTimer(self)
        self.timer.setInterval(3000)
        self.timer.timeout.connect(self.refresh)
        self.parameters_changed()
        self.update_enabled()

    def showEvent(self, event):
        super().showEvent(event)
        if self.auto_connect and not self.connected and not self.job:
            QTimer.singleShot(0, self.connect_mes)

    def note(self, text):
        self.log.appendPlainText(time.strftime("%H:%M:%S  ") + text)

    def submit(self, description, function, receive=None, kind="operation", intent="control"):
        if self.job:
            # One deliberate click may wait for a READ, never for another action.
            # Keep the click's baseline and discard it if the read changes it.
            if self.job_kind == "status" and kind == "operation" and self.waiting_intent is None:
                baseline = dict(self.controller.snapshot or {})
                pending = self.last_reply.get("pending") or {}
                self.waiting_intent = dict(description=description, function=function, receive=receive,
                    baseline=baseline, planId=self.controller.prepared_plan_id,
                    pendingId=pending.get("id"), intent=intent)
                self.activity.setText("Finishing position read before sending this click once…")
                self.update_enabled()
            return
        if description:
            self.activity.setText(description)
            self.note(description)
        job = Job(function)
        self.job = job
        self.job_kind = kind
        job.signals.done.connect(receive or self.receive)
        job.signals.failed.connect(self.failed)
        job.signals.finished.connect(self.job_finished)
        self.update_enabled()
        self.pool.start(job)

    def job_finished(self):
        self.job = None
        self.job_kind = None
        self.update_enabled()
        if self.close_when_idle:
            self.close_when_idle = False
            self.waiting_intent = None
            if not self.last_reply.get("pending"):
                QTimer.singleShot(0, self.close)
                return
        if self.waiting_intent:
            action, self.waiting_intent = self.waiting_intent, None
            s = self.controller.snapshot or {}
            pending = self.last_reply.get("pending") or {}
            if action["intent"] == "stop":
                valid = (pending.get("id") == action["pendingId"] and pending.get("kind") == "acquisition"
                         and not self.controller.stop_requested and not pending.get("stopAttempted"))
            else:
                valid = (not pending and s.get("stopped") and s.get("pmtOff") and not self.controller.unknown
                    and all(abs(s.get(k,float("inf"))-action["baseline"].get(k,float("-inf")))<=0.051
                            for k in ("objectiveUm","fastZUm"))
                    and (action["planId"] is None or action["planId"] == self.controller.prepared_plan_id))
            if self.connected and not self.error_state and valid:
                self.submit(action["description"], action["function"], action["receive"], intent=action["intent"])
                return
            self.note("State changed during the read. The waiting click was NOT sent; inspect the fresh values and click again.")
            self.activity.setText("State changed; no command sent.")
            self.update_enabled()
        QTimer.singleShot(0, self.maybe_verify)

    def failed(self, text):
        self.error_state = True
        self.activity.setText(text)
        self.note(text)
        self.timer.stop()
        if not self.controller.token:
            self.connected = False
            self.connection.setText("MES connection unavailable. In the existing MATLAB run once:\n"
                                    "enableservice('AutomationServer', true)")
        elif self.controller.reply:
            self.last_reply = self.controller.reply
            if "MESZ5:Connection" in text:
                self.connected = False
        self.local_plan = None

    def connect_mes(self):
        if self.job:
            return
        self.submit("Attaching to the existing MES; no movement or acquisition…", self.controller.connect)

    def refresh(self):
        if self.job or not self.connected:
            return
        self.submit("", self.controller.status, kind="status")

    def receive(self, reply):
        self.error_state = False
        self.last_reply = reply
        self.connected = bool(self.controller.token)
        s = reply.get("snapshot", {})
        if self.local_plan is not None:
            prepared = (reply.get("preparedPlan") or {}).get("requested", {})
            if not prepared or not self.controller.prepared_plan_id:
                self.local_plan = None
            elif self.prepared_positions and any(abs(a-b)>0.051 for a,b in zip(
                self.prepared_positions, (s.get("objectiveUm", float("inf")),s.get("fastZUm",float("inf")))
            )):
                self.local_plan = None
                self.controller.prepared_plan_id = None
                self.effective.setText("Focus changed after Apply. Apply the stack parameters again.")
        if s:
            self.positions.setText(f"Objective: {s['objectiveUm']:.3f} µm     AO: {s['fastZUm']:.3f} µm     Sum: {s['sumUm']:.3f} µm")
            origin = reply.get("originUm", s["objectiveUm"])
            low = max(s["objectiveMinUm"], origin - 5000)
            high = min(s["objectiveMaxUm"], origin + 5000)
            self.limits.setText(f"Objective window: {low:.1f} to {high:.1f} µm.  AO: {s['fastZMinUm']:.1f} to {s['fastZMaxUm']:.1f} µm.  Stack span ≤100 µm.")
            self.connection.setText("MES connected · " + s.get("state", "Unknown"))
            if not self.center_initialized:
                self.center.setValue(s["fastZUm"])
                self.center_initialized = True
        pending = reply.get("pending")
        if pending:
            self.activity.setText("Waiting for " + pending["kind"] + " · " + pending["id"][:8])
        elif reply.get("uncertain"):
            self.activity.setText("Outcome uncertain. Recheck status; no movement will be replayed.")
        else:
            self.activity.setText("Ready" if s.get("stopped") else "MES is busy")
        result = reply.get("lastResult") or {}
        if result.get("id") and result.get("id") == self.active_operation and not pending and result.get("id") not in self.reported_results:
            self.reported_results.add(result["id"])
            self.note("Terminal result: " + result.get("status", "unknown") + " / " + result.get("stopReason", ""))
            if result.get("error"):
                self.note("Result error: " + result["error"])
            if result.get("imageFile"):
                self.note("Capture pixels and viewport saved: " + result["imageFile"])
        self.timer.start()

    def geometry(self):
        span = self.stack_step.value() * (self.layers.value() - 1)
        return self.center.value() - span / 2, self.stack_step.value(), self.layers.value(), self.average.value()

    def parameters_changed(self, *_):
        self.local_plan = None
        self.controller.prepared_plan_id = None
        start, step, layers, average = self.geometry()
        self.geometry_label.setText(f"AO {start:.1f} → {start + step * (layers-1):.1f} µm · span {step*(layers-1):.1f} µm")
        self.update_enabled()

    def center_current(self):
        if self.controller.snapshot:
            self.center.setValue(self.controller.snapshot["fastZUm"])

    def jog(self, sign):
        self.local_plan = None
        axis = self.axis.currentData()
        delta = sign * self.jog_step.value()
        self.submit(f"Moving {axis} by {delta:+.1f} µm once…", lambda: self.controller.focus_relative(axis, delta))

    def prepare(self):
        geometry = self.geometry()
        def receive(reply):
            self.receive(reply)
            self.local_plan = geometry
            self.prepared_positions = (reply["snapshot"]["objectiveUm"],reply["snapshot"]["fastZUm"])
            p = reply["preparedPlan"]["requested"]
            end = p["startFastZUm"] + (p["layers"]-1) * p["stepUm"]
            self.effective.setText(f"Verified: AO {p['startFastZUm']:.1f} → {end:.1f} µm; {p['layers']} planes; "
                                   f"{p['stepUm']:.1f} µm steps; average {p['average']}. Objective stays fixed.")
        self.submit("Preparing and reading back an independent AO stack; no acquisition…",
                    lambda: self.controller.prepare_stack(*geometry), receive)

    def started(self, reply):
        self.receive(reply)
        self.active_operation = reply["id"]
        self.local_plan = None

    def start_stack(self):
        self.submit("Starting the verified AO stack once…", self.controller.start_stack, self.started)

    def capture(self):
        self.local_plan = None
        self.submit("Capturing one frame once…", self.controller.capture, self.started)

    def stop_owned(self):
        self.submit("Stop requested once. Resolve MES’s native keep/discard prompt if shown; waiting for its terminal result…", self.controller.stop_owned, intent="stop")

    def maybe_verify(self):
        if self.job or self.last_reply.get("pending"):
            return
        result = self.last_reply.get("lastResult") or {}
        operation = result.get("id")
        if not operation or operation != self.active_operation or operation in self.checked_results:
            return
        self.checked_results.add(operation)
        if result.get("taskClass") == "AOZStackTask" and result.get("finished") and not result.get("error"):
            def receive(verified):
                self.note("Verified new AO unit: " + verified["sourceUnit"])
                self.note("Read-only image export: " + verified.get("exportDirectory", ""))
                self.activity.setText("AO stack complete and image data verified · " + verified["sourceUnit"])
                self.acquisition_verified.emit(verified)
            self.submit("Verifying exact AO unit and downloading a private image copy…",
                        lambda: self.controller.verify_stack_result(result), receive, kind="verification")
        elif result.get("imageFile"):
            self.acquisition_verified.emit(result)

    def update_enabled(self):
        if not hasattr(self, "stop_button"):
            return
        idle_worker = self.job is None or self.job_kind == "status"
        idle_worker = idle_worker and self.waiting_intent is None
        pending = self.last_reply.get("pending")
        s = self.controller.snapshot or {}
        ready = bool(self.connected and idle_worker and not pending and not self.controller.unknown and not self.error_state
                     and s.get("stopped") and s.get("pmtOff"))
        result = self.last_reply.get("lastResult") or {}
        if (result.get("id") == self.active_operation and result.get("taskClass") == "AOZStackTask"
                and result.get("finished") and result.get("id") not in self.checked_results):
            ready = False
        self.connect_button.setVisible(not self.connected)
        self.connect_button.setEnabled(idle_worker)
        self.refresh_button.setEnabled(self.connected and self.job is None and self.waiting_intent is None)
        for widget in (self.axis, self.jog_step, self.plus, self.minus, self.center, self.stack_step,
                       self.layers, self.average, self.use_current, self.apply_button, self.capture_button):
            widget.setEnabled(ready)
        self.start_button.setEnabled(ready and self.local_plan == self.geometry() and bool(self.controller.prepared_plan_id))
        self.stop_button.setEnabled(bool(self.connected and idle_worker and pending and pending.get("kind") == "acquisition"
                                        and not self.controller.stop_requested and not pending.get("stopAttempted")))

    def closeEvent(self, event):
        if self.job or self.last_reply.get("pending"):
            if self.job and not self.last_reply.get("pending"):
                self.close_when_idle = True
                self.waiting_intent = None
                self.timer.stop()
            self.activity.setText("Wait for the current call/acquisition, or use Stop acquisition, before closing.")
            event.ignore()
            return
        self.timer.stop()
        self.controller.close()
        self.connected = False
        event.accept()


def main():
    from mesc_reader_app.qt_setup import configure_light_theme
    from mesc_reader_app.window import STYLE
    app = QApplication.instance() or QApplication([])
    configure_light_theme(app)
    app.setStyleSheet(STYLE)
    dialog = ZControlDialog()
    dialog.show()
    return app.exec()
