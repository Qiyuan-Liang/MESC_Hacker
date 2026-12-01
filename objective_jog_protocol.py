"""Bounded repeated objective-jog protocol.

MANDATORY: Do not modify ANY existing MES program, code, or installation file.
Changes only the native runtime step selection and invokes existing GUI callbacks.
No AO commands, arbitrary targets, queued motion, automatic retries or homing.
"""
import json
import time
import uuid

from objective_protocol import NativeMailbox, ROOT, atomic_json, valid_number
from mailbox_io import read_json

STEPS = (0.1, 0.5, 1, 5, 10, 15, 20, 50)


def validate_jog_parameters(command, parameters):
    schemas = {'probe': set(), 'arm': {'objectiveUm', 'fastZUm', 'stepUm'},
               'move_once': {'armId', 'direction'}, 'set_step': {'stepUm'},
               'rebase': {'objectiveUm', 'fastZUm', 'stepUm'}, 'disarm': set(), 'shutdown': set()}
    if command not in schemas or type(parameters) is not dict or set(parameters) != schemas[command]:
        raise ValueError('Unsupported command or parameters.')
    if command in ('arm', 'set_step', 'rebase'):
        if not all(valid_number(v) for v in parameters.values()) or parameters['stepUm'] not in STEPS:
            raise ValueError('Choose a supported native MES step size.')
    if command == 'move_once':
        arm = parameters['armId']
        if type(arm) is not str or len(arm) != 32 or any(c not in '0123456789abcdef' for c in arm):
            raise ValueError('Invalid jogging arm identity.')
        if parameters['direction'] not in ('up', 'down'):
            raise ValueError('Only native objective up/down are allowed.')


def within_envelope(position, delta, gui_low, gui_high, origin, travel=5000):
    if not all(valid_number(v) for v in (position, delta, gui_low, gui_high, origin, travel)) or travel <= 0:
        return False
    return max(gui_low, origin-travel) <= position+delta <= min(gui_high, origin+travel)


class JogMailbox(NativeMailbox):
    def __init__(self, directory):
        super().__init__(directory)
        template = (ROOT / 'matlab/start_mes_objective_jog.template.m').read_text(encoding='utf-8')
        tested = (ROOT / 'matlab/test_one_native_objective_step.m').read_text(encoding='utf-8')
        helpers = tested[tested.index('function snapshot = mesz_native_inspect()'):]
        replacements = {
            'function snapshot = mesz_native_inspect()': "function snapshot = mesz_native_inspect(direction)\n    if nargin == 0, direction = 'up'; end\n    if ~any(strcmp(direction, {'up', 'down'})), error('MESZ:Direction', 'Invalid direction.'); end",
            "button = mesz_native_control(panel, 'btnMoveZUp');": "if strcmp(direction, 'up')\n        button = mesz_native_control(panel, 'btnMoveZUp');\n        expectedFunction = '@(src,ev)obj.btnMoveZUp_Callback()';\n    else\n        button = mesz_native_control(panel, 'btnMoveZDown');\n        expectedFunction = '@(src,ev)obj.btnMoveZDown_Callback()';\n    end",
            'step > 20': 'step > 50',
            '0 < step <= 20 um': '0 < step <= 50 um',
            "~strcmp(description.function, '@(src,ev)obj.btnMoveZUp_Callback()')": '~strcmp(description.function, expectedFunction)',
        }
        for old, new in replacements.items():
            if helpers.count(old) != 1:
                raise ValueError('Native helper source changed; refusing to generate a motion bridge.')
            helpers = helpers.replace(old, new)
        helpers = helpers.replace('mesz_native_', 'mesz_jog_')
        helpers = helpers[:helpers.index('function mesz_jog_write(destination, report)')]
        helpers += (ROOT / 'matlab/mesz_mailbox_io_functions.m').read_text(encoding='utf-8')
        script = template.replace('__SESSION_DIRECTORY__', str(self.directory).replace("'", "''"))
        (self.directory / 'start_mes_objective_control.m').write_text(script + '\n' + helpers, encoding='utf-8')

    def send(self, command, parameters=None):
        parameters = {} if parameters is None else parameters
        validate_jog_parameters(command, parameters)
        if self.pending is not None:
            raise ValueError('Wait for the current request; unresolved requests are never retried.')
        self.sequence += 1
        now = time.time()
        request = {'protocol': 3, 'session': self.session, 'token': self.token,
                   'id': uuid.uuid4().hex, 'sequence': self.sequence, 'command': command,
                   'parameters': parameters, 'created_at': now,
                   'expires_at': now + (5 if command == 'move_once' else 15)}
        self.pending = request
        try:
            atomic_json(self.directory / f"request_{self.sequence:020d}_{request['id']}.json", request)
        except Exception:
            self.pending = None
            raise
        return request

    def heartbeat(self):
        candidates = list(self.directory.glob('heartbeat_[0-9]*.json'))
        path = max(candidates, key=lambda p: p.name) if candidates else self.directory / 'heartbeat.json'
        if not path.exists():
            return None
        value = read_json(path)
        if value.get('session') != self.session:
            return None
        # A stopped session never enables motion; retain its exit reason even
        # after the live-heartbeat TTL so it is not mislabeled as a network loss.
        if value.get('state') == 'stopped':
            return value
        if not 0 <= time.time() - value.get('timestamp', 0) < 3:
            return None
        return value
