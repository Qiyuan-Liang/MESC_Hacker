"""Axis-explicit supervised mock Z GUI. Closed-loop FOV integration is disabled.

MANDATORY: Do not modify ANY existing MES program, code, or installation file.
No action is sent at startup; native Objective/FastZ routes are separately bounded.
"""
import json
import time
import tkinter as tk

from mes_objective_jog_gui import JogConsole
from z_control_protocol import ZMailbox, STEPS, axis_envelope, target_allowed, verify_motion_report


def configured(heartbeat, axis, step):
    if not heartbeat or heartbeat.get('activeAxis') != axis or heartbeat.get('jogStepUm') != step:
        return False
    d = heartbeat.get('display', {})
    if axis == 'objective':
        return d.get('objectiveModeSelected') is True and d.get('stepUm') == step
    return axis == 'fastz' and d.get('fastZEnabled') is True


def ready(heartbeat, pending, confirmed, now=None):
    now = time.time() if now is None else now
    return bool(heartbeat and heartbeat.get('protocol') == 4 and heartbeat.get('state') == 'ready'
        and heartbeat.get('transport') == 'foreground' and pending is None and confirmed
        and 0 <= now-heartbeat.get('timestamp', 0) < 3 and not heartbeat.get('faulted')
        and not heartbeat.get('inspectionError') and heartbeat.get('display', {}).get('idleUi') is True
        and heartbeat.get('display', {}).get('pmtOff') is True)


def may_move(heartbeat, pending, arm_id, expires, confirmed, axis, step, direction, now=None):
    now = time.time() if now is None else now
    return bool(ready(heartbeat, pending, confirmed, now) and axis in ('objective', 'fastz')
        and direction in ('up', 'down') and arm_id and heartbeat.get('armId') == arm_id
        and now < expires and configured(heartbeat, axis, step)
        and target_allowed(heartbeat, axis, direction))


