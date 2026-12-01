"""Repeated native objective jogging GUI.

MANDATORY: Do not modify ANY existing MES program, code, or installation file.
Only native runtime step selection and objective callbacks are enabled; no AO.
"""
import json
import time
import tkinter as tk
from tkinter import ttk, messagebox
import uuid

from objective_jog_protocol import JogMailbox, ROOT, STEPS, within_envelope


def may_jog(heartbeat, pending, arm_id, expires, confirmed, direction, now=None):
    now = time.time() if now is None else now
    if not (heartbeat and heartbeat.get('protocol') == 3 and heartbeat.get('transport') == 'foreground' and heartbeat.get('state') == 'ready'
            and pending is None and confirmed and arm_id and heartbeat.get('armId') == arm_id
            and now < expires and not heartbeat.get('faulted') and not heartbeat.get('inspectionError')
            and 0 <= now-heartbeat.get('timestamp', 0) < 3 and direction in ('up', 'down')):
        return False
    d = heartbeat.get('display', {})
    try:
        return d['stepUm'] in STEPS and within_envelope(d['objectiveUm'], d['stepUm']*(1 if direction == 'up' else -1),
            d['objectiveGuiMinUm'], d['objectiveGuiMaxUm'], heartbeat['originUm'], heartbeat['travelUm'])
    except (KeyError, TypeError):
        return False


def envelope_readback(heartbeat):
    """Return current position and allowed bounds, without changing the origin."""
    if not heartbeat:
        return None
    try:
        d = heartbeat['display']
        low = max(d['objectiveGuiMinUm'], heartbeat['originUm']-heartbeat['travelUm'])
        high = min(d['objectiveGuiMaxUm'], heartbeat['originUm']+heartbeat['travelUm'])
        return d['objectiveUm'], low, high, within_envelope(d['objectiveUm'], 0,
            d['objectiveGuiMinUm'], d['objectiveGuiMaxUm'], heartbeat['originUm'], heartbeat['travelUm'])
    except (KeyError, TypeError):
        return None


