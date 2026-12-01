"""Standalone MES Z console.

MANDATORY: Do not modify ANY existing MES program, code, or installation file.
All hardware motion is disabled in this version. Live commands are diagnostics only.
"""
from __future__ import annotations

import json
import math
import os
from pathlib import Path
import secrets
import time
import tkinter as tk
from tkinter import ttk, messagebox
import uuid

ROOT = Path(__file__).resolve().parent
LIVE_COMMANDS = frozenset({'probe', 'shutdown'})


def atomic_json(path: Path, value: dict) -> None:
    temporary = path.with_suffix('.tmp')
    with temporary.open('w', encoding='utf-8') as stream:
        json.dump(value, stream, allow_nan=False, indent=2)
    os.replace(temporary, path)


def finite_positive(value: str) -> float:
    number = float(value)
    if not math.isfinite(number) or number <= 0:
        raise ValueError('Step must be a finite positive number.')
    return number


def simulated_target(position: float, step: float, lower: float, upper: float) -> float:
    if not all(math.isfinite(v) for v in (position, step, lower, upper)):
        raise ValueError('Non-finite simulated motion.')
    target = position + step
    if not lower <= target <= upper:
        raise ValueError('Simulated target exceeds simulated limits.')
    return target


class Mailbox:
    """Read-only live command allowlist. No motion request can be published."""

    def __init__(self, directory: Path):
        self.directory = directory
        self.session = uuid.uuid4().hex
        self.token = secrets.token_hex(32)
        self.sequence = 0
        self.pending: dict | None = None
        directory.mkdir(parents=True, exist_ok=False)
        atomic_json(directory / 'session.json', {
            'session': self.session, 'token': self.token,
            'created_at': time.time(), 'protocol': 1,
        })
        template = (ROOT / 'matlab' / 'start_mes_z_diagnostics.template.m').read_text(encoding='utf-8')
        script = template.replace('__SESSION_DIRECTORY__', str(directory).replace("'", "''"))
        (directory / 'start_mes_z_diagnostics.m').write_text(script, encoding='utf-8')

    @property
    def startup_command(self) -> str:
        path = str(self.directory / 'start_mes_z_diagnostics.m').replace("'", "''")
        return f"run('{path}')"

    def send(self, command: str) -> dict:
        if command not in LIVE_COMMANDS:
            raise ValueError('Live motion is not implemented. Only probe/shutdown are allowed.')
        if self.pending is not None:
            raise ValueError('Previous request unresolved. Do not retry; inspect its result first.')
        self.sequence += 1
        request = {
            'protocol': 1, 'session': self.session, 'token': self.token,
            'id': uuid.uuid4().hex, 'sequence': self.sequence,
            'command': command, 'created_at': time.time(), 'expires_at': time.time() + 30,
        }
        self.pending = request
        try:
            atomic_json(self.directory / 'request.json', request)
        except Exception:
            self.pending = None
            raise
        return request

    def receive(self) -> dict | None:
        if not self.pending:
            return None
        path = self.directory / f"result_{self.pending['id']}.json"
        if not path.exists():
            return None
        value = json.loads(path.read_text(encoding='utf-8'))
        if (value.get('id') != self.pending['id'] or value.get('session') != self.session
                or value.get('sequence') != self.pending['sequence']):
            raise ValueError('Reply identity mismatch; request remains unresolved.')
        self.pending = None
        return value


