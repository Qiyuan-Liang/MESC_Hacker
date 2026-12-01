"""Safety boundary tests.

MANDATORY: Do not modify ANY existing MES program, code, or installation file.
Tests use temporary project-independent files and simulated coordinates only.
"""
import json
from pathlib import Path
import tempfile
import tkinter as tk
import unittest

from mes_z_gui import Console, Mailbox, atomic_json, finite_positive, simulated_target


class SafetyTests(unittest.TestCase):
    def test_live_allowlist_rejects_motion_before_writing(self):
        with tempfile.TemporaryDirectory() as temporary:
            mailbox = Mailbox(Path(temporary) / 'session')
            for command in ('move_objective', 'move_ao', 'eval', 'capture', 'setAxisPosition'):
                with self.assertRaises(ValueError):
                    mailbox.send(command)
            self.assertFalse((mailbox.directory / 'request.json').exists())

    def test_single_flight_and_reply_identity(self):
        with tempfile.TemporaryDirectory() as temporary:
            mailbox = Mailbox(Path(temporary) / 'session')
            request = mailbox.send('probe')
            with self.assertRaises(ValueError):
                mailbox.send('shutdown')
            result_path = mailbox.directory / f"result_{request['id']}.json"
            reply = {'session': mailbox.session, 'id': 'wrong', 'sequence': request['sequence'], 'ok': True}
            atomic_json(result_path, reply)
            with self.assertRaises(ValueError):
                mailbox.receive()
            self.assertIsNotNone(mailbox.pending)
            reply['id'] = request['id']
            atomic_json(result_path, reply)
            self.assertTrue(mailbox.receive()['ok'])
            self.assertIsNone(mailbox.pending)

    def test_simulation_rejects_nonfinite_and_out_of_bounds(self):
        for text in ('nan', 'inf', '-1', '0'):
            with self.assertRaises(ValueError):
                finite_positive(text)
        with self.assertRaises(ValueError):
            simulated_target(99, 2, -100, 100)
        self.assertEqual(simulated_target(0, -1, -100, 100), -1)

    def test_gui_live_jog_cannot_change_simulator_or_send_request(self):
        window = tk.Tk()
        window.withdraw()
        try:
            console = Console(window)
            console.jog('Objective Z', 1)
            self.assertEqual(console.sim_positions['Objective Z'], 1)
            console.mode.set('Live diagnostics (read-only)')
            console.mode_changed()
            console.jog('Objective Z', 1)
            self.assertEqual(console.sim_positions['Objective Z'], 1)
            for axis in console.axis_widgets.values():
                self.assertTrue(axis[3].instate(['disabled']))
                self.assertTrue(axis[4].instate(['disabled']))
            self.assertIsNone(console.mailbox)
        finally:
            window.destroy()


if __name__ == '__main__':
    unittest.main()