class JogConsole:
    mailbox_factory = JogMailbox

    def __init__(self, window, auto_prepare=True, both_axes=False):
        self.window = window
        self.mailbox = None
        self.heartbeat = None
        self.arm_id = ''
        self.arm_expires = 0
        self.timeout_logged = False
        self.local_fault = False
        self.last_reply_sequence = 0
        window.title('MES Z Control v4 — Objective / AO FastZ' if both_axes else 'MES Objective Jog v3.3 — connection and travel window')
        window.geometry('980x850')
        window.minsize(920, 800)
        style = ttk.Style()
        style.theme_use('clam')
        style.configure('Title.TLabel', font=('Segoe UI', 19, 'bold'))
        style.configure('Warning.TLabel', foreground='#a52620', font=('Segoe UI', 10, 'bold'))
        outer = ttk.Frame(window, padding=18)
        outer.pack(fill='both', expand=True)
        ttk.Label(outer, text='Z control • Objective / AO FastZ' if both_axes else 'Objective Z • repeated native steps', style='Title.TLabel').pack(anchor='w')
        ttk.Label(outer, text='Do not modify ANY existing MES program, code, or installation file.', style='Warning.TLabel').pack(anchor='w', pady=8)
        self.status = tk.StringVar(value='Disconnected • disarmed')
        ttk.Label(outer, textvariable=self.status, font=('Segoe UI', 12, 'bold')).pack(anchor='w')
        box = ttk.LabelFrame(outer, text='Connect to the existing MES MATLAB session', padding=12)
        box.pack(fill='x', pady=10)
        row = ttk.Frame(box)
        row.pack(fill='x')
        self.prepare_button = ttk.Button(row, text='New connection', command=self.prepare)
        self.prepare_button.pack(side='left')
        ttk.Button(row, text='Copy MATLAB start command', command=self.copy_command).pack(side='left', padx=10)
        self.stop_button = ttk.Button(row, text='Disconnect', command=lambda: self.send('shutdown'), state='disabled')
        self.stop_button.pack(side='right')
        self.command = tk.StringVar(value='Prepare, then run the displayed command in the existing MATLAB session.')
        ttk.Entry(box, textvariable=self.command, state='readonly').pack(fill='x', pady=10)
        ttk.Label(box, text='Run once. MATLAB stays busy; MES GUI remains usable. Disconnect or Ctrl+C exits.').pack(anchor='w')
        box = ttk.LabelFrame(outer, text='MES native display • µm • not independent encoder feedback', padding=12)
        box.pack(fill='x')
        self.readings = {}
        for key, label in [('objectiveUm', 'Objective Z'), ('fastZUm', 'AO / FastZ' if both_axes else 'FastZ • read-only'), ('stepUm', 'Configured step' if both_axes else 'Active native step')]:
            column = ttk.Frame(box)
            column.pack(side='left', padx=(0, 40))
            ttk.Label(column, text=label).pack(anchor='w')
            self.readings[key] = tk.StringVar(value='—')
            ttk.Label(column, textvariable=self.readings[key], font=('Consolas', 18, 'bold')).pack(anchor='w')
        self.bounds = tk.StringVar(value='Travel envelope will appear after connection.')
        ttk.Label(outer, textvariable=self.bounds, wraplength=930).pack(anchor='w', pady=8)
        box = ttk.LabelFrame(outer, text='Supervised mock jogging • one selected-axis command per click' if both_axes else 'Objective jogging • one native callback per click', padding=12)
        box.pack(fill='x')
        self.confirmed = tk.BooleanVar(value=False)
        ttk.Checkbutton(box, variable=self.confirmed, command=self.confirm_changed,
                        text='No specimen; laser and PMTs OFF; MES acquisition stopped.' if both_axes else 'No specimen is present; MES Live and recording are stopped.').pack(anchor='w')
        row = ttk.Frame(box)
        row.pack(fill='x', pady=10)
        if both_axes:
            ttk.Label(row, text='Python target').pack(side='left')
            self.axis = tk.StringVar(value='Objective')
            self.axis_selector = ttk.Combobox(row, textvariable=self.axis, values=['Objective', 'AO / FastZ'], state='readonly', width=15)
            self.axis_selector.pack(side='left', padx=8)
            self.axis_selector.bind('<<ComboboxSelected>>', self.axis_changed)
        ttk.Label(row, text='Step (µm)').pack(side='left')
        self.step = tk.StringVar(value='1')
        self.step_selector = ttk.Combobox(row, textvariable=self.step, values=[f'{s:g}' for s in STEPS], state='readonly', width=8)
        self.step_selector.pack(side='left', padx=8)
        self.apply_button = ttk.Button(row, text='Apply axis / step' if both_axes else 'Apply native step', command=self.apply_step, state='disabled')
        self.apply_button.pack(side='left')
        ttk.Label(row, text='Applying a step disarms jogging.').pack(side='left', padx=12)
        row = ttk.Frame(box)
        row.pack(fill='x')
        self.refresh_button = ttk.Button(row, text='Refresh / disable', command=self.refresh, state='disabled')
        self.refresh_button.pack(side='left')
        self.arm_button = ttk.Button(row, text='Enable jogging', command=self.arm, state='disabled')
        self.arm_button.pack(side='left', padx=8)
        self.up_button = ttk.Button(row, text='Increase + step' if both_axes else 'Raise + step', command=lambda: self.jog('up'), state='disabled')
        self.up_button.pack(side='left')
        self.down_button = ttk.Button(row, text='Decrease − step' if both_axes else 'Lower − step', command=lambda: self.jog('down'), state='disabled')
        self.down_button.pack(side='left', padx=8)
        row = ttk.Frame(box)
        row.pack(fill='x', pady=(9, 0))
        self.rebase_button = ttk.Button(row, text='Set software travel window here', command=self.rebase, state='disabled')
        self.rebase_button.pack(side='left')
        ttk.Label(row, text='No hardware move; MES zero is unchanged.').pack(side='left', padx=10)
        ttk.Label(outer, text='No held-button repeats, queued moves, automatic retries, or return moves. '
            'Enable lasts 120 seconds. Use MES stop controls for immediate intervention.',
            wraplength=930, style='Warning.TLabel').pack(anchor='w', pady=10)
        self.detail = tk.StringVar(value='AO remains read-only. Step selection changes the native runtime selector only.')
        ttk.Label(outer, textvariable=self.detail, wraplength=930).pack(anchor='w', pady=(0, 8))
        log_frame = ttk.Frame(outer)
        log_frame.pack(fill='both', expand=True)
        self.log = tk.Text(log_frame, wrap='word', state='disabled', font=('Consolas', 10), height=10)
        scroll = ttk.Scrollbar(log_frame, command=self.log.yview)
        self.log.configure(yscrollcommand=scroll.set)
        self.log.pack(side='left', fill='both', expand=True)
        scroll.pack(side='right', fill='y')
        self.write('Ready. No connection or motion started.')
        window.protocol('WM_DELETE_WINDOW', self.close)
        window.after(300, self.poll)
        if auto_prepare:
            window.after_idle(self.prepare)

    def write(self, value):
        self.log.configure(state='normal')
        self.log.insert('end', time.strftime('%H:%M:%S') + '  ' + value + '\n')
        self.log.see('end')
        self.log.configure(state='disabled')

    def prepare(self):
        if self.mailbox and (self.mailbox.pending is not None or not self.heartbeat or self.heartbeat.get('state') != 'stopped'):
            self.write('Current connection is active or unresolved. Disconnect/reconcile it before making a new one.')
            return
        try:
            self.arm_id = ''
            self.arm_expires = 0
            self.last_reply_sequence = 0
            self.local_fault = False
            self.confirmed.set(False)
            self.mailbox = self.mailbox_factory(ROOT / 'runtime' / ('objective_jog_' + uuid.uuid4().hex))
            self.heartbeat = None
            self.command.set(self.mailbox.startup_command)
            self.prepare_button.configure(state='disabled')
            self.write('Connection prepared automatically. Run the displayed command ONCE in existing MES MATLAB.')
        except Exception as error:
            self.write(f'Preparation error: {error}')

    def copy_command(self):
        if self.mailbox:
            self.window.clipboard_clear()
            self.window.clipboard_append(self.mailbox.startup_command)
            self.write('Startup command copied; not executed.')

    def send(self, command, parameters=None):
        if not self.mailbox:
            return False
        try:
            self.mailbox.send(command, parameters)
            self.timeout_logged = False
            self.write(f'Sent {command}; no automatic retry.')
            self.update_controls()
            return True
        except Exception as error:
            self.arm_id = ''
            self.write(f'Rejected: {error}')
            self.update_controls()
            return False

    def refresh(self):
        self.arm_id = ''
        self.send('probe')

    def confirm_changed(self):
        if not self.confirmed.get():
            self.arm_id = ''
            if self.mailbox and self.heartbeat and self.mailbox.pending is None:
                self.send('disarm')
        self.update_controls()

    def arm(self):
        bounds = envelope_readback(self.heartbeat)
        if self.local_fault or not self.confirmed.get() or not self.heartbeat or not self.readback_synced():
            return
        if not bounds or not bounds[3]:
            self.write('Enable rejected locally: current position is outside the session travel range. '
                       'The origin is not automatically reset after manual movement.')
            return
        d = self.heartbeat.get('display', {})
        try:
            self.send('arm', {k: d[k] for k in ('objectiveUm', 'fastZUm', 'stepUm')})
        except KeyError:
            self.write('No current native display available.')

    def apply_step(self):
        if self.local_fault or not self.confirmed.get():
            return
        self.arm_id = ''
        try:
            self.send('set_step', {'stepUm': float(self.step.get())})
        except ValueError as error:
            self.write(str(error))

    def rebase(self):
        if self.local_fault or not self.confirmed.get() or not self.readback_synced():
            return
        d = self.heartbeat.get('display', {})
        try:
            params = {k: d[k] for k in ('objectiveUm', 'fastZUm', 'stepUm')}
        except KeyError:
            return
        if not messagebox.askyesno('Adopt current working site?',
            f"Set the SOFTWARE travel window to ±5000 µm around {d['objectiveUm']:.3f} µm, "
            'within the native GUI bounds?\n\nThis sends no movement command and does not change MES zero. Jogging will be disabled.'):
            return
        self.arm_id = ''
        self.send('rebase', params)

    def jog(self, direction):
        pending = self.mailbox.pending if self.mailbox else None
        if self.local_fault or not self.mailbox or not self.readback_synced() or not may_jog(self.heartbeat, pending, self.arm_id,
                self.arm_expires, self.confirmed.get(), direction):
            self.write('Jog blocked: disconnected, disabled, pending, expired, faulted, or outside travel envelope.')
            return
        arm_id = self.arm_id
        self.arm_id = '' # Cannot publish a second move before the response.
        self.send('move_once', {'armId': arm_id, 'direction': direction})

    def readback_synced(self):
        return bool(self.heartbeat and self.heartbeat.get('processedSequence', -1) >= self.last_reply_sequence)

    def update_controls(self):
        live = bool(self.heartbeat and self.heartbeat.get('state') == 'ready' and self.heartbeat.get('protocol') == 3
                    and self.heartbeat.get('transport') == 'foreground')
        pending = self.mailbox.pending if self.mailbox else None
        available = live and pending is None
        safe = bool(available and self.readback_synced() and not self.local_fault and not self.heartbeat.get('faulted')
                    and not self.heartbeat.get('inspectionError') and self.confirmed.get())
        bounds = envelope_readback(self.heartbeat)
        self.refresh_button.configure(state='normal' if available else 'disabled')
        self.stop_button.configure(state='normal' if available else 'disabled')
        self.apply_button.configure(state='normal' if safe else 'disabled')
        self.rebase_button.configure(state='normal' if safe else 'disabled')
        if self.mailbox and self.heartbeat and self.heartbeat.get('state') == 'stopped' and pending is None:
            self.prepare_button.configure(state='normal')
        self.arm_button.configure(state='normal' if safe and bounds and bounds[3] and not self.arm_id else 'disabled')
        for direction, button in [('up', self.up_button), ('down', self.down_button)]:
            button.configure(state='normal' if not self.local_fault and self.readback_synced() and may_jog(self.heartbeat, pending,
                self.arm_id, self.arm_expires, self.confirmed.get(), direction) else 'disabled')

    def poll(self):
        try:
            if self.mailbox:
                self.heartbeat = self.mailbox.heartbeat()
                reply = self.mailbox.receive()
                if reply:
                    self.write(json.dumps(reply, indent=2))
                    self.last_reply_sequence = reply.get('sequence', self.last_reply_sequence)
                    self.arm_id = reply.get('armId', '') if reply.get('ok') and self.confirmed.get() else ''
                    self.arm_expires = reply.get('armExpires', 0)
                    if reply.get('faulted'):
                        self.local_fault = True
                hb = self.heartbeat
                if not hb:
                    # A native callback can briefly occupy MATLAB. Keep the
                    # reply's arm identity, but may_jog blocks all movement until
                    # a fresh matching heartbeat arrives. Never auto-send/retry.
                    if time.time() >= self.arm_expires:
                        self.arm_id = ''
                    self.status.set('Waiting for MATLAB heartbeat • movement disabled')
                    self.detail.set('Last displayed values may be stale. No commands are retried.')
                elif hb.get('state') != 'ready':
                    self.arm_id = ''
                    self.status.set('MATLAB runner stopped • jogging disabled')
                    self.detail.set(hb.get('reason', 'The project bridge stopped. Prepare a fresh session; do not rerun an old startup command.'))
                    for value in self.readings.values(): value.set('—')
                elif hb.get('transport') != 'foreground':
                    self.arm_id = ''
                    self.status.set('Old timer-based bridge • use a fresh v3.1 session')
                else:
                    self.detail.set('Foreground runner active. Disconnect or Ctrl+C ends it; FastZ remains read-only.')
                    # An older heartbeat may precede the reply just received.
                    # Reconcile arm loss only after the server has published a
                    # snapshot at least as new as that reply, never from stale data.
                    if self.readback_synced() and self.arm_id and hb.get('armId') != self.arm_id:
                        self.arm_id = ''
                        self.write('MES disabled jogging after a state change or expiry. '
                                   'Check current position, then Enable jogging again if inside the range.')
                    d = hb.get('display', {})
                    for key, variable in self.readings.items(): variable.set(f'{d[key]:.3f}' if key in d else '—')
                    if 'objectiveGuiMinUm' in d:
                        low = max(d['objectiveGuiMinUm'], hb['originUm']-hb['travelUm'])
                        high = min(d['objectiveGuiMaxUm'], hb['originUm']+hb['travelUm'])
                        self.bounds.set(f'Allowed target range: {low:g} to {high:g} µm • session origin {hb["originUm"]:.3f} µm')
                    if self.local_fault or hb.get('faulted'):
                        self.arm_id = ''
                        self.status.set('FAULT • movement outcome needs review; no retry')
                    elif hb.get('inspectionError'):
                        self.arm_id = ''
                        self.status.set('Native controls unavailable • disabled')
                        self.detail.set(hb['inspectionError'])
                    elif envelope_readback(hb) and not envelope_readback(hb)[3]:
                        self.arm_id = ''
                        position, low, high, _ = envelope_readback(hb)
                        self.status.set('Outside session travel range • jogging disabled')
                        self.detail.set(f'Current {position:.3f} µm; allowed {low:.3f} to {high:.3f} µm. '
                            'Return inside with the native controller, or deliberately Set software travel window here. '
                            'No automatic re-centering or movement.')
                    elif not self.readback_synced():
                        self.status.set('Synchronizing current MES readback • movement disabled')
                    elif self.arm_id and time.time() < self.arm_expires:
                        self.status.set(f'Jogging enabled • {max(0,int(self.arm_expires-time.time()))} s • {hb.get("moves",0)} completed moves')
                    else:
                        self.arm_id = ''
                        self.status.set(f'Connected • jogging disabled • {hb.get("moves",0)} completed moves')
                pending = self.mailbox.pending
                if pending and time.time() > pending['expires_at'] and not self.timeout_logged:
                    self.timeout_logged = True
                    self.local_fault = True
                    self.arm_id = ''
                    self.write('TIMEOUT: request unresolved. No retry. Inspect MES and the saved move report.')
        except Exception as error:
            self.heartbeat = None
            self.arm_id = ''
            self.write(f'Connection/report error: {error}')
        self.update_controls()
        self.window.after(400, self.poll)

    def close(self):
        if self.mailbox and self.mailbox.pending:
            if not messagebox.askyesno('Request pending', 'Closing is not a hardware stop. A move may still complete. Close?'):
                return
        if self.mailbox and self.heartbeat and self.heartbeat.get('state') == 'ready' and self.mailbox.pending is None:
            self.send('shutdown')
        self.window.destroy()


if __name__ == '__main__':
    window = tk.Tk()
    JogConsole(window)
    window.mainloop()
