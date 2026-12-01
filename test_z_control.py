"""Axis selection, response and interlock tests; never connect to MATLAB/hardware.

MANDATORY: Do not modify ANY existing MES program, code, or installation file.
"""
import copy
from pathlib import Path
import tempfile
import time
import tkinter as tk
import unittest

from z_control_protocol import ZMailbox, validate_z_parameters, axis_envelope, target_allowed, verify_motion_report
from mes_z_control_gui import ZConsole, configured, may_move


def heartbeat(axis='objective', step=1):
    return {'protocol': 4, 'transport': 'foreground', 'state': 'ready', 'timestamp': time.time(),
        'processedSequence': 0, 'activeAxis': axis, 'jogStepUm': step,
        'armId': 'a'*32, 'armExpires': time.time()+120, 'faulted': False,
        'originUm': -12963.3, 'travelUm': 5000, 'pipelineReady': False,
        'display': {'objectiveUm': -12963.3, 'fastZUm': 1, 'fastZParsedUm': 1, 'sumUm': -12962.3,
            'stepUm': step, 'objectiveGuiMinUm': -48000, 'objectiveGuiMaxUm': 0,
            'fastZGuiMinUm': -1000, 'fastZGuiMaxUm': 1000, 'idleUi': True, 'pmtOff': True,
            'objectiveModeSelected': True, 'fastZEnabled': True}}


def response(axis='fastz', step=1, direction='up'):
    before = heartbeat(axis, step)['display']
    after = dict(before)
    delta = step*(1 if direction == 'up' else -1)
    if axis == 'objective': after['objectiveUm'] += delta
    else:
        after['fastZUm'] += delta
        after['fastZParsedUm'] += delta
    after['sumUm'] += delta
    return {'axis': axis, 'direction': direction, 'requestedStepUm': step,
        'status': 'expected_selected_axis_display_step_observed', 'before': before, 'after': after}


class ZTests(unittest.TestCase):
    def test_axis_is_required_and_pipeline_capture_commands_rejected(self):
        for command in ('capture', 'zstack', 'fov_move', 'eval', 'set_limit'):
            with self.assertRaises(ValueError): validate_z_parameters(command, {})
        with self.assertRaises(ValueError): validate_z_parameters('move_once', {'armId': 'a'*32, 'direction': 'up'})
        with self.assertRaises(ValueError): validate_z_parameters('move_once', {'axis': 'fastz', 'armId': 'a'*32, 'direction': 'up', 'source': 'pipeline'})
        validate_z_parameters('move_once', {'axis': 'fastz', 'armId': 'a'*32, 'direction': 'down'})

    def test_axis_limits_are_distinct_and_fastz_is_absolute(self):
        hb = heartbeat('fastz', 1)
        self.assertEqual(axis_envelope(hb, 'fastz'), (1, -1000, 1000))
        objective = axis_envelope(hb, 'objective')
        self.assertAlmostEqual(objective[1], -17963.3)
        self.assertAlmostEqual(objective[2], -7963.3)
        hb['display']['fastZParsedUm'] = 1000
        self.assertFalse(target_allowed(hb, 'fastz', 'up'))
        self.assertTrue(target_allowed(hb, 'fastz', 'down'))
        hb['display']['fastZParsedUm'] = -1000
        self.assertFalse(target_allowed(hb, 'fastz', 'down'))

    def test_native_busy_pmt_axis_and_stale_guards(self):
        hb = heartbeat('fastz')
        def allowed(): return may_move(hb, None, 'a'*32, time.time()+60, True, 'fastz', 1, 'up')
        self.assertTrue(allowed())
        for field in ('idleUi', 'pmtOff', 'fastZEnabled'):
            hb['display'][field] = False
            self.assertFalse(allowed())
            hb['display'][field] = True
        hb['activeAxis'] = 'objective'
        self.assertFalse(allowed())
        hb['activeAxis'] = 'fastz'
        hb['timestamp'] -= 4
        self.assertFalse(allowed())

    def test_independent_response_check_both_axes_directions_and_small_steps(self):
        for axis in ('objective', 'fastz'):
            for direction in ('up', 'down'):
                for step in (.1, 1, 50):
                    self.assertTrue(verify_motion_report(response(axis, step, direction), axis, step, direction))

    def test_wrong_axis_motion_echo_without_sum_and_wrong_direction_rejected(self):
        report = response('fastz', .1)
        report['after']['sumUm'] = report['before']['sumUm']
        self.assertFalse(verify_motion_report(report, 'fastz', .1, 'up'))
        report = response('fastz', 1)
        report['after']['objectiveUm'] += .1
        report['after']['sumUm'] += .1
        self.assertFalse(verify_motion_report(report, 'fastz', 1, 'up'))
        self.assertFalse(verify_motion_report(response('objective', 1), 'fastz', 1, 'up'))
        self.assertFalse(verify_motion_report(response('fastz', 1, 'down'), 'fastz', 1, 'up'))
        report = response('fastz', 1)
        report['after']['fastZParsedUm'] = float('nan')
        self.assertFalse(verify_motion_report(report, 'fastz', 1, 'up'))

    def test_generated_v4_mailbox_still_single_flight(self):
        with tempfile.TemporaryDirectory() as directory:
            mailbox = ZMailbox(Path(directory)/'session')
            first = mailbox.send('move_once', {'axis': 'fastz', 'armId': 'a'*32, 'direction': 'up'})
            self.assertEqual(first['protocol'], 4)
            self.assertEqual(first['expires_at']-first['created_at'], 5)
            with self.assertRaises(ValueError): mailbox.send('move_once', {'axis': 'objective', 'armId': 'a'*32, 'direction': 'down'})
            self.assertEqual(len(list(mailbox.directory.glob('request_*.json'))), 1)

    def test_gui_axis_switch_disarms_and_requires_explicit_configuration(self):
        class FakeMailbox:
            pending = None
            sent = []
            def send(self, command, parameters=None):
                self.sent.append((command, parameters))
                self.pending = {'command': command, 'expires_at': time.time()+15}

        window = tk.Tk(); window.withdraw()
        try:
            gui = ZConsole(window, auto_prepare=False)
            gui.mailbox = FakeMailbox(); gui.mailbox.sent = []
            gui.heartbeat = heartbeat()
            gui.confirmed.set(True)
            gui.arm_id = 'a'*32; gui.arm_expires = time.time()+120
            gui.axis.set('AO / FastZ')
            gui.axis_changed()
            self.assertEqual(gui.mailbox.sent, [('disarm', None)])
            self.assertEqual(gui.arm_id, '')
            self.assertTrue(gui.up_button.instate(['disabled']))
            gui.mailbox.pending = None
            gui.update_controls()
            self.assertTrue(gui.arm_button.instate(['disabled']))
            gui.apply_step()
            self.assertEqual(gui.mailbox.sent[-1][0], 'configure')
            self.assertEqual(gui.mailbox.sent[-1][1]['axis'], 'fastz')
        finally: window.destroy()


if __name__ == '__main__': unittest.main()
