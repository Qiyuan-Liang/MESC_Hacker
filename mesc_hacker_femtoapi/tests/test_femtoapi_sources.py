"""Read-only integration and GUI gating tests on synthetic API recordings.

Mandatory: Do not modify ANY existing MES program, code, or installation file.
The sentinel live .mesc below is not HDF5: opening it with h5py would fail.
"""
import hashlib
import json
from pathlib import Path
from threading import Event

import numpy as np
import pytest
from PySide6.QtCore import Qt

from mesc_reader_app import femtoapi_source, femtoapi_transport
from mesc_reader_app.femtoapi_source import FemtoRepository
from mesc_reader_app.femto_window import FemtoMainWindow
from mesc_reader_app.file_access import delete_trials, save_comments
from mesc_reader_app.reader import read_image
from mesc_reader_app.models import CancelledError
from mesc_reader_app.api_comments import CommentConflict, save_api_comment, send_comment_payload


class FakeWriteSocket:
    def __init__(self, owner):
        self.owner = owner

    def send(self, command):
        prefix = "FemtoAPIFile.setUnitMetadata("
        assert command.startswith(prefix) and command.endswith(")")
        handle, item, text = json.loads("[" + command[len(prefix):-1] + "]")
        assert handle == "11,0,2" and item == "BaseUnitMetadata"
        payload = json.loads(text)
        self.owner.writes.append(payload)
        self.owner.base = payload
        if self.owner.tamper:
            self.owner.base["xDim"] = 999

    def recv(self):
        if self.owner.lost_ack:
            raise TimeoutError("simulated lost acknowledgement")
        return "true"


class FakeAPI:
    def __init__(self, live, active=False, method="zStack"):
        self.audit = []
        self.pixels = np.arange(24, dtype="uint16").reshape(2, 3, 4)
        self.file = dict(handle=[11], uuid="file-uuid", path=str(live), sessionHandles=[[11, 0]], isModified=True)
        self.base = dict(uuid="unit-uuid", methodType=method, imageRole="measurement", comment="test stack",
                         logicalDimSizes=[4, 3, 2], xDim=4, yDim=3, zDim=2, pixelSizeX=[0.5],
                         pixelSizeY=[0.5], pixelSizeZ=[5], zMode="slow", isBeingRecorded=active)
        self.closed = False
        self.writes = []
        self.ws = FakeWriteSocket(self)
        self.lost_ack = False
        self.tamper = False
        self.other_unit_active = False

    def connect(self):
        self.closed = False
        return self

    def close(self):
        self.closed = True

    def inventory(self):
        return [dict(metadata=self.file, units=[dict(handle="11,0,2", base=self.base)])]

    def unit_metadata(self, unit, item):
        if unit == "11,0,3":
            return dict(uuid="other", isBeingRecorded=True)
        assert unit == "11,0,2"
        if item == "BaseUnitMetadata":
            return dict(self.base)
        if item == "ChannelInfo":
            return {"channels": [dict(channelIdx=0, name="UG", dataType="uint16",
                                      conversion=dict(type="LinearMapping", scale=2, offset=-10))]}
        if item == "ReferenceViewport":
            return {"viewports": [dict(width=2, height=1.5, geomTransTransl=[0, 0, -12000], geomTransRot=[0, 0, 0, 1])]}
        if item == "Roi":
            return {"rois": [], "roiFormatVersion": 2}
        return None

    def query(self, method, *args):
        self.audit.append(dict(method=method, args=args))
        if method == 'getCurrentSession':return '11,0'
        if method == 'getUnitMetadata':return self.unit_metadata(*args)
        if method == "getFileMetadata":
            return dict(self.file)
        if method == "getFileList":
            return [11]
        if method == "getSessionMetadata":
            return {"handle":[11,0],"uuid":"session-uuid","unitHandles": [[11, 0, 2]] + ([[11, 0, 3]] if self.other_unit_active else [])}
        assert method == "readRawChannelDataJSON", method
        _, origin, counts = args
        x, y, z = map(int, origin.split(","))
        cx, cy, cz = map(int, counts.split(","))
        return self.pixels[z:z+cz, y:y+cy, x:x+cx].reshape(-1).tolist()


