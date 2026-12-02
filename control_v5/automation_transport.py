"""One project pipe worker for commands/event waits in the existing MATLAB session.

Mandatory: Do not modify ANY existing MES program, code, or installation file.
No MATLAB startup/quit, TCP service, native polling loop or action resend.
The worker releases its COM reference after every request. Only the worker
process may be terminated on a transport timeout; MATLAB is never terminated.
"""
from __future__ import annotations

import json
from pathlib import Path
import queue
import subprocess
import threading
import time
import uuid


class AutomationTransport:
    def __init__(self, root, powershell, popen=subprocess.Popen):
        self.root, self.powershell = Path(root).resolve(), str(powershell)
        self._popen = popen
        self.process = None
        self.messages = queue.Queue()
        self.failed = False

    def _start(self):
        if self.failed:
            raise OSError('The MATLAB transport stopped; reconcile before reconnecting')
        self.process = self._popen([self.powershell,'-NoProfile','-STA','-File',str(self.root/'automation_worker.ps1')],
            stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,
            text=True,encoding='utf-8',bufsize=1,
            creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        process = self.process
        def read():
            try:
                for line in process.stdout:
                    self.messages.put(line)
            finally:
                self.messages.put(None)
        threading.Thread(target=read,daemon=True,name='MES-COM-replies').start()

    def __call__(self, script, timeout=20, on_idle=None, interval=.75):
        script = Path(script).resolve()
        if not script.is_relative_to(self.root) or script.suffix != '.m' or not script.is_file():
            raise ValueError('Only existing project scripts are allowed')
        if self.process is None:
            self._start()
        if self.failed or self.process.poll() is not None:
            raise OSError('The existing MATLAB transport exited; no request was sent')
        identity = uuid.uuid4().hex
        self.process.stdin.write(json.dumps(dict(id=identity,script=str(script)))+'\n')
        self.process.stdin.flush()
        deadline=time.monotonic()+timeout
        while True:
            remaining=deadline-time.monotonic()
            if remaining<=0:
                self.failed=True
                raise subprocess.TimeoutExpired(str(script),timeout)
            try:
                line=self.messages.get(timeout=min(remaining,interval) if on_idle else remaining)
                break
            except queue.Empty as exc:
                if time.monotonic()>=deadline:
                    self.failed=True
                    raise subprocess.TimeoutExpired(str(script),timeout) from exc
                if on_idle:
                    try:on_idle() # Local observer only; never another MATLAB request.
                    except Exception as exc:
                        self.failed=True
                        raise OSError('Local wait observation failed; the native outcome must be reconciled') from exc
        if line is None:
            self.failed = True
            raise OSError('The MATLAB transport exited without a reply; no action resent')
        try:
            reply = json.loads(line)
            if reply['id'] != identity:
                raise ValueError('COM worker reply identity mismatch')
        except (ValueError,KeyError) as exc:
            self.failed = True
            raise OSError('Invalid COM worker reply; no action resent') from exc
        return subprocess.CompletedProcess([str(script)],reply['returncode'],reply['stdout'],reply['stderr'])

    def close(self):
        process, self.process = self.process, None
        if process is None:
            return
        if process.poll() is None:
            try:
                process.stdin.write(json.dumps(dict(id='close',command='quit'))+'\n')
                process.stdin.flush()
                process.wait(timeout=1)
            except (OSError,subprocess.TimeoutExpired):
                process.terminate()  # This project's helper only; never MATLAB.
                try:process.wait(timeout=1)
                except subprocess.TimeoutExpired:pass
        for stream in (process.stdin,process.stdout,process.stderr):
            if stream:
                stream.close()
