"""Offline protocol tests; no connection to MESc or microscope.

Mandatory: Do not modify ANY existing MES program, code, or installation file.
"""

import unittest
import uuid
from pathlib import Path
from unittest.mock import patch

import numpy as np

from femtoapi_reader import PROJECT_ROOT, ReadOnlyFemtoAPI, decode_reply, download_recording, normalize_handle, validate_recording


class FakeSocket:
    def __init__(self, reply='{"unitHandles":[[1,0,2]]}'):
        self.reply = reply
        self.sent = []

    def send(self, command):
        self.sent.append(command)

    def recv(self):
        return self.reply


class ReaderTests(unittest.TestCase):
    def test_actuation_and_writes_never_reach_transport(self):
        socket = FakeSocket()
        api = ReadOnlyFemtoAPI(socket)
        for method in ["setAxisPosition", "start", "saveFileAsync", "setUnitMetadata",
                       "getFileList();FemtoAPIAcquisition.start()"]:
            with self.subTest(method=method), self.assertRaises(ValueError):
                api.query(method)
        self.assertEqual(socket.sent, [])

    def test_json_escaped_arguments_do_not_inject_code(self):
        socket = FakeSocket()
        api = ReadOnlyFemtoAPI(socket)
        api.query("getChildTree", '\");evil();("')
        self.assertEqual(socket.sent, ['FemtoAPIFile.getChildTree("\\\");evil();(\\\"")'])

    def test_handle_validation(self):
        self.assertEqual(normalize_handle([12, 0, 3], 3), "12,0,3")
        for handle in ["12,0,3);evil()", "1,-2,3", [True, 0, 2], "1,2", None]:
            with self.subTest(handle=handle), self.assertRaises(ValueError):
                normalize_handle(handle, 3)

    def test_nested_json_and_binary_rejection(self):
        self.assertEqual(decode_reply('"[1,2]"'), [1, 2])
        with self.assertRaises(ValueError):
            decode_reply(b"binary")

    def test_plain_session_handle_is_accepted_only_for_that_command(self):
        self.assertEqual(decode_reply("11,0", allow_session_handle=True), "11,0")
        with self.assertRaises(ValueError):
            decode_reply("11,0")

    def test_unbounded_pixel_reads_do_not_reach_transport(self):
        socket = FakeSocket()
        api = ReadOnlyFemtoAPI(socket)
        for origin, counts in [("0,0,0", "1001,1001,1"), ("0,0,0", "4,0,1"),
                               ("0,0,0", "4,3"), ("0,0,0", "Inf,3,1")]:
            with self.subTest(counts=counts), self.assertRaises(ValueError):
                api.query("readRawChannelDataJSON", "1,0,0,0", origin, counts)
        self.assertEqual(socket.sent, [])

    def test_active_and_unknown_recording_state_rejected(self):
        for state in [True, None, "false", 0]:
            with self.subTest(state=state), self.assertRaises(ValueError):
                validate_recording(dict(uuid="test", isBeingRecorded=state, logicalDimSizes=[4, 3, 2]))


class SyntheticRecording:
    def __init__(self, change_identity=False, transpose=False):
        self.volume = np.arange(24, dtype="uint16").reshape(2, 3, 4)
        self.audit = []
        self.base_reads = 0
        self.change_identity = change_identity
        self.transpose = transpose

    def unit_metadata(self, unit, item):
        if item == "BaseUnitMetadata":
            self.base_reads += 1
            return dict(uuid="different" if self.change_identity and self.base_reads > 1 else "test-unit",
                        isBeingRecorded=False, logicalDimSizes=[4, 3, 2])
        if item == "ChannelInfo":
            return {"channels": [dict(channelIdx=0, name="UG", dataType="uint16")]}
        return {"viewports": []}

    def query(self, method, handle, origin, counts):
        assert method == "readRawChannelDataJSON"
        x, y, z = map(int, origin.split(","))
        cx, cy, cz = map(int, counts.split(","))
        values = self.volume[z:z+cz, y:y+cy, x:x+cx]
        if self.transpose and cx > 1 and cy > 1:
            values = values.transpose(0, 2, 1)
        return values.reshape(-1).tolist()


class ExportTests(unittest.TestCase):
    def fixture_root(self):
        # Keep immutable test evidence in this project; no recursive cleanup.
        root = PROJECT_ROOT / "runtime" / ("reader_test_" + uuid.uuid4().hex)
        root.mkdir(parents=True)
        return root

    def test_z_y_x_export_round_trip_and_identity(self):
        api = SyntheticRecording()
        with patch("femtoapi_reader.PROJECT_ROOT", self.fixture_root()):
            directory, manifest = download_recording(api, "1,0,0")
        self.assertEqual(manifest["status"], "export_verified")
        self.assertTrue(manifest["channels"][0]["rowColumnSlabsMatch"])
        np.testing.assert_array_equal(np.load(directory / "channel_0.npy"), api.volume)

    def test_identity_change_and_transposed_pixels_rejected(self):
        for api in [SyntheticRecording(change_identity=True), SyntheticRecording(transpose=True)]:
            with self.subTest(api=api), patch("femtoapi_reader.PROJECT_ROOT", self.fixture_root()):
                with self.assertRaises(ValueError):
                    download_recording(api, "1,0,0")


if __name__ == "__main__":
    unittest.main()