@pytest.fixture
def api_repo(tmp_path, monkeypatch):
    # Let failed GUI tests discard only their synthetic staged edits on teardown.
    from PySide6.QtWidgets import QMessageBox
    monkeypatch.setattr(QMessageBox, "question", lambda *args: QMessageBox.StandardButton.Yes)
    monkeypatch.setattr(QMessageBox, "information", lambda *args: None)
    monkeypatch.setattr(QMessageBox, "warning", lambda *args: None)
    live = tmp_path / "source-live.mesc"
    live.write_bytes(b"DO NOT OPEN THIS LIVE SOURCE WITH HDF5")
    monkeypatch.setattr(femtoapi_source, "PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(femtoapi_transport, "PROJECT_ROOT", tmp_path)
    api = FakeAPI(live)
    repo = FemtoRepository(lambda: api)
    return repo, api, live


def test_automatic_catalog_tracks_new_units_preserving_loaded_ones(api_repo):
    repo,api,_=api_repo
    holder=repo.refresh()[0];original=holder.units[0]
    repo.cache[(original.api_handle,original.api_unit_uuid)]='cached'
    assert repo.refresh(only_changes=True) is None
    first=api.inventory()[0]
    new=dict(first['units'][0]['base'],uuid='next-unit',comment='new recording')
    api.inventory=lambda:[dict(metadata=api.file,units=[first['units'][0],dict(handle='11,0,3',base=new)])]
    updated=repo.refresh(only_changes=True)[0]
    assert updated.units[0] is original and updated.units[1].comment=='new recording'
    assert repo.cache[(original.api_handle,original.api_unit_uuid)]=='cached'
    assert repo.refresh(only_changes=True) is None


def test_live_source_is_never_opened_and_pixel_scaling_preserved(api_repo):
    repo, api, live = api_repo
    before = hashlib.sha256(live.read_bytes()).hexdigest()
    holder = repo.refresh()[0]
    unit = repo.materialize(holder.units[0])
    assert unit.source_read_only and unit.api_handle == "11,0,2"
    assert unit.layout.samples == 2 and unit.layout.axis == "Z"
    images = read_image(unit, ("UG",), frame=1, converted=False)
    np.testing.assert_array_equal(images["UG"], api.pixels[1])
    np.testing.assert_array_equal(read_image(unit, ("UG",), frame=0)["UG"], api.pixels[0]*2-10.)
    assert hashlib.sha256(live.read_bytes()).hexdigest() == before
    assert unit.file != live
    assert "ROIJSON" in unit.attributes
    assert all(c["method"] in ("getFileMetadata", "readRawChannelDataJSON") for c in api.audit)
    with pytest.raises(PermissionError):
        save_comments(holder, {unit.path: "forbidden"})
    with pytest.raises(PermissionError):
        delete_trials(holder, [unit.path])
    repo.disconnect()


def test_reused_unit_identity_is_rejected_before_pixels(api_repo):
    repo, api, _ = api_repo
    unit = repo.refresh()[0].units[0]
    api.base["uuid"] = "other-unit"
    with pytest.raises(ValueError, match="identity changed"):
        repo.materialize(unit)
    assert not any(c["method"] == "readRawChannelDataJSON" for c in api.audit)
    repo.disconnect()


def test_batched_reads_preserve_time_axis_and_raw_values(api_repo):
    repo,api,_=api_repo
    folder,manifest=femtoapi_transport.download_recording(api,'11,0,2',chunk_planes=2)
    np.testing.assert_array_equal(np.load(folder/manifest['channels'][0]['file']),api.pixels)
    slabs=[r for r in api.audit if r['method']=='readRawChannelDataJSON']
    assert slabs[0]['args'][2]=='4,3,2'


def test_linked_background_is_fetched_into_private_cache(api_repo):
    repo,api,live=api_repo;api.base.update(backgroundImagePath='/MSession_1/MUnit_0',backgroundImageIdx=[1,0])
    original=api.unit_metadata
    def metadata(handle,key):
        if handle!='11,1,0':return original(handle,key)
        if key=='BaseUnitMetadata':return dict(api.base,uuid='reference',methodType='timeSeries',imageRole='background',logicalDimSizes=[4,3,1],zDim=1,backgroundImagePath='',backgroundImageIdx=[])
        return original('11,0,2',key)
    api.unit_metadata=metadata
    unit=repo.materialize(repo.refresh()[0].units[0])
    assert unit.reference_path=='/MSession_1/MUnit_0' and unit.error is None
    np.testing.assert_array_equal(read_image(unit,('UG',),converted=False)['UG'],api.pixels[0])
    assert not any('reference image is missing' in warning for warning in unit.warnings)
    assert live.read_bytes()==b'DO NOT OPEN THIS LIVE SOURCE WITH HDF5'
    repo.disconnect()


def test_unit_data_errors_do_not_disconnect_entire_api(qtbot,monkeypatch):
    from types import SimpleNamespace
    repo=SimpleNamespace(connected=True)
    def materialize(*args):raise ValueError('Unsupported unit metadata')
    repo.materialize=materialize
    w=FemtoMainWindow(repo);qtbot.addWidget(w);w.connection_timer.stop()
    with pytest.raises(ValueError):w.load_unit_for_selection(SimpleNamespace(source_read_only=True,attributes={'IsBeingRecorded':False}),Event())
    assert repo.connected
    # Use the real empty repository solely for normal GUI teardown; no connection.
    w.repository=FemtoRepository();w.close()


def test_active_or_special_units_remain_metadata_only(api_repo):
    repo, api, _ = api_repo
    api.base["isBeingRecorded"] = True
    unit = repo.materialize(repo.refresh()[0].units[0])
    assert unit.error and "metadata only" in unit.error
    assert not any(c["method"] == "readRawChannelDataJSON" for c in api.audit)
    repo.disconnect()


def test_cancelled_read_is_not_cached_as_a_completed_snapshot(api_repo, monkeypatch):
    repo, api, _ = api_repo
    unit = repo.refresh()[0].units[0]
    cancel = Event()
    original_query = api.query

    def query(method, *args):
        result = original_query(method, *args)
        if method == "readRawChannelDataJSON":
            cancel.set()
        return result

    monkeypatch.setattr(api, "query", query)
    with pytest.raises(CancelledError):
        repo.materialize(unit, cancel)
    assert not repo.cache
    manifests = list(repo.root.parent.glob("mesc_export_*/manifest.json"))
    assert manifests
    result = json.loads(manifests[0].read_text())
    assert result["status"] == "incomplete" and result["errorType"] == "CancelledError"
    repo.disconnect()


def test_buttons_source_readonly_and_disconnect_gate(qtbot, api_repo, monkeypatch):
    repo, api, live = api_repo
    w = FemtoMainWindow(repo)
    qtbot.addWidget(w)
    w.show()
    top = w.centralWidget().layout().itemAt(0).layout()
    assert top.indexOf(w.match_fov_button) < top.indexOf(w.connect_femto_button) < top.indexOf(w.open_button)
    assert not w.match_fov_button.isEnabled()
    w.temporary_copy.setChecked(False)  # API must never switch to direct HDF5 access.
    w.connect_femto_button.click()
    qtbot.waitUntil(lambda: w.femto_connected and w.current_unit is not None and bool(w.images), timeout=20000)
    assert w.match_fov_button.isEnabled()
    assert w.connect_femto_button.isHidden()
    assert not hasattr(w,'refresh_femto_button') and w.disconnect_femto_button.isVisible()
    assert not w.background_api_hold and w.completed_auto_enabled
    assert w.edit_comments.isEnabled() and not w.edit_comments.isChecked()
    assert not w.save_comments_button.isEnabled()
    assert "FemtoAPI (data read only)" in next(iter(w.file_items.values())).text(0)
    unit = w.current_unit
    item = w.unit_items[w.unit_key(unit)]
    item.setText(1, "should not persist")
    assert item.text(1) == "test stack"
    assert not w.pending_comments
    assert b"DO NOT OPEN" in live.read_bytes()
    w.tree.clearSelection()
    assert not w.match_fov_button.isEnabled()
    w.tree.setCurrentItem(item)
    item.setSelected(True)
    qtbot.waitUntil(lambda: w.match_fov_button.isEnabled())
    qtbot.waitUntil(lambda: not w.workers)
    w.disconnect_femto_button.click()
    assert not repo.connected and repo.api is None
    assert not w.file_items and not w.units and w.current_unit is None
    assert not w.match_fov_button.isEnabled()
    assert w.connect_femto_button.isVisible()
    assert w.disconnect_femto_button.isHidden()
    w.close()


def test_disconnect_keeps_disk_sources(qtbot, api_repo, fixture_file):
    repo, _, _ = api_repo
    w = FemtoMainWindow(repo)
    qtbot.addWidget(w)
    w.connection_timer.stop()
    w.open_file(fixture_file)
    qtbot.waitUntil(lambda: w.current_unit is not None and not w.workers)
    w.connect_femto_button.click()
    qtbot.waitUntil(lambda: w.femto_connected and not w.workers)
    assert len(w.file_items) == 2
    w.disconnect_femto_button.click()
    assert list(w.file_items) == [fixture_file.resolve()]
    assert all(not unit.source_read_only for unit in w.units)
    w.close()


def test_comment_only_write_and_unicode_escape_roundtrip(api_repo):
    repo, api, live = api_repo
    unit = repo.refresh()[0].units[0]
    before = dict(api.base)
    text = "Cell 'A' \\ path\n\u6d4b\u8bd5 \"quote\""
    result = save_api_comment(repo, unit, before["comment"], text)
    assert result["verified"] and api.base["comment"] == text
    assert {k:v for k,v in before.items() if k != "comment"} == {k:v for k,v in api.base.items() if k != "comment"}
    assert len(api.writes) == 1 and live.read_bytes() == b"DO NOT OPEN THIS LIVE SOURCE WITH HDF5"
    repo.disconnect()


def test_comment_conflict_and_any_active_unit_block_before_write(api_repo):
    repo, api, _ = api_repo
    unit = repo.refresh()[0].units[0]
    with pytest.raises(CommentConflict):
        save_api_comment(repo, unit, "stale", "new")
    api.other_unit_active = True
    with pytest.raises(CommentConflict, match="recording has stopped"):
        save_api_comment(repo, unit, api.base["comment"], "new")
    assert not api.writes
    repo.disconnect()


def test_changed_api_file_identity_blocks_comment(api_repo):
    repo, api, _ = api_repo
    unit = repo.refresh()[0].units[0]
    api.file["uuid"] = "different-file"
    with pytest.raises(CommentConflict, match="File identity changed"):
        save_api_comment(repo, unit, api.base["comment"], "new")
    assert not api.writes
    repo.disconnect()


def test_uncertain_comment_is_not_retried_and_reconciles_without_resend(api_repo):
    repo, api, _ = api_repo
    unit = repo.refresh()[0].units[0]
    expected = api.base["comment"]
    api.lost_ack = True
    with pytest.raises(TimeoutError):
        save_api_comment(repo, unit, expected, "new")
    assert len(api.writes) == 1 and not repo.connected
    api.lost_ack = False
    unit = repo.refresh()[0].units[0]
    result = save_api_comment(repo, unit, expected, "new")
    assert result["outcome"] == "already_present" and len(api.writes) == 1
    repo.disconnect()


def test_comment_noncomment_payload_or_readback_change_stops(api_repo):
    repo, api, _ = api_repo
    unit = repo.refresh()[0].units[0]
    changed = dict(api.base, xDim=999)
    with pytest.raises(ValueError):
        send_comment_payload(api, unit.api_handle, api.base, changed)
    assert not api.writes
    api.tamper = True
    with pytest.raises(RuntimeError, match="readback differs"):
        save_api_comment(repo, unit, api.base["comment"], "new")
    assert len(api.writes) == 1 and not repo.connected


def test_gui_api_comment_save_keeps_deletion_blocked(qtbot, api_repo):
    repo, api, live = api_repo
    w = FemtoMainWindow(repo)
    qtbot.addWidget(w)
    w.connect_femto_button.click()
    qtbot.waitUntil(lambda: w.current_unit is not None and bool(w.images), timeout=20000)
    assert w.windowTitle() == "MESC Hacker 1.2.23"
    assert w.temporary_copy.text() == "Temporary copy (disk files)"
    w.edit_comments.setChecked(True)
    item = w.unit_items[w.unit_key(w.current_unit)]
    item.setText(1, "API comment")
    assert w.pending_comments and w.save_comments_button.isEnabled()
    w.confirm_save_comments()
    qtbot.waitUntil(lambda: w.comment_worker is None, timeout=10000)
    assert not w.pending_comments and api.base["comment"] == "API comment"
    assert live.read_bytes() == b"DO NOT OPEN THIS LIVE SOURCE WITH HDF5"
    menu = w.create_source_menu(w.snapshot.source)
    assert all(not a.isEnabled() for a in menu.actions() if "Delete" in a.text())
    w.close()


def test_connection_failure_leaves_match_disabled(qtbot, api_repo, monkeypatch):
    repo, _, _ = api_repo
    monkeypatch.setattr(repo, "refresh", lambda *args: (_ for _ in ()).throw(ConnectionError("MESc unavailable")))
    from PySide6.QtWidgets import QMessageBox
    monkeypatch.setattr(QMessageBox, "warning", lambda *args: None)
    w = FemtoMainWindow(repo)
    qtbot.addWidget(w)
    w.connect_femto_button.click()
    qtbot.waitUntil(lambda: w.femto_worker is None, timeout=10000)
    assert not w.femto_connected and not w.match_fov_button.isEnabled()
    w.close()
