"""Protocol/GUI checks without MATLAB or hardware.

MANDATORY: Do not modify ANY existing MES program, code, or installation file.
"""
from pathlib import Path
import tempfile
import time
import tkinter as tk
import unittest

from objective_jog_protocol import JogMailbox, STEPS, validate_jog_parameters, within_envelope
from objective_protocol import atomic_json
from mes_objective_jog_gui import JogConsole, may_jog, envelope_readback


class JogTests(unittest.TestCase):
    def test_step_and_axis_allowlist(self):
        for step in STEPS:
            validate_jog_parameters('set_step', {'stepUm': step})
        for step in (0, -1, 100, True, float('nan'), float('inf')):
            with self.assertRaises(ValueError):
                validate_jog_parameters('set_step', {'stepUm': step})
        for command in ('move_ao', 'home', 'eval', 'target'):
            with self.assertRaises(ValueError):
                validate_jog_parameters(command, {})
        with self.assertRaises(ValueError):
            validate_jog_parameters('move_once', {'armId': 'a'*32, 'direction': 'AO'})

    def test_envelope_intersects_gui_and_session_limits(self):
        self.assertTrue(within_envelope(-6200, -50, -48000, 0, -6200))
        self.assertFalse(within_envelope(-11199, -2, -48000, 0, -6200))
        self.assertFalse(within_envelope(-1201, 2, -48000, 0, -6200))
        self.assertFalse(within_envelope(-1, 5, -48000, 0, -1000))
        self.assertTrue(within_envelope(-1, -5, -48000, 0, -1000))
        self.assertFalse(within_envelope(float('nan'), 1, -48000, 0, -1000))

    def heartbeat(self):
        return {'protocol': 3, 'transport': 'foreground', 'processedSequence': 0, 'state': 'ready', 'timestamp': time.time(), 'armId': 'a'*32,
                'faulted': False, 'inspectionError': '', 'originUm': -6200, 'travelUm': 5000,
                'display': {'objectiveUm': -6200, 'fastZUm': 0, 'stepUm': 1, 'objectiveGuiMinUm': -48000, 'objectiveGuiMaxUm': 0}}

    def test_controls_disable_on_stale_fault_pending_and_expiry(self):
        hb = self.heartbeat()
        expires = time.time()+120
        self.assertTrue(may_jog(hb, None, 'a'*32, expires, True, 'down'))
        self.assertFalse(may_jog(hb, {}, 'a'*32, expires, True, 'up'))
        self.assertFalse(may_jog(hb, None, 'a'*32, time.time()-1, True, 'up'))
        self.assertFalse(may_jog(hb, None, 'a'*32, expires, False, 'up'))
        hb['timestamp'] -= 4
        self.assertFalse(may_jog(hb, None, 'a'*32, expires, True, 'up'))
        hb = self.heartbeat()
        hb['faulted'] = True
        self.assertFalse(may_jog(hb, None, 'a'*32, expires, True, 'down'))

    def test_stopped_heartbeat_preserves_reason_but_never_enables_movement(self):
        with tempfile.TemporaryDirectory() as directory:
            mailbox = JogMailbox(Path(directory)/'session')
            atomic_json(mailbox.directory/'heartbeat.json', {
                'session': mailbox.session, 'timestamp': time.time()-100,
                'protocol': 3, 'transport': 'foreground', 'state': 'stopped',
                'reason': 'Python shutdown request'})
            heartbeat = mailbox.heartbeat()
            self.assertEqual(heartbeat['reason'], 'Python shutdown request')
            self.assertFalse(may_jog(heartbeat, None, 'a'*32, time.time()+120, True, 'up'))

    def test_immutable_heartbeat_reader_selects_latest_numbered_snapshot(self):
        with tempfile.TemporaryDirectory() as directory:
            mailbox = JogMailbox(Path(directory)/'session')
            first = {'session': mailbox.session, 'timestamp': time.time(), 'state': 'ready', 'moves': 1}
            atomic_json(mailbox.directory/'heartbeat_00000000000000000001.json', first)
            second = dict(first, moves=2)
            atomic_json(mailbox.directory/'heartbeat_00000000000000000002.json', second)
            self.assertEqual(mailbox.heartbeat()['moves'], 2)
            mailbox.send('probe')
            self.assertFalse((mailbox.directory/'request.json').exists())
            self.assertEqual(len(list(mailbox.directory.glob('request_*.json'))), 1)

    def test_move_reply_waits_for_fresh_heartbeat_without_losing_arm(self):
        class FakeMailbox:
            pending = None
            current_heartbeat = None
            reply = {'ok': True, 'command': 'move_once', 'armId': 'a'*32,
                     'armExpires': time.time()+120, 'faulted': False}

            def heartbeat(self):
                return self.current_heartbeat

            def receive(self):
                reply = self.reply
                self.reply = None
                return reply

        window = tk.Tk()
        window.withdraw()
        try:
            console = JogConsole(window, auto_prepare=False)
            console.confirmed.set(True)
            console.mailbox = FakeMailbox()
            console.poll()
            self.assertEqual(console.arm_id, 'a'*32)
            self.assertTrue(console.up_button.instate(['disabled']))
            self.assertTrue(console.down_button.instate(['disabled']))
            console.mailbox.current_heartbeat = self.heartbeat()
            console.poll()
            self.assertTrue(console.up_button.instate(['!disabled']))
            self.assertTrue(console.down_button.instate(['!disabled']))
            console.mailbox.current_heartbeat = {'protocol': 3, 'transport': 'foreground',
                'state': 'stopped', 'reason': 'session lifetime expired'}
            console.poll()
            self.assertEqual(console.arm_id, '')
            self.assertIn('stopped', console.status.get())
            self.assertEqual(console.detail.get(), 'session lifetime expired')
            self.assertTrue(console.up_button.instate(['disabled']))
        finally:
            window.destroy()

    def test_actual_manual_position_is_outside_original_session_envelope(self):
        hb = self.heartbeat()
        hb['originUm'] = -6189.4
        hb['display']['objectiveUm'] = -13065.3
        position, low, high, inside = envelope_readback(hb)
        self.assertAlmostEqual(position, -13065.3)
        self.assertAlmostEqual(low, -11189.4)
        self.assertAlmostEqual(high, -1189.4)
        self.assertFalse(inside)

    def test_manual_handoff_reenables_arm_button_but_never_sends_automatic_move(self):
        class FakeMailbox:
            pending = None
            current = None
            sent = []

            def heartbeat(self): return self.current
            def receive(self): return None
            def send(self, command, parameters=None):
                self.sent.append((command, parameters))
                self.pending = {'command': command, 'expires_at': time.time()+15}

        window = tk.Tk()
        window.withdraw()
        try:
            console = JogConsole(window, auto_prepare=False)
            console.confirmed.set(True)
            mailbox = FakeMailbox()
            mailbox.sent = []
            console.mailbox = mailbox
            console.arm_id = 'a'*32
            console.arm_expires = time.time()+120
            console.last_reply_sequence = 5
            mailbox.current = self.heartbeat()
            mailbox.current.update(processedSequence=4, armId='')
            # A pre-reply heartbeat cannot revoke the new arm identity.
            console.poll()
            self.assertEqual(console.arm_id, 'a'*32)
            self.assertTrue(console.up_button.instate(['disabled']))
            mailbox.current.update(processedSequence=5)
            mailbox.current['display']['objectiveUm'] -= 10
            console.poll()
            self.assertEqual(console.arm_id, '')
            self.assertTrue(console.arm_button.instate(['!disabled']))
            self.assertTrue(console.up_button.instate(['disabled']))
            self.assertEqual(mailbox.sent, [])
            console.arm()
            self.assertEqual(mailbox.sent[0][0], 'arm')
            self.assertEqual(mailbox.sent[0][1]['objectiveUm'], -6210)
        finally:
            window.destroy()

    def test_outside_envelope_disables_arm_and_explains_without_resetting_origin(self):
        class FakeMailbox:
            pending = None
            current = None
            def heartbeat(self): return self.current
            def receive(self): return None
            def send(self, *_args): raise AssertionError('Out-of-range GUI must not arm or move.')

        window = tk.Tk()
        window.withdraw()
        try:
            console = JogConsole(window, auto_prepare=False)
            console.confirmed.set(True)
            console.mailbox = FakeMailbox()
            hb = self.heartbeat()
            hb.update(originUm=-6189.4, armId='')
            hb['display']['objectiveUm'] = -13065.3
            console.mailbox.current = hb
            console.poll()
            self.assertIn('Outside session travel range', console.status.get())
            self.assertIn('-13065.300', console.detail.get())
            self.assertTrue(console.arm_button.instate(['disabled']))
            console.arm()
            self.assertEqual(hb['originUm'], -6189.4)
        finally:
            window.destroy()

    def test_multiple_deliberate_requests_allowed_only_after_matching_reply(self):
        with tempfile.TemporaryDirectory() as directory:
            mailbox = JogMailbox(Path(directory)/'session')
            first = mailbox.send('move_once', {'armId': 'a'*32, 'direction': 'up'})
            with self.assertRaises(ValueError):
                mailbox.send('move_once', {'armId': 'a'*32, 'direction': 'down'})
            reply = {k: first[k] for k in ('session', 'id', 'sequence')}
            reply['ok'] = True
            atomic_json(mailbox.directory/f"result_{first['id']}.json", reply)
            self.assertTrue(mailbox.receive()['ok'])
            second = mailbox.send('move_once', {'armId': 'a'*32, 'direction': 'down'})
            self.assertEqual(second['sequence'], first['sequence']+1)
            self.assertNotEqual(first['id'], second['id'])
            self.assertEqual(second['protocol'], 3)
            self.assertEqual(second['expires_at']-second['created_at'], 5)

    def test_gui_double_click_does_not_queue_second_move(self):
        window = tk.Tk()
        window.withdraw()
        try:
            with tempfile.TemporaryDirectory() as directory:
                console = JogConsole(window, auto_prepare=False)
                console.mailbox = JogMailbox(Path(directory)/'session')
                console.heartbeat = self.heartbeat()
                console.confirmed.set(True)
                console.arm_id = 'a'*32
                console.arm_expires = time.time()+120
                console.jog('up')
                first = dict(console.mailbox.pending)
                console.jog('down')
                self.assertEqual(console.mailbox.pending, first)
                self.assertTrue(console.up_button.instate(['disabled']))
                self.assertTrue(console.down_button.instate(['disabled']))
                self.assertEqual(console.arm_id, '')
        finally:
            window.destroy()


if __name__ == '__main__':
    unittest.main()
