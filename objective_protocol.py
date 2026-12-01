"""One-step native-objective mailbox.

MANDATORY: Do not modify ANY existing MES program, code, or installation file.
No direct device API, AO command, callback replacement, or automatic motion retry.
"""
from pathlib import Path
import json
import math
import os
import secrets
import time
import uuid
from mailbox_io import atomic_json, read_json

ROOT = Path(__file__).resolve().parent
COMMANDS = frozenset({'probe', 'arm', 'raise_once', 'disarm', 'shutdown'})


def valid_number(value):
    return type(value) in (float, int) and math.isfinite(value)


def validate_parameters(command, parameters):
    if command not in COMMANDS:
        raise ValueError('Command is not allowed. AO and arbitrary motion are unavailable.')
    expected = ({'objectiveUm', 'fastZUm', 'stepUm'} if command == 'arm' else
                {'armId'} if command == 'raise_once' else set())
    if type(parameters) is not dict or set(parameters) != expected:
        raise ValueError('Command parameter schema mismatch.')
    if command == 'arm':
        if not all(valid_number(v) for v in parameters.values()) or not 0 < parameters['stepUm'] <= 20:
            raise ValueError('Arming requires finite positions and a native step of 0 < step <= 20 µm.')
    if command == 'raise_once':
        value = parameters['armId']
        if type(value) is not str or len(value) != 32 or any(c not in '0123456789abcdef' for c in value):
            raise ValueError('Missing or invalid one-use arm identity.')


class NativeMailbox:
    def __init__(self, directory):
        self.directory = Path(directory)
        self.session = uuid.uuid4().hex
        self.token = secrets.token_hex(32)
        self.sequence = 0
        self.pending = None
        self.directory.mkdir(parents=True, exist_ok=False)
        atomic_json(self.directory / 'session.json', {'session': self.session, 'token': self.token})
        template = (ROOT / 'matlab/start_mes_objective_control.template.m').read_text(encoding='utf-8')
        # Reuse the exact native-control validation/inspection code from the
        # successful one-step test. No MES source is copied or modified.
        tested = (ROOT / 'matlab/test_one_native_objective_step.m').read_text(encoding='utf-8')
        helpers = tested[tested.index('function snapshot = mesz_native_inspect()'):]
        helpers = helpers.replace('mesz_native_', 'mesz_control_')
        script = template.replace('__SESSION_DIRECTORY__', str(self.directory).replace("'", "''"))
        (self.directory / 'start_mes_objective_control.m').write_text(script + '\n' + helpers, encoding='utf-8')

    @property
    def startup_command(self):
        path = str(self.directory / 'start_mes_objective_control.m').replace("'", "''")
        return f"run('{path}')"

    def send(self, command, parameters=None):
        parameters = {} if parameters is None else parameters
        validate_parameters(command, parameters)
        if self.pending is not None:
            raise ValueError('An unresolved request exists. No retry is permitted.')
        self.sequence += 1
        now = time.time()
        request = {'protocol': 2, 'session': self.session, 'token': self.token,
                   'id': uuid.uuid4().hex, 'sequence': self.sequence, 'command': command,
                   'parameters': parameters, 'created_at': now,
                   'expires_at': now + (5 if command == 'raise_once' else 15)}
        self.pending = request
        try:
            atomic_json(self.directory / 'request.json', request)
        except Exception:
            self.pending = None
            raise
        return request

    def receive(self):
        if self.pending is None:
            return None
        path = self.directory / f"result_{self.pending['id']}.json"
        if not path.exists():
            return None
        reply = read_json(path)
        if any(reply.get(k) != self.pending[k] for k in ('session', 'id', 'sequence')):
            raise ValueError('Reply identity mismatch; outcome remains unresolved.')
        self.pending = None
        return reply

    def heartbeat(self):
        path = self.directory / 'heartbeat.json'
        if not path.exists():
            return None
        value = read_json(path)
        if value.get('session') != self.session or not 0 <= time.time() - value.get('timestamp', 0) < 3:
            return None
        return value
