"""No real connection is made: inject a fake endpoint and a simulated clock."""
import importlib.util
import json
from pathlib import Path
import pytest


def module():
    path=Path(__file__).resolve().parents[2]/'maintenance/femtoapi_idle_connection_trial.py'
    spec=importlib.util.spec_from_file_location('idle_trial',path)
    result=importlib.util.module_from_spec(spec);spec.loader.exec_module(result);return result


def test_default_plan_has_no_network_and_no_commands():
    plan=module().plan()
    assert plan['networkEnabledByDefault'] is False
    assert plan['APICommands']==plan['pixelReads']==plan['nativeCalls']==0


def test_connection_only_trial_never_queries_or_retries(tmp_path):
    m=module();calls=[];now=[0.]
    class Endpoint:
        def connect(self):calls.append('connect');return self
        def close(self):calls.append('close')
        def query(self,*args):pytest.fail('Connection-only trial cannot send API commands')
    folder=tmp_path/'trial'
    m.run_trial(Endpoint,folder,1,clock=lambda:now[0],pause=lambda n:now.__setitem__(0,now[0]+n))
    events=[json.loads(s) for s in (folder/'events.jsonl').read_text().splitlines()]
    assert calls==['connect','close']
    assert [e['event'] for e in events]==['operator_armed','idle_connection_opened','connection_closed']
    assert all(e['APICommandsSent']==0 for e in events)


def test_failed_connection_closes_once_without_retry(tmp_path):
    m=module();calls=[]
    class Endpoint:
        def connect(self):calls.append('connect');raise TimeoutError('fake handshake timeout')
        def close(self):calls.append('close')
    with pytest.raises(TimeoutError):m.run_trial(Endpoint,tmp_path/'failure',1)
    assert calls==['connect','close']
