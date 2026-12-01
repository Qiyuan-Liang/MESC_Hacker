"""Regression checks for the actual Windows reader/replacement collision.

MANDATORY: Do not modify ANY existing MES program, code, or installation file.
Only temporary JSON files and a GUI with no MATLAB connection are used.
"""
import json
from pathlib import Path
import tempfile
import tkinter as tk
import unittest
from unittest.mock import patch

from mailbox_io import atomic_json, read_json, shared_reader
from objective_jog_protocol import validate_jog_parameters
from mes_objective_jog_gui import JogConsole


class TransportTests(unittest.TestCase):
    def test_live_writer_publishes_new_immutable_snapshot_while_old_reader_is_open(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)/'heartbeat_00000000000000000001.json'
            next_path = Path(directory)/'heartbeat_00000000000000000002.json'
            atomic_json(path, {'snapshot': 1})
            with shared_reader(path) as old_reader:
                atomic_json(next_path, {'snapshot': 2})
                self.assertEqual(json.load(old_reader), {'snapshot': 1})
                self.assertEqual(read_json(next_path), {'snapshot': 2})
            self.assertEqual(read_json(path), {'snapshot': 1})
            self.assertEqual(read_json(next_path), {'snapshot': 2})

    def test_automatic_preparation_never_publishes_request(self):
        with tempfile.TemporaryDirectory() as directory, patch('mes_objective_jog_gui.ROOT', Path(directory)):
            window = tk.Tk()
            window.withdraw()
            try:
                console = JogConsole(window)
                window.update_idletasks()
                self.assertIsNotNone(console.mailbox)
                self.assertIsNone(console.mailbox.pending)
                self.assertFalse(list(console.mailbox.directory.glob('request*.json')))
                self.assertFalse(console.confirmed.get())
                self.assertTrue(console.up_button.instate(['disabled']))
            finally:
                window.destroy()

    def test_rebase_is_explicit_and_never_a_move_or_arm(self):
        class FakeMailbox:
            pending = None
            sent = []
            def send(self, command, parameters=None):
                self.sent.append((command, parameters))
                self.pending = {'command': command}

        window = tk.Tk()
        window.withdraw()
        try:
            console = JogConsole(window, auto_prepare=False)
            console.mailbox = FakeMailbox()
            console.mailbox.sent = []
            console.confirmed.set(True)
            console.heartbeat = {'state': 'ready', 'protocol': 3, 'transport': 'foreground',
                'processedSequence': 0, 'display': {'objectiveUm': -13065.3, 'fastZUm': 0, 'stepUm': 1}}
            with patch('mes_objective_jog_gui.messagebox.askyesno', return_value=False):
                console.rebase()
            self.assertEqual(console.mailbox.sent, [])
            with patch('mes_objective_jog_gui.messagebox.askyesno', return_value=True):
                console.rebase()
            self.assertEqual(console.mailbox.sent, [('rebase', {'objectiveUm': -13065.3, 'fastZUm': 0, 'stepUm': 1})])
            self.assertEqual(console.arm_id, '')
        finally:
            window.destroy()

    def test_rebase_requires_exact_finite_snapshot(self):
        validate_jog_parameters('rebase', {'objectiveUm': -13065.3, 'fastZUm': 0, 'stepUm': 1})
        with self.assertRaises(ValueError):
            validate_jog_parameters('rebase', {'objectiveUm': 0})
        with self.assertRaises(ValueError):
            validate_jog_parameters('rebase', {'objectiveUm': float('nan'), 'fastZUm': 0, 'stepUm': 1})


if __name__ == '__main__':
    unittest.main()