class Console:
    def __init__(self, window: tk.Tk):
        self.window = window
        self.mailbox: Mailbox | None = None
        self.last_heartbeat = 0.0
        self.timed_out = False
        self.sim_positions = {'Objective Z': 0.0, 'AO Z': 0.0}
        self.sim_limits = {'Objective Z': (-5000.0, 5000.0), 'AO Z': (-100.0, 100.0)}
        window.title('MES Z Console — standalone / live motion locked')
        window.geometry('1000x780')
        window.minsize(820, 680)
        style = ttk.Style()
        style.theme_use('clam')
        style.configure('Title.TLabel', font=('Segoe UI', 20, 'bold'))
        style.configure('Warning.TLabel', foreground='#a52620', font=('Segoe UI', 11, 'bold'))
        frame = ttk.Frame(window, padding=20)
        frame.pack(fill='both', expand=True)
        ttk.Label(frame, text='MES Z Console', style='Title.TLabel').pack(anchor='w')
        ttk.Label(frame, text='Existing MES programs and settings must never be modified.',
                  style='Warning.TLabel').pack(anchor='w', pady=(4, 10))
        ttk.Label(frame, text='V1: simulated jogging + read-only MATLAB diagnostics. No live motion commands exist.',
                  wraplength=900).pack(anchor='w')

        controls = ttk.Frame(frame)
        controls.pack(fill='x', pady=16)
        ttk.Label(controls, text='Mode').pack(side='left')
        self.mode = tk.StringVar(value='Simulation')
        mode = ttk.Combobox(controls, textvariable=self.mode, state='readonly', width=29,
                            values=['Simulation', 'Live diagnostics (read-only)'])
        mode.pack(side='left', padx=10)
        mode.bind('<<ComboboxSelected>>', self.mode_changed)
        self.connection = tk.StringVar(value='SIMULATION — hardware disconnected')
        ttk.Label(controls, textvariable=self.connection).pack(side='left', padx=8)

        axes = ttk.LabelFrame(frame, text='Z controls • all values in µm', padding=12)
        axes.pack(fill='x')
        for column, label in enumerate(('Axis', 'Position', 'Limits', 'Step', 'Negative', 'Positive')):
            ttk.Label(axes, text=label).grid(row=0, column=column, sticky='w', padx=10, pady=4)
        self.axis_widgets = {}
        for row, axis in enumerate(self.sim_positions, 1):
            position = tk.StringVar()
            limits = tk.StringVar()
            step = tk.StringVar(value='1')
            ttk.Label(axes, text=axis, width=14).grid(row=row, column=0, padx=10, pady=10)
            ttk.Label(axes, textvariable=position, width=13).grid(row=row, column=1, padx=10)
            ttk.Label(axes, textvariable=limits, width=23).grid(row=row, column=2, padx=10)
            ttk.Entry(axes, textvariable=step, width=9).grid(row=row, column=3, padx=10)
            minus = ttk.Button(axes, text='− step', command=lambda a=axis: self.jog(a, -1))
            plus = ttk.Button(axes, text='+ step', command=lambda a=axis: self.jog(a, 1))
            minus.grid(row=row, column=4, padx=10)
            plus.grid(row=row, column=5, padx=10)
            self.axis_widgets[axis] = (position, limits, step, minus, plus)
        self.axes_note = tk.StringVar()
        ttk.Label(frame, textvariable=self.axes_note, wraplength=900).pack(anchor='w', pady=8)

        bridge = ttk.LabelFrame(frame, text='Connect diagnostics to the existing MES MATLAB session', padding=12)
        bridge.pack(fill='x', pady=8)
        buttons = ttk.Frame(bridge)
        buttons.pack(fill='x')
        self.prepare_button = ttk.Button(buttons, text='1. Prepare diagnostic session', command=self.prepare)
        self.prepare_button.pack(side='left')
        ttk.Button(buttons, text='Copy MATLAB start command', command=self.copy_command).pack(side='left', padx=8)
        self.probe_button = ttk.Button(buttons, text='2. Read interface report', command=self.probe, state='disabled')
        self.probe_button.pack(side='left')
        self.stop_button = ttk.Button(buttons, text='Stop diagnostics bridge', command=self.stop_bridge, state='disabled')
        self.stop_button.pack(side='left', padx=8)
        self.command = tk.StringVar(value='Prepare a session, then run the displayed command in the existing MATLAB session.')
        ttk.Entry(bridge, textvariable=self.command, state='readonly').pack(fill='x', pady=10)
        ttk.Label(bridge, text='Starts a separate project timer only. No MES path edits, saved configuration changes, '
                  'acquisition, device getters, or movement. The bridge stops after 10 minutes.', wraplength=900).pack(anchor='w')

        ttk.Label(frame, text='Activity / installed interface report').pack(anchor='w', pady=(10, 4))
        log_frame = ttk.Frame(frame)
        log_frame.pack(fill='both', expand=True)
        self.log = tk.Text(log_frame, height=12, wrap='word', font=('Consolas', 10), state='disabled')
        scroll = ttk.Scrollbar(log_frame, command=self.log.yview)
        self.log.configure(yscrollcommand=scroll.set)
        self.log.pack(side='left', fill='both', expand=True)
        scroll.pack(side='right', fill='y')
        ttk.Label(frame, text='Live motion is locked pending verified limits, units, idle state, position readback, and routing. '
                  'This console is not an emergency stop.', wraplength=900, style='Warning.TLabel').pack(anchor='w', pady=(12, 0))
        self.mode_changed()
        self.write('Ready. Simulated positions and limits are synthetic, not values read from MES.')
        window.protocol('WM_DELETE_WINDOW', self.close)
        window.after(300, self.poll)

    def write(self, text: str) -> None:
        self.log.configure(state='normal')
        self.log.insert('end', time.strftime('%H:%M:%S') + '  ' + text + '\n')
        self.log.see('end')
        self.log.configure(state='disabled')

    def mode_changed(self, _event=None):
        simulated = self.mode.get() == 'Simulation'
        for axis, (position, limits, step, minus, plus) in self.axis_widgets.items():
            position.set(f'{self.sim_positions[axis]:.3f} (sim)' if simulated else 'Not verified')
            low, high = self.sim_limits[axis]
            limits.set(f'{low:g} to {high:g} (sim)' if simulated else 'MES limits unknown')
            minus.configure(state='normal' if simulated else 'disabled')
            plus.configure(state='normal' if simulated else 'disabled')
        self.axes_note.set('SIMULATION: positive/negative are numeric directions only; AO limits are synthetic.' if simulated
                           else 'LIVE: objective and AO motion disabled. No hardware positions or limits have been read.')

    def jog(self, axis: str, direction: int):
        if self.mode.get() != 'Simulation':
            self.write('BLOCKED: live motion is not implemented.')
            return
        try:
            step = finite_positive(self.axis_widgets[axis][2].get())
            if step > 100:
                raise ValueError('Simulation step is limited to 100 µm.')
            self.sim_positions[axis] = simulated_target(self.sim_positions[axis], direction * step, *self.sim_limits[axis])
            self.mode_changed()
            self.write(f'SIMULATION ONLY: {axis} {direction * step:+g} µm → {self.sim_positions[axis]:g} µm')
        except ValueError as error:
            messagebox.showerror('Move rejected', str(error))

    def prepare(self):
        if self.mailbox is not None:
            return
        try:
            directory = ROOT / 'runtime' / uuid.uuid4().hex
            self.mailbox = Mailbox(directory)
            self.command.set(self.mailbox.startup_command)
            self.mode.set('Live diagnostics (read-only)')
            self.mode_changed()
            self.prepare_button.configure(state='disabled')
            self.connection.set('Waiting for manual MATLAB startup — disconnected')
            self.write('Created a project-only session. Run the displayed command in the existing MES MATLAB session.')
        except Exception as error:
            messagebox.showerror('Cannot prepare session', str(error))

    def copy_command(self):
        if self.mailbox:
            self.window.clipboard_clear()
            self.window.clipboard_append(self.mailbox.startup_command)
            self.write('Copied diagnostics startup command. It has not been executed.')

    def send(self, command):
        if not self.mailbox:
            return
        try:
            request = self.mailbox.send(command)
            self.timed_out = False
            self.write(f'Sent read-only bridge command: {command} [{request["id"][:8]}]')
        except Exception as error:
            self.write(f'Request rejected: {error}')

    def probe(self):
        self.send('probe')

    def stop_bridge(self):
        self.send('shutdown')

    def poll(self):
        if self.mailbox:
            try:
                heartbeat_path = self.mailbox.directory / 'heartbeat.json'
                connected = False
                if heartbeat_path.exists():
                    heartbeat = json.loads(heartbeat_path.read_text(encoding='utf-8'))
                    connected = (heartbeat.get('session') == self.mailbox.session
                                 and heartbeat.get('state') == 'ready'
                                 and 0 <= time.time() - heartbeat.get('timestamp', 0) < 4)
                self.connection.set('MATLAB diagnostics connected — motion locked' if connected
                                    else 'MATLAB diagnostics disconnected — motion locked')
                reply = self.mailbox.receive()
                if reply:
                    self.write(json.dumps(reply, indent=2))
                pending = self.mailbox.pending
                available = connected and pending is None
                self.probe_button.configure(state='normal' if available else 'disabled')
                self.stop_button.configure(state='normal' if available else 'disabled')
                if pending and time.time() > pending['expires_at'] and not self.timed_out:
                    self.timed_out = True
                    self.write('TIMEOUT: outcome unresolved. No retry is issued. Stop/reconcile MATLAB diagnostics before restarting.')
            except Exception as error:
                self.probe_button.configure(state='disabled')
                self.stop_button.configure(state='disabled')
                self.connection.set('Diagnostics error — motion locked')
                self.write(f'Diagnostics error: {error}')
        self.window.after(500, self.poll)

    def close(self):
        if self.mailbox:
            if not messagebox.askyesno('Close console?', 'The diagnostics timer may still be running in MATLAB. '
                    'It cannot move hardware and expires after 10 minutes. Close the console?'):
                return
        self.window.destroy()


def main():
    window = tk.Tk()
    Console(window)
    window.mainloop()


if __name__ == '__main__':
    main()
