"""Python GUI for one native objective step, with displayed-state verification.

MANDATORY: Do not modify ANY existing MES program, code, or installation file.
Uses only project mailbox files; native callback is executed by existing MATLAB.
FastZ, negative jogging, arbitrary targets, and automatic retries are unavailable.
"""
import json
from pathlib import Path
import time
import tkinter as tk
from tkinter import messagebox, ttk
import uuid

from objective_protocol import NativeMailbox, ROOT


def may_raise(heartbeat, pending, arm_id, expires_at, confirmed, now=None):
    now = time.time() if now is None else now
    return bool(heartbeat and heartbeat.get('state') == 'ready' and pending is None
                and confirmed and arm_id and heartbeat.get('armId') == arm_id
                and now < expires_at and not heartbeat.get('attempted')
                and not heartbeat.get('inspectionError'))


class ObjectiveConsole:
    def __init__(self, window):
        self.window = window
        self.mailbox = None
        self.heartbeat = None
        self.arm_id = ''
        self.arm_expires = 0
        self.timeout_logged = False
        window.title('MES Objective Test v2 — Python → MATLAB')
        window.geometry('960x760')
        window.minsize(900, 720)
        style = ttk.Style()
        style.theme_use('clam')
        style.configure('Title.TLabel', font=('Segoe UI', 19, 'bold'))
        style.configure('Warning.TLabel', foreground='#a52620', font=('Segoe UI', 10, 'bold'))
        outer = ttk.Frame(window, padding=18)
        outer.pack(fill='both', expand=True)
        ttk.Label(outer, text='One objective step • Python → MES', style='Title.TLabel').pack(anchor='w')
        ttk.Label(outer, text='Do not modify ANY existing MES program, code, or installation file.',
                  style='Warning.TLabel').pack(anchor='w', pady=(6, 12))
        self.status = tk.StringVar(value='Disconnected • disarmed')
        ttk.Label(outer, textvariable=self.status, font=('Segoe UI', 12, 'bold')).pack(anchor='w')
        connection = ttk.LabelFrame(outer, text='1. Connect to the existing MES MATLAB session', padding=12)
        connection.pack(fill='x', pady=10)
        row = ttk.Frame(connection)
        row.pack(fill='x')
        self.prepare_button = ttk.Button(row, text='Prepare session', command=self.prepare)
        self.prepare_button.pack(side='left')
        ttk.Button(row, text='Copy MATLAB start command', command=self.copy_command).pack(side='left', padx=10)
        self.stop_button = ttk.Button(row, text='Disconnect bridge', command=lambda: self.send('shutdown'), state='disabled')
        self.stop_button.pack(side='right')
        self.start_command = tk.StringVar(value='Prepare a session; paste its command into the existing MATLAB Command Window.')
        ttk.Entry(connection, textvariable=self.start_command, state='readonly').pack(fill='x', pady=(10, 2))
        ttk.Label(connection, text='Startup is disarmed. It does not move hardware, edit MES, or start another MATLAB instance.',
                  wraplength=870).pack(anchor='w', pady=(5, 0))

        readings = ttk.LabelFrame(outer, text='Native MES display • µm • not independent encoder feedback', padding=12)
        readings.pack(fill='x')
        self.objective = tk.StringVar(value='—')
        self.fastz = tk.StringVar(value='—')
        self.step = tk.StringVar(value='—')
        self.bounds = tk.StringVar(value='GUI limits not yet read')
        for label, value in [('Objective Z', self.objective), ('FastZ (read-only)', self.fastz), ('Native step', self.step)]:
            column = ttk.Frame(readings)
            column.pack(side='left', padx=(0, 35))
            ttk.Label(column, text=label).pack(anchor='w')
            ttk.Label(column, textvariable=value, font=('Consolas', 18, 'bold')).pack(anchor='w')
        ttk.Label(outer, textvariable=self.bounds).pack(anchor='w', pady=7)
        actions = ttk.LabelFrame(outer, text='2. Arm, then send ONE existing native Raise objective callback', padding=12)
        actions.pack(fill='x')
        self.confirmed = tk.BooleanVar(value=False)
        ttk.Checkbutton(actions, variable=self.confirmed, command=self.confirm_changed,
                        text='No specimen is present, and MES Live / recording are stopped.').pack(anchor='w')
        self.guard_note = tk.StringVar(value='Maximum native step: 20 µm. FastZ and other motion commands are disabled.')
        ttk.Label(actions, textvariable=self.guard_note).pack(anchor='w', pady=6)
        row = ttk.Frame(actions)
        row.pack(fill='x')
        self.refresh_button = ttk.Button(row, text='Refresh / disarm', command=self.refresh, state='disabled')
        self.refresh_button.pack(side='left')
        self.arm_button = ttk.Button(row, text='Arm one step', command=self.arm, state='disabled')
        self.arm_button.pack(side='left', padx=10)
        self.move_button = ttk.Button(row, text='Raise objective ONCE', command=self.raise_once, state='disabled')
        self.move_button.pack(side='left')
        ttk.Label(outer, text='No automatic retry or return move. One attempted move per session. '
                  'Keep MES stop controls available; this GUI is not an emergency stop.',
                  style='Warning.TLabel', wraplength=910).pack(anchor='w', pady=10)
        log_frame = ttk.Frame(outer)
        log_frame.pack(fill='both', expand=True)
        self.log = tk.Text(log_frame, wrap='word', state='disabled', font=('Consolas', 10), height=10)
        scroll = ttk.Scrollbar(log_frame, command=self.log.yview)
        self.log.configure(yscrollcommand=scroll.set)
        self.log.pack(side='left', fill='both', expand=True)
        scroll.pack(side='right', fill='y')
        self.write('Ready. Startup/connection/arming do not send movement commands.')
        window.protocol('WM_DELETE_WINDOW', self.close)
        window.after(300, self.poll)

    def write(self, text):
        self.log.configure(state='normal')
        self.log.insert('end', time.strftime('%H:%M:%S') + '  ' + text + '\n')
        self.log.see('end')
        self.log.configure(state='disabled')

    def prepare(self):
        if self.mailbox:
            return
        try:
            self.mailbox = NativeMailbox(ROOT / 'runtime' / ('objective_' + uuid.uuid4().hex))
            self.start_command.set(self.mailbox.startup_command)
            self.prepare_button.configure(state='disabled')
            self.write('Run the displayed startup command once in the existing MES MATLAB session.')
        except Exception as error:
            self.write(f'Preparation failed: {error}')

    def copy_command(self):
        if self.mailbox:
            self.window.clipboard_clear()
            self.window.clipboard_append(self.mailbox.startup_command)
            self.write('Copied startup command; it has NOT been executed.')

    def send(self, command, parameters=None):
        if not self.mailbox:
            return False
        try:
            self.mailbox.send(command, parameters)
            self.timeout_logged = False
            self.write(f'Sent: {command}. No request will be retried automatically.')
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
            if self.mailbox and not self.mailbox.pending and self.heartbeat:
                self.send('disarm')
        self.update_controls()

    def arm(self):
        if not self.confirmed.get() or not self.heartbeat or self.heartbeat.get('attempted'):
            return
        display = self.heartbeat.get('display', {})
        if set(('objectiveUm', 'fastZUm', 'stepUm')) <= set(display):
            self.arm_id = ''
            self.send('arm', {k: display[k] for k in ('objectiveUm', 'fastZUm', 'stepUm')})

    def raise_once(self):
        pending = self.mailbox.pending if self.mailbox else None
        if not self.mailbox or not may_raise(self.heartbeat, pending, self.arm_id,
                                           self.arm_expires, self.confirmed.get()):
            self.write('BLOCKED: not connected/armed, request pending, or arm expired.')
            return
        arm_id = self.arm_id
        self.arm_id = '' # Consume locally before publishing; double-click cannot repeat.
        self.send('raise_once', {'armId': arm_id})

    def update_controls(self):
        live = bool(self.heartbeat and self.heartbeat.get('state') == 'ready')
        pending = self.mailbox.pending if self.mailbox else None
        idle = live and pending is None
        attempted = bool(self.heartbeat and self.heartbeat.get('attempted'))
        inspect_ok = live and not self.heartbeat.get('inspectionError')
        self.refresh_button.configure(state='normal' if idle else 'disabled')
        self.stop_button.configure(state='normal' if idle else 'disabled')
        self.arm_button.configure(state='normal' if idle and inspect_ok and not attempted
                                  and self.confirmed.get() and not self.arm_id else 'disabled')
        self.move_button.configure(state='normal' if may_raise(self.heartbeat, pending, self.arm_id,
                                   self.arm_expires, self.confirmed.get()) else 'disabled')

    def poll(self):
        try:
            if self.mailbox:
                self.heartbeat = self.mailbox.heartbeat()
                reply = self.mailbox.receive()
                if reply:
                    self.write(json.dumps(reply, indent=2))
                    if reply.get('ok') and reply.get('command') == 'arm':
                        self.arm_id = reply['report']['armId']
                        self.arm_expires = reply['report']['expiresAt']
                    elif reply.get('command') != 'arm' or not reply.get('ok'):
                        self.arm_id = ''
                if not self.heartbeat:
                    self.arm_id = ''
                    self.status.set('Disconnected / stale heartbeat • disarmed')
                    self.objective.set('—')
                    self.fastz.set('—')
                    self.step.set('—')
                    self.bounds.set('No current MES GUI readback')
                else:
                    hb = self.heartbeat
                    display = hb.get('display', {})
                    for field, var in [('objectiveUm', self.objective), ('fastZUm', self.fastz), ('stepUm', self.step)]:
                        var.set(f'{display[field]:.3f}' if field in display else '—')
                    if 'objectiveGuiMinUm' in display:
                        self.bounds.set(f"Objective GUI bounds: {display['objectiveGuiMinUm']:g} to "
                                        f"{display['objectiveGuiMaxUm']:g} µm • active panel: {display['panelTag']}")
                    if hb.get('attempted'):
                        self.arm_id = ''
                        self.status.set('One attempt consumed • further motion locked')
                    elif hb.get('inspectionError'):
                        self.arm_id = ''
                        self.status.set('Native controls unavailable • disarmed')
                        self.guard_note.set(hb['inspectionError'])
                    elif self.arm_id and time.time() < self.arm_expires:
                        self.status.set(f'ARMED • expires in {max(0, int(self.arm_expires-time.time()))} seconds')
                    else:
                        self.arm_id = ''
                        self.status.set('Connected • disarmed')
                pending = self.mailbox.pending
                if pending and time.time() > pending['expires_at'] and not self.timeout_logged:
                    self.arm_id = ''
                    self.timeout_logged = True
                    self.write('TIMEOUT: outcome unresolved. No retry. Inspect MES and the saved attempt report.')
        except Exception as error:
            self.heartbeat = None
            self.arm_id = ''
            self.status.set('Connection/report error • disarmed')
            self.write(f'Error: {error}')
        self.update_controls()
        self.window.after(400, self.poll)

    def close(self):
        self.arm_id = ''
        if self.mailbox:
            if not messagebox.askyesno('Close objective test?', 'Closing is not a hardware stop. '
                    'An in-flight move may still complete. Close this GUI?'):
                return
            if self.heartbeat and not self.mailbox.pending:
                self.send('shutdown')
        self.window.destroy()


if __name__ == '__main__':
    root = tk.Tk()
    ObjectiveConsole(root)
    root.mainloop()
