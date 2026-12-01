"""Axis-explicit supervised Objective/FastZ mock controller protocol.

MANDATORY: Do not modify ANY existing MES program, code, or installation file.
No direct drivers, arbitrary targets, capture commands, or autonomous FOV control.
"""
import time
import uuid

from objective_jog_protocol import JogMailbox, ROOT, STEPS, within_envelope
from objective_protocol import atomic_json, valid_number

AXES = ('objective', 'fastz')


def validate_z_parameters(command, parameters):
    schemas = {'probe': set(), 'disarm': set(), 'shutdown': set(),
        'configure': {'axis', 'stepUm', 'objectiveUm', 'fastZUm'},
        'arm': {'axis', 'stepUm', 'objectiveUm', 'fastZUm'},
        'move_once': {'axis', 'armId', 'direction'},
        'rebase': {'objectiveUm', 'fastZUm', 'stepUm'}}
    if command not in schemas or type(parameters) is not dict or set(parameters) != schemas[command]:
        raise ValueError('Unsupported command/schema; capture and pipeline commands are not enabled.')
    if command in ('configure', 'arm'):
        if parameters['axis'] not in AXES:
            raise ValueError('Explicit supported axis required.')
    if command in ('configure', 'arm', 'rebase'):
        numeric = {k: v for k, v in parameters.items() if k != 'axis'}
        if not all(valid_number(v) for v in numeric.values()) or numeric['stepUm'] not in STEPS:
            raise ValueError('Finite readback and a supported bounded step are required.')
    if command == 'move_once':
        token = parameters['armId']
        if parameters['axis'] not in AXES or parameters['direction'] not in ('up', 'down'):
            raise ValueError('Explicit supported axis/direction required.')
        if type(token) is not str or len(token) != 32 or any(c not in '0123456789abcdef' for c in token):
            raise ValueError('Invalid arm identity.')


def axis_envelope(heartbeat, axis):
    d = heartbeat['display']
    if axis == 'objective':
        return d['objectiveUm'], max(d['objectiveGuiMinUm'], heartbeat['originUm']-heartbeat['travelUm']), min(d['objectiveGuiMaxUm'], heartbeat['originUm']+heartbeat['travelUm'])
    if axis == 'fastz':
        return d['fastZParsedUm'], max(-1000, d['fastZGuiMinUm']), min(1000, d['fastZGuiMaxUm'])
    raise ValueError('Unsupported axis.')


def target_allowed(heartbeat, axis, direction):
    try:
        position, low, high = axis_envelope(heartbeat, axis)
        step = heartbeat['jogStepUm']
        return step in STEPS and within_envelope(position, step*(1 if direction == 'up' else -1), low, high, (low+high)/2, (high-low)/2)
    except (KeyError, TypeError, ValueError):
        return False


def verify_motion_report(report, axis, step, direction):
    """Independent client-side check before treating a response as successful."""
    try:
        if (axis not in AXES or direction not in ('up', 'down') or step not in STEPS
            or report.get('axis') != axis or report.get('direction') != direction
            or report.get('requestedStepUm') != step
            or report.get('status') != 'expected_selected_axis_display_step_observed'):
            return False
        before, after = report['before'], report['after']
        for snapshot in (before, after):
            if not all(valid_number(snapshot[k]) for k in ('objectiveUm', 'fastZUm', 'fastZParsedUm', 'sumUm')):
                return False
            if abs(snapshot['fastZUm']-snapshot['fastZParsedUm']) > .051 or abs(snapshot['sumUm']-snapshot['objectiveUm']-snapshot['fastZUm']) > .151:
                return False
            if not -1000 <= snapshot['fastZParsedUm'] <= 1000:
                return False
        objective_delta = after['objectiveUm']-before['objectiveUm']
        fastz_delta = after['fastZParsedUm']-before['fastZParsedUm']
        delta, other = (objective_delta, fastz_delta) if axis == 'objective' else (fastz_delta, objective_delta)
        expected = step*(1 if direction == 'up' else -1)
        tolerance = min(.15, max(.051, step*.1))
        return (abs(delta-expected) <= tolerance and abs(other) <= .051
                and abs(after['sumUm']-before['sumUm']-expected) <= tolerance)
    except (KeyError, TypeError, ValueError):
        return False


class ZMailbox(JogMailbox):
    def __init__(self, directory):
        super().__init__(directory)
        template = (ROOT/'matlab/start_mes_z_control.template.m').read_text(encoding='utf-8')
        helpers = (ROOT/'matlab/mesz_native_z_functions.m').read_text(encoding='utf-8')
        helpers += '\n' + (ROOT/'matlab/mesz_mailbox_io_functions.m').read_text(encoding='utf-8')
        script = template.replace('__SESSION_DIRECTORY__', str(self.directory).replace("'", "''"))
        (self.directory/'start_mes_objective_control.m').write_text(script+'\n'+helpers, encoding='utf-8')

    def send(self, command, parameters=None):
        parameters = {} if parameters is None else parameters
        validate_z_parameters(command, parameters)
        if self.pending is not None:
            raise ValueError('Wait for the existing request; no queue/retry is allowed.')
        self.sequence += 1
        now = time.time()
        request = {'protocol': 4, 'session': self.session, 'token': self.token,
            'id': uuid.uuid4().hex, 'sequence': self.sequence, 'command': command,
            'parameters': parameters, 'created_at': now,
            'expires_at': now+(5 if command == 'move_once' else 15)}
        self.pending = request
        try:
            atomic_json(self.directory/f"request_{self.sequence:020d}_{request['id']}.json", request)
        except Exception:
            self.pending = None
            raise
        return request
