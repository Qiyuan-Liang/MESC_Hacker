"""Pipe-worker protocol tests; no subprocess, COM or microscope operation.
Mandatory: Do not modify ANY existing MES program, code, or installation file.
"""
import json
import queue
import subprocess
from types import SimpleNamespace
import pytest
from control_v5.automation_transport import AutomationTransport


class Pipe:
    def __init__(self):self.q=queue.Queue()
    def __iter__(self):return self
    def __next__(self):
        value=self.q.get()
        if value is None:raise StopIteration
        return value
    def close(self):pass


def harness(tmp_path, respond=True):
    calls=[];started=[]
    def spawn(*args,**kwargs):
        stdout=Pipe();p=SimpleNamespace(stdout=stdout,stderr=Pipe(),done=False)
        def write(line):
            message=json.loads(line)
            if message.get('command')=='quit':p.done=True;stdout.q.put(None)
            else:
                calls.append(message)
                if respond:stdout.q.put(json.dumps(dict(id=message['id'],returncode=0,stdout='',stderr=''))+'\n')
        p.stdin=SimpleNamespace(write=write,flush=lambda:None,close=lambda:None)
        p.poll=lambda:0 if p.done else None
        p.wait=lambda **kwargs:0
        p.terminate=lambda:setattr(p,'done',True)
        started.append(p);return p
    entry=tmp_path/'entry.m';entry.write_text('% synthetic')
    return AutomationTransport(tmp_path,'powershell',popen=spawn),entry,calls,started


def test_reuses_one_helper_for_separate_identified_commands(tmp_path):
    w,p,calls,started=harness(tmp_path)
    try:
        assert w(p).returncode==0 and w(p).returncode==0
        assert len(started)==1 and len(calls)==2 and calls[0]['id']!=calls[1]['id']
    finally:w.close()


def test_timeout_never_replays_or_restarts_the_worker(tmp_path):
    w,p,calls,started=harness(tmp_path,False)
    try:
        with pytest.raises(subprocess.TimeoutExpired):w(p,timeout=.01)
        with pytest.raises(OSError):w(p,timeout=.01)
        assert len(calls)==1 and len(started)==1
    finally:w.close()


def test_local_observations_during_one_pending_com_call_send_no_more_commands(tmp_path):
    w,p,calls,started=harness(tmp_path,False);observations=[]
    def observe():
        observations.append(1)
        if len(observations)==2:
            started[0].stdout.q.put(json.dumps(dict(id=calls[0]['id'],returncode=0,stdout='',stderr=''))+'\n')
    try:
        assert w(p,timeout=1,on_idle=observe,interval=.01).returncode==0
        assert len(calls)==1 and len(observations)==2
    finally:w.close()


def test_observer_failure_latches_transport_without_replay(tmp_path):
    w,p,calls,started=harness(tmp_path,False)
    def fail():raise RuntimeError('synthetic observer failure')
    try:
        with pytest.raises(OSError,match='reconciled'):w(p,timeout=1,on_idle=fail,interval=.01)
        with pytest.raises(OSError):w(p)
        assert len(calls)==1
    finally:w.close()
