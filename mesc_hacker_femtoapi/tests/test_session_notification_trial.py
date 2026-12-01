import importlib.util,json
from pathlib import Path
import pytest


def probe():
    path=Path(__file__).resolve().parents[2]/'maintenance/femtoapi_session_notification_trial.py'
    spec=importlib.util.spec_from_file_location('notification_probe',path);module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module);return module


def test_notifications_never_trigger_followup_commands(tmp_path):
    now=[0.];calls=[];closed=[]
    class Socket:
        def settimeout(self,value):pass
        def recv(self):
            now[0]+=.4
            return json.dumps(dict(event='sessionMetadataChanged',values=[dict(unitHandles=['1,0,0'])]))
    class Endpoint:
        ws=Socket()
        def connect(self):return self
        def query(self,*args):
            calls.append(args)
            return '1,0' if args==('getCurrentSession',) else dict(unitHandles=[])
        def close(self):closed.append(True)
    probe().observe(Endpoint,tmp_path/'trial',1,clock=lambda:now[0])
    assert calls==[('getCurrentSession',),('getSessionMetadata','1,0','subscribe')]
    assert closed==[True]
    events=[json.loads(s) for s in (tmp_path/'trial/events.jsonl').read_text().splitlines()]
    assert events[-1]['notifications']==3 and events[-1]['APICommandsSent']==2


def test_unsupported_subscription_closes_without_retry(tmp_path):
    calls=[]
    class Endpoint:
        def connect(self):return self
        def query(self,*args):calls.append(args);return '1,0' if len(calls)==1 else None
        def close(self):calls.append('closed')
    with pytest.raises(ValueError,match='Unsupported'):probe().observe(Endpoint,tmp_path/'bad',1)
    assert len(calls)==3 and calls[-1]=='closed'