class ZConsole(JogConsole):
    mailbox_factory = ZMailbox

    def __init__(self, window, auto_prepare=True):
        self.motion_expected = None
        super().__init__(window, auto_prepare=auto_prepare, both_axes=True)
        self.step_selector.bind('<<ComboboxSelected>>', self.axis_changed)
        self.detail.set('Manual mock validation only. FOV pipeline and acquisition commands are disabled.')

    def selected_axis(self):
        return {'Objective': 'objective', 'AO / FastZ': 'fastz'}.get(self.axis.get(), '')

    def selected_step(self):
        try:
            step = float(self.step.get())
            return step if step in STEPS else None
        except ValueError:
            return None

    def native_ready(self):
        pending = self.mailbox.pending if self.mailbox else None
        return not self.local_fault and self.readback_synced() and ready(self.heartbeat, pending, self.confirmed.get())

    def axis_changed(self, _event=None):
        self.arm_id = ''
        if self.mailbox and self.mailbox.pending is None and self.heartbeat and self.heartbeat.get('state') == 'ready':
            self.send('disarm')
        self.update_controls()

    def current_parameters(self):
        d = self.heartbeat['display']
        return {'axis': self.selected_axis(), 'stepUm': self.selected_step(),
                'objectiveUm': d['objectiveUm'], 'fastZUm': d['fastZUm']}

    def apply_step(self):
        if self.native_ready() and self.selected_axis() and self.selected_step() is not None:
            self.arm_id = ''
            self.send('configure', self.current_parameters())

    def arm(self):
        if not self.native_ready() or not configured(self.heartbeat, self.selected_axis(), self.selected_step()):
            return
        position, low, high = axis_envelope(self.heartbeat, self.selected_axis())
        if low <= position <= high:
            self.send('arm', self.current_parameters())

    def rebase(self):
        if self.selected_axis() == 'objective' and self.native_ready():
            super().rebase()

    def jog(self, direction):
        pending = self.mailbox.pending if self.mailbox else None
        if not self.local_fault and self.mailbox and self.readback_synced() and may_move(self.heartbeat, pending,
            self.arm_id, self.arm_expires, self.confirmed.get(), self.selected_axis(), self.selected_step(), direction):
            token = self.arm_id
            self.arm_id = ''
            self.motion_expected = (self.selected_axis(), self.selected_step(), direction)
            self.send('move_once', {'axis': self.selected_axis(), 'direction': direction, 'armId': token})
        else:
            self.write('Move blocked: axis/step not configured, not enabled/idle, stale readback, or target outside selected-axis limits.')

    def update_controls(self):
        pending = self.mailbox.pending if self.mailbox else None
        connected = bool(self.heartbeat and self.heartbeat.get('protocol') == 4 and self.heartbeat.get('state') == 'ready')
        available = connected and pending is None
        native = self.native_ready()
        selected = self.selected_axis()
        step = self.selected_step()
        matches = configured(self.heartbeat, selected, step)
        inside = False
        try:
            position, low, high = axis_envelope(self.heartbeat, selected)
            inside = low <= position <= high
        except (KeyError, TypeError, ValueError):
            pass
        self.refresh_button.configure(state='normal' if available else 'disabled')
        self.stop_button.configure(state='normal' if available else 'disabled')
        self.apply_button.configure(state='normal' if native else 'disabled')
        self.rebase_button.configure(state='normal' if native and selected == 'objective' else 'disabled')
        self.arm_button.configure(state='normal' if native and matches and inside and not self.arm_id else 'disabled')
        for direction, button in [('up', self.up_button), ('down', self.down_button)]:
            button.configure(state='normal' if not self.local_fault and self.readback_synced() and may_move(self.heartbeat,
                pending, self.arm_id, self.arm_expires, self.confirmed.get(), selected, step, direction) else 'disabled')
        self.axis_selector.configure(state='disabled' if pending else 'readonly')
        self.step_selector.configure(state='disabled' if pending else 'readonly')
        if self.mailbox and self.heartbeat and self.heartbeat.get('state') == 'stopped' and pending is None:
            self.prepare_button.configure(state='normal')

    def poll(self):
        try:
            if self.mailbox:
                self.heartbeat = self.mailbox.heartbeat()
                reply = self.mailbox.receive()
                if reply:
                    self.write(json.dumps(reply, indent=2))
                    if reply.get('command') == 'move_once' and reply.get('ok'):
                        if not self.motion_expected or not verify_motion_report(reply.get('report', {}), *self.motion_expected):
                            self.local_fault = True
                            self.write('CLIENT VERIFICATION FAILED: axis, requested step, unselected axis or Sum response mismatch. No further moves.')
                        self.motion_expected = None
                    self.last_reply_sequence = reply.get('sequence', self.last_reply_sequence)
                    self.arm_id = reply.get('armId', '') if reply.get('ok') and self.confirmed.get() and not self.local_fault else ''
                    self.arm_expires = reply.get('armExpires', 0)
                    if reply.get('faulted'): self.local_fault = True
                hb = self.heartbeat
                if not hb:
                    if time.time() >= self.arm_expires: self.arm_id = ''
                    self.status.set('Waiting for MATLAB readback • all movement disabled')
                elif hb.get('state') != 'ready':
                    self.arm_id = ''
                    self.status.set('MATLAB runner stopped • movement disabled')
                    self.detail.set(hb.get('reason', 'Review the last result before creating a new connection.'))
                elif hb.get('protocol') != 4:
                    self.arm_id = ''
                    self.status.set('Old bridge version • use the new v4 startup command')
                else:
                    if self.readback_synced() and self.arm_id and hb.get('armId') != self.arm_id:
                        self.arm_id = ''
                        self.write('Native state changed or enable expired. Recheck target/step, then enable again.')
                    d = hb.get('display', {})
                    self.readings['objectiveUm'].set(f"{d['objectiveUm']:.3f}" if 'objectiveUm' in d else '—')
                    self.readings['fastZUm'].set(f"{d['fastZUm']:.3f}" if 'fastZUm' in d else '—')
                    self.readings['stepUm'].set(f"{hb.get('jogStepUm',0):g}")
                    selected = self.selected_axis()
                    try:
                        position, low, high = axis_envelope(hb, selected)
                        self.bounds.set(f'Python target: {selected} • allowed {low:g} to {high:g} µm • current {position:.3f} µm')
                    except (KeyError, TypeError, ValueError):
                        position, low, high = 0, 1, -1
                    if self.local_fault or hb.get('faulted'):
                        self.arm_id = ''
                        self.status.set('FAULT • no retry; inspect both axes and saved reports')
                    elif hb.get('inspectionError'):
                        self.arm_id = ''
                        self.status.set('Native readback unavailable/inconsistent • blocked')
                        self.detail.set(hb['inspectionError'])
                    elif not d.get('pmtOff'):
                        self.arm_id = ''
                        self.status.set('Mock validation requires MES PMT is OFF • blocked')
                    elif not d.get('idleUi'):
                        self.arm_id = ''
                        self.status.set('MES acquisition controls busy/unknown • blocked')
                    elif not self.readback_synced():
                        self.status.set('Synchronizing readback • blocked')
                    elif not configured(hb, selected, self.selected_step()):
                        self.arm_id = ''
                        self.status.set('Apply the selected axis / step before enabling')
                    elif not low <= position <= high:
                        self.arm_id = ''
                        self.status.set('Outside selected-axis travel envelope • blocked')
                    elif self.arm_id and time.time() < self.arm_expires:
                        self.status.set(f'Enabled: {selected} • {max(0,int(self.arm_expires-time.time()))} s • {hb.get("moves",0)} steps')
                    else:
                        self.arm_id = ''
                        self.status.set(f'Connected • {selected} disabled • {hb.get("moves",0)} steps')
                    if not hb.get('inspectionError'):
                        self.detail.set('Mock/manual only: unselected axis and Sum checked. MES handwheel mode is unchanged. FOV pipeline NOT enabled.')
                pending = self.mailbox.pending
                if pending and time.time() > pending['expires_at'] and not self.timeout_logged:
                    self.timeout_logged = True
                    self.local_fault = True
                    self.arm_id = ''
                    self.write('TIMEOUT: outcome unresolved. Never repeat the request; inspect the saved result and native MES state.')
        except Exception as error:
            self.heartbeat = None
            self.arm_id = ''
            self.write(f'Readback/transport error: {error}')
        self.update_controls()
        self.window.after(400, self.poll)


if __name__ == '__main__':
    window = tk.Tk()
    ZConsole(window)
    window.mainloop()
