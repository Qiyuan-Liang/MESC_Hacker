import importlib.util
from pathlib import Path
import pytest


def probe():
    p=Path(__file__).resolve().parents[2]/'maintenance/femtoapi_targeted_poll_trial.py'
    s=importlib.util.spec_from_file_location('targeted_poll',p);m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m


@pytest.mark.parametrize('slow',[False,True])
def test_bounded_poll_only_queries_one_session_and_stops_on_slow_reply(tmp_path,slow):
    now=[0.];calls=[];closed=[]
    class Socket:
        def settimeout(self,value):assert value==2
    class API:
        ws=Socket()
        def connect(self):return self
        def query(self,*args):
            calls.append(args);now[0]+=.3 if slow else .001
            return dict(uuid='same-session',unitHandles=[[11,0,0]])
        def close(self):closed.append(True)
    run=lambda:probe().poll(API,tmp_path/'trial',seconds=5,clock=lambda:now[0],pause=lambda n:now.__setitem__(0,now[0]+n))
    if slow:
        with pytest.raises(TimeoutError):run()
        assert len(calls)==1
    else:run();assert len(calls)==3
    assert all(c==('getSessionMetadata','11,0') for c in calls) and closed==[True]


def test_transport_failure_closes_without_retry_or_followup(tmp_path):
    calls=[];closed=[]
    class Socket:
        def settimeout(self,value):assert value==2
    class API:
        ws=Socket()
        def connect(self):return self
        def query(self,*args):
            calls.append(args)
            raise ConnectionError('simulated missing reply')
        def close(self):closed.append(True)
    folder=tmp_path/'failed_trial'
    with pytest.raises(ConnectionError,match='missing reply'):
        probe().poll(API,folder)
    assert calls==[('getSessionMetadata','11,0')] and closed==[True]
    import json
    events=[json.loads(line) for line in (folder/'events.jsonl').read_text().splitlines()]
    assert [event['event'] for event in events]==['failed','closed']
    assert all(event['APICommandsSent']==1 for event in events)
    assert events[-1]['pixelReads']==events[-1]['nativeCalls']==0
