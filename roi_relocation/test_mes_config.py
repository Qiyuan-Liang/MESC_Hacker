"""Fake transport only: never connects MATLAB or hardware.
Mandatory: Do not modify ANY existing MES program, code, or installation file.
"""
import json,subprocess,time
from pathlib import Path
from types import SimpleNamespace
import pytest
from roi_relocation import mes_config


class Owner:
    def __init__(self):self.claims=0;self.closed=False
    def _claim(self):self.claims+=1
    def close(self):self.closed=True


def adapter(monkeypatch,tmp_path):
    monkeypatch.setattr(mes_config,'MesController',Owner)
    c=mes_config.MesPatternConfig();c.folder=tmp_path
    return c


def test_unknown_transport_never_replays_or_restores(monkeypatch,tmp_path):
    c=adapter(monkeypatch,tmp_path);calls=[]
    def missing(*args,**kwargs):calls.append(1);raise subprocess.TimeoutExpired('fake',30)
    monkeypatch.setattr(mes_config.subprocess,'run',missing)
    with pytest.raises(RuntimeError,match='No verified MES reply'):c.inspect()
    with pytest.raises(RuntimeError,match='Unknown native configuration'):c.restore()
    assert c.unknown and not c.close() and len(calls)==1


def test_loaded_session_requires_verified_restore_before_close(monkeypatch,tmp_path):
    c=adapter(monkeypatch,tmp_path);actions=[]
    def reply(args,**kwargs):
        entry=Path(args[-1]);q=json.loads((entry.parent/'request.json').read_text());actions.append(q['action'])
        r=dict(id=q['id'],ok=True,uncertain=False,token='example')
        (entry.parent/'reply.json').write_text(json.dumps(r));return SimpleNamespace(stdout='',stderr='')
    monkeypatch.setattr(mes_config.subprocess,'run',reply)
    c.inspect();c.load({'example':'pure fake'})
    with pytest.raises(RuntimeError,match='Restore'):c.close()
    assert actions==['inspect','load_line']
    c.restore();assert c.close() and c.owner.closed
    assert actions==['inspect','load_line','restore','close']


def test_configuration_request_has_an_isolated_function_workspace(monkeypatch,tmp_path):
    c=adapter(monkeypatch,tmp_path)
    def reply(args,**kwargs):
        entry=Path(args[-1]);q=json.loads((entry.parent/'request.json').read_text())
        text=entry.read_text()
        assert text.startswith('function mesroi_'+q['id']+'()\n') and entry.stem=='mesroi_'+q['id']
        (entry.parent/'reply.json').write_text(json.dumps(dict(id=q['id'],ok=True,uncertain=False)))
        return SimpleNamespace(stdout='',stderr='')
    monkeypatch.setattr(mes_config.subprocess,'run',reply)
    c.inspect();assert c.close()


def test_panel_independent_reader_has_no_write_path_and_releases_read_only_lease(monkeypatch,tmp_path):
    monkeypatch.setattr(mes_config,'MesController',Owner)
    r=mes_config.MesPlacementReader();r.folder=tmp_path
    with pytest.raises(RuntimeError,match='Read-only'):r.load({})
    with pytest.raises(RuntimeError,match='Read-only'):r.restore()
    r.owner._claim();r.unknown=True
    assert r.close() and r.owner.closed


def test_verified_match_dispatches_once_and_lost_reply_blocks_repeat(monkeypatch, tmp_path):
    from stage_xy import controller

    def stage_unavailable(*args, **kwargs):
        pytest.fail('Configuration must not connect to the stage.')

    monkeypatch.setattr(controller, 'Controller', stage_unavailable)
    monkeypatch.setattr(mes_config, 'CONTROL_ROOT', tmp_path)
    monkeypatch.setattr(mes_config, 'MesController', Owner)
    (tmp_path / 'runtime').mkdir()
    calls = []

    def run(args, **kwargs):
        folder = Path(args[-1]).parent
        request = json.loads((folder / 'request.json').read_text())
        calls.append(request)
        if len(calls) == 2:
            raise subprocess.TimeoutExpired('fake', 30)
        (folder / 'reply.json').write_text(json.dumps(dict(id=request['id'], ok=True, attempted=True,
                                                           uncertain=False, visiblePattern=2,
                                                           libraryVerified=True, keptLoaded=True)))
        return SimpleNamespace(stdout='', stderr='')

    monkeypatch.setattr(mes_config.subprocess, 'run', run)
    match = dict(id='verified', expiresAt=time.time()-60, finalFocus={'matlabPid':1})
    proposal = dict(matchRecord=match, originalPattern={'guideLine': [0, 0, 0]},
                    translatedPattern={'guideLine': [1, 0, 0]})
    assert mes_config.MesMatchedRoiConfig().apply(proposal)['visiblePattern'] == 2
    assert calls[0]['action'] == 'load'
    assert calls[0]['parameters']['target'] == proposal['translatedPattern']
    with pytest.raises(RuntimeError, match='No verified MES reply'):
        mes_config.MesMatchedRoiConfig().apply(proposal)
    with pytest.raises(RuntimeError, match='reconciliation'):
        mes_config.MesMatchedRoiConfig().apply(proposal)
    assert len(calls) == 2


def test_previous_load_reconciliation_archives_marker_without_a_pattern_write(monkeypatch, tmp_path):
    monkeypatch.setattr(mes_config, 'CONTROL_ROOT', tmp_path)
    monkeypatch.setattr(mes_config, 'MesController', Owner)
    runtime = tmp_path / 'runtime'
    audit = runtime / 'roi_config_previous'
    attempt = audit / 'attempt'
    attempt.mkdir(parents=True)
    match = dict(id='matched', expiresAt=time.time()+60, finalFocus={'matlabPid':1})
    marker = runtime / 'MATCHED_ROI_WRITE_PENDING.json'
    marker.write_text(json.dumps(dict(matchId=match['id'], auditDirectory=str(audit))))
    records = {
        'request': dict(id=attempt.name, action='load', parameters={'match':match}),
        'reply': dict(id=attempt.name, attempted=True, uncertain=True),
        'written_library': {'patterns':['after']},
        'before': dict(collection={'patterns':['before']}, protocol={}, alignmentEnabled=True),
    }
    for name, data in records.items():
        (attempt / f'{name}.json').write_text(json.dumps(data))
    actions = []

    def call(self, action, parameters):
        actions.append(action)
        assert parameters['writtenLibrary'] == records['written_library']
        return dict(attempted=False, protocolVerified=True, state='previous_profile_verified_geometry_edited')

    monkeypatch.setattr(mes_config.MesMatchedRoiConfig, 'call', call)
    result = mes_config.MesMatchedRoiConfig().apply({'matchRecord':match})
    assert result['reconciledPrevious'] and actions == ['reconcile']
    assert not marker.exists()
    assert (attempt / 'resolved_pending_marker.json').exists()
