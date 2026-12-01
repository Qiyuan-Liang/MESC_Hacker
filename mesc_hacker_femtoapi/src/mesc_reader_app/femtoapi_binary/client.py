"""Read-only isolated binary transfer with bounded waits and JSON fallback."""
import base64
import hashlib
import json
import logging
from pathlib import Path
import queue
import subprocess
import sys
import threading
import numpy as np
from ..femtoapi_transport import ReadOnlyFemtoAPI


class FemtoAPIBusy(BlockingIOError):
    """Yield to the server; never respond by starting a slower JSON transfer."""


class FemtoAPIReadTimeout(TimeoutError):
    """No timely reply; stop this job rather than issuing a heavier read."""


def helper_command():
    if getattr(sys,'frozen',False):
        executable=Path(sys._MEIPASS)/'spike_qc_binary/SpikeQCBinary.exe'
        return [str(executable)] if executable.is_file() else None
    root=Path(__file__).resolve().parents[4]
    executable=root/'mesc_hacker_femtoapi/.project_deps/spike_qc_binary/SpikeQCBinary.exe'
    if executable.is_file():return [str(executable)]
    python=root/'.project_deps/femto-binary/Scripts/python.exe'
    if not python.is_file():python=root.parent/'.project_deps/femto-binary/Scripts/python.exe'
    return [str(python),str(Path(__file__).with_name('helper.py'))] if python.is_file() else None


class BinaryClient:
    def __init__(self,command):
        self.audit=[]
        self.process=subprocess.Popen(command,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,
                                      text=True,encoding='utf-8',creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        self.replies=queue.Queue()
        def collect():
            try:
                for line in self.process.stdout:
                    if len(line)>12_000_000:self.replies.put(ValueError('Oversized helper reply'));break
                    self.replies.put(line)
            except Exception as exc:self.replies.put(exc)
            finally:self.replies.put(EOFError('Binary helper disconnected'))
        self.thread=threading.Thread(target=collect,daemon=True);self.thread.start()
        try:
            ready=self.receive()
            if not ready.get('ready'):
                error=ready.get('error','Binary helper unavailable')
                if error=='Server is busy!':raise FemtoAPIBusy(error)
                raise ConnectionError(error)
        except Exception:self.close();raise

    def receive(self):
        try:line=self.replies.get(timeout=10)
        except queue.Empty:raise FemtoAPIReadTimeout('FemtoAPI binary read timed out. This read was stopped without JSON fallback; wait for MESc to respond before trying again.')
        if isinstance(line,Exception):raise line
        reply=json.loads(line)
        if not isinstance(reply,dict):raise ValueError('Invalid helper reply')
        return reply

    def query(self,method,*args):
        # Validate in both processes; a malformed request never reaches the SDK.
        from .helper import validate_request
        request=dict(method=method,args=list(args));validate_request(request)
        record=dict(command='FemtoAPIFile.'+method+'('+','.join(json.dumps(a) for a in args)+')',transport='binary',responseReceived=False)
        self.audit.append(record)
        self.process.stdin.write(json.dumps(request)+'\n');self.process.stdin.flush()
        try:reply=self.receive()
        except Exception as exc:
            record['transportError']=type(exc).__name__+': '+str(exc)
            logging.getLogger(__name__).error('FemtoAPI binary read failed; no replay: %s [%s]',record['command'],record['transportError'])
            raise
        record.update(responseReceived=True,result=reply.get('result'))
        if not reply.get('ok'):
            error=reply.get('error','Binary read failed')
            if error=='Server is busy!':raise FemtoAPIBusy(error)
            raise ValueError(error)
        return reply

    def read_raw(self,handle,origin,counts,dtype):
        reply=self.query('readRawChannelDataToClientsBlob',handle,','.join(map(str,origin)),','.join(map(str,counts)))
        header=reply.get('result')
        expected='uInt16' if dtype=='uint16' else 'double'
        if not isinstance(header,dict) or header.get('size')!=counts or header.get('channelDataType')!=expected:
            raise ValueError('Binary slab dimensions/type do not match request')
        data=base64.b64decode(reply['data'],validate=True)
        self.audit[-1].update(binaryBytes=len(data),replySha256=hashlib.sha256(data).hexdigest())
        array=np.frombuffer(data,dtype='<u2' if dtype=='uint16' else '<f8')
        if array.size!=int(np.prod(counts)):raise ValueError('Binary slab byte count does not match request')
        return array

    def close(self):
        if self.process.poll() is None:
            try:
                self.process.stdin.write('{"close":true}\n');self.process.stdin.flush();self.process.wait(timeout=1)
            except (OSError,ValueError,subprocess.TimeoutExpired):
                self.process.kill();self.process.wait(timeout=2)
        self.process.stdin.close();self.process.stdout.close()
        if hasattr(self,'thread'):self.thread.join(timeout=1)


def open_reader(api,handle,base,file_uuid):
    """Connect only for the actual production transport, never test adapters."""
    if type(api) is not ReadOnlyFemtoAPI:return None,'custom API adapter'
    command=helper_command()
    if command is None:return None,'binary helper unavailable'
    try:
        client=BinaryClient(command)
        client.audit=api.audit
    except FemtoAPIBusy:raise
    except TimeoutError:raise
    except (OSError,ValueError,EOFError,TimeoutError):return None,'binary connection unavailable; using JSON'
    try:
        file=client.query('getFileMetadata',handle.split(',')[0])['result']
        current=client.query('getUnitMetadata',handle,'BaseUnitMetadata')['result']
        if not isinstance(file,dict) or file.get('uuid')!=file_uuid or current!=base:
            raise ValueError('Binary endpoint recording identity/state differs from the catalog')
        return client,'binary'
    except FemtoAPIBusy:client.close();raise
    except TimeoutError:client.close();raise
    except (OSError,EOFError,TimeoutError):
        client.close();return None,'binary endpoint busy/unavailable; using JSON'
    except Exception:client.close();raise
