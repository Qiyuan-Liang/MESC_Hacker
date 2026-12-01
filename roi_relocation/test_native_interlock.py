"""New control owners refuse unresolved starts before any driver/COM operation.
Mandatory: Do not modify ANY existing MES program, code, or installation file.
Offline fake objects and private temporary markers only; no hardware connection.
"""
import json
import pytest
from control_v5 import controller as mes
from stage_xy import controller as stage


@pytest.mark.parametrize('contents',['{"resolved":false}','broken','{}'])
def test_unresolved_or_damaged_marker_blocks_both_new_control_owners(tmp_path,monkeypatch,contents):
    marker=tmp_path/'pending.json';marker.write_text(contents)
    monkeypatch.setattr(mes,'NATIVE_START_INTERLOCK',marker);monkeypatch.setattr(stage,'NATIVE_START_INTERLOCK',marker)
    with pytest.raises(mes.OutcomeUnknown):mes.MesController()._claim()
    fake=stage.Controller.__new__(stage.Controller)
    with pytest.raises(RuntimeError,match='unresolved'):fake.connect({})


def test_only_explicitly_resolved_marker_releases_software_gate(tmp_path,monkeypatch):
    marker=tmp_path/'pending.json';marker.write_text('{"resolved":true}')
    monkeypatch.setattr(mes,'NATIVE_START_INTERLOCK',marker);monkeypatch.setattr(stage,'NATIVE_START_INTERLOCK',marker)
    mes.assert_native_start_resolved();stage.assert_native_start_resolved()


def test_retired_owner_recovers_on_connect_with_exact_replacement_proof(tmp_path, monkeypatch):
    from control_v5 import verify_retired_match_owner as recovery

    marker = tmp_path / 'pending.json'
    marker.write_text('{"resolved":false,"matlabPid":101,"requiresNativeSessionRetirement":true}')
    monkeypatch.setattr(mes, 'NATIVE_START_INTERLOCK', marker)

    def running_old(pid, **kwargs):
        assert pid == 101
        raise RuntimeError('Previous session still running.')

    monkeypatch.setattr(recovery, 'verify_replacement', running_old)
    with pytest.raises(mes.OutcomeUnknown, match='Previous session still running'):
        mes.assert_native_start_resolved()
    assert not json.loads(marker.read_text())['resolved']
    monkeypatch.setattr(recovery, 'verify_replacement', lambda *a, **k: dict(newMatlabPid=102, newMesState='Stopped'))
    mes.assert_native_start_resolved()
    assert json.loads(marker.read_text())['newMatlabPid'] == 102
