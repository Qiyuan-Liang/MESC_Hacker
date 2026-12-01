"""Safety checks for the one-step GUI, without MATLAB or hardware access.

MANDATORY: Do not modify ANY existing MES program, code, or installation file.
"""
import json
from pathlib import Path
import tempfile
import time
import tkinter as tk
import unittest

from objective_protocol import NativeMailbox, atomic_json, validate_parameters
from mes_objective_gui import may_raise, ObjectiveConsole


class ObjectiveTests(unittest.TestCase):
    def test_rejects_unimplemented_axes_targets_and_bad_parameters(self):
        for command in ('move_ao', 'lower', 'eval', 'set_position'):
            with self.assertRaises(ValueError):
                validate_parameters(command, {})
        for position in (float('nan'), float('inf'), True):
            with self.assertRaises(ValueError):
                validate_parameters('arm', {'objectiveUm': position, 'fastZUm': 0, 'stepUm': 20})
        for step in (-1, 0, 21):
            with self.assertRaises(ValueError):
                validate_parameters('arm', {'objectiveUm': -6232.9, 'fastZUm': 0, 'stepUm': step})
        with self.assertRaises(ValueError):
            validate_parameters('raise_once', {'armId': 'missing', 'target': 0})
        validate_parameters('arm', {'objectiveUm': -6232.9, 'fastZUm': 0, 'stepUm': 20})

    def test_inflight_guard_and_reply_identity(self):
        with tempfile.TemporaryDirectory() as directory:
            mailbox = NativeMailbox(Path(directory) / 'session')
            request = mailbox.send('probe')
            with self.assertRaises(ValueError):
                mailbox.send('arm', {'objectiveUm': 0, 'fastZUm': 0, 'stepUm': 1})
            path = mailbox.directory / f"result_{request['id']}.json"
            reply = {'session': mailbox.session, 'id': request['id'], 'sequence': 999, 'ok': True}
            atomic_json(path, reply)
            with self.assertRaises(ValueError):
                mailbox.receive()
            self.assertIsNotNone(mailbox.pending)
            reply['sequence'] = request['sequence']
            atomic_json(path, reply)
            self.assertTrue(mailbox.receive()['ok'])
            self.assertIsNone(mailbox.pending)

    def test_expired_heartbeat_and_motion_request_short_lifetime(self):
        with tempfile.TemporaryDirectory() as directory:
            mailbox = NativeMailbox(Path(directory) / 'session')
            atomic_json(mailbox.directory / 'heartbeat.json', {
                'session': mailbox.session, 'timestamp': time.time() - 10, 'state': 'ready'})
            self.assertIsNone(mailbox.heartbeat())
            request = mailbox.send('raise_once', {'armId': 'a' * 32})
            self.assertAlmostEqual(request['expires_at'] - request['created_at'], 5)

    def test_raise_requires_connected_unconsumed_matching_live_arm(self):
        heartbeat = {'state': 'ready', 'armId': 'a' * 32, 'attempted': False, 'inspectionError': ''}
        args = (heartbeat, None, 'a' * 32, 200, True)
        self.assertTrue(may_raise(*args, now=100))
        self.assertFalse(may_raise(*args, now=201))
        self.assertFalse(may_raise(heartbeat, {}, 'a' * 32, 200, True, now=100))
        self.assertFalse(may_raise(heartbeat, None, 'b' * 32, 200, True, now=100))
        self.assertFalse(may_raise(heartbeat, None, 'a' * 32, 200, False, now=100))
        heartbeat['attempted'] = True
        self.assertFalse(may_raise(*args, now=100))

    def test_double_click_cannot_publish_second_motion_request(self):
        window = tk.Tk()
        window.withdraw()
        try:
            with tempfile.TemporaryDirectory() as directory:
                console = ObjectiveConsole(window)
                console.mailbox = NativeMailbox(Path(directory) / 'session')
                console.confirmed.set(True)
                console.arm_id = 'a' * 32
                console.arm_expires = time.time() + 30
                console.heartbeat = {'state': 'ready', 'armId': console.arm_id, 'attempted': False}
                console.raise_once()
                first = dict(console.mailbox.pending)
                console.raise_once()
                self.assertEqual(console.mailbox.pending, first)
                self.assertEqual(first['command'], 'raise_once')
                self.assertEqual(console.arm_id, '')
                self.assertTrue(console.move_button.instate(['disabled']))
        finally:
            window.destroy()


if __name__ == '__main__':
    unittest.main()
