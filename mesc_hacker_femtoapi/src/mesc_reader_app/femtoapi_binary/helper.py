"""Isolated Qt5/Python 3.10 binary data reader. No microscope control API.

Protocol: one bounded JSON request/reply per line. Called only as a child process;
never import Qt5 into the Qt6 viewer. All dependencies remain project-local.
"""
import base64
import json
import math
import os
from pathlib import Path
import re
import sys


def validate_request(request):
    method=request.get('method');args=request.get('args')
    if method not in ('getFileMetadata','getUnitMetadata','readRawChannelDataToClientsBlob'):
        raise ValueError('Unsupported read-only method')
    if not isinstance(args,list) or not all(isinstance(a,str) for a in args):raise ValueError('String arguments required')
    def handle(value,rank):
        if not re.fullmatch(r'[0-9]+(?:,[0-9]+){'+str(rank-1)+'}',value):raise ValueError('Invalid handle')
    if method=='getFileMetadata':
        if len(args)!=1:raise ValueError('File argument required')
        handle(args[0],1)
    elif method=='getUnitMetadata':
        if len(args)!=2 or args[1]!='BaseUnitMetadata':raise ValueError('Only base identity metadata is supported')
        handle(args[0],3)
    else:
        if len(args)!=3:raise ValueError('Raw slab arguments required')
        handle(args[0],4)
        if not all(re.fullmatch(r'[0-9]+(?:,[0-9]+){1,2}',a) for a in args[1:]):raise ValueError('Invalid slab dimensions')
        origin=list(map(int,args[1].split(',')));counts=list(map(int,args[2].split(',')))
        if len(origin)!=len(counts) or min(counts)<1 or math.prod(counts)>1_000_000:raise ValueError('Slab exceeds bounded size')
    return method,args


def main():
    # Keep every DLL search change inside this project-owned child process.
    import PySide2
    from PySide2.QtCore import QCoreApplication
    import femtoapi
    qt_path=os.add_dll_directory(str(Path(PySide2.__file__).parent))
    api_path=os.add_dll_directory(str(Path(femtoapi.__file__).parent))
    from femtoapi import PyFemtoAPI
    app=QCoreApplication([])
    if '--self-test' in sys.argv:
        print(json.dumps(dict(passed=True,readOnly=True,connected=False,qt=PySide2.__version__)),flush=True)
        return
    client=PyFemtoAPI.APIWebSocketClient('ws://127.0.0.1:8888')
    try:
        if not client.connectToServer():raise ConnectionError('Binary endpoint unavailable')
        # Official Atlas wrapper documents this as a placeholder handshake,
        # without real credentials. Local validation requires password syntax.
        login=client.login('MESCReader','ReadOnly1!')
        if login.getResultCode()>0:raise ConnectionError(login.getErrorText())
        print(json.dumps(dict(ready=True)),flush=True)
        for line in sys.stdin:
            parser=None
            try:
                if len(line)>4096:raise ValueError('Oversized request')
                request=json.loads(line)
                if request=={'close':True}:break
                method,args=validate_request(request)
                # The SDK owns a Qt socket. Drain its completion notifications
                # after stdin waits, before sending the next finite read.
                app.processEvents()
                parser=client.sendJSCommand('FemtoAPIFile.'+method+'('+','.join(json.dumps(a) for a in args)+')')
                if parser.getResultCode()>0:raise ValueError(parser.getErrorText())
                result=parser.getJSEngineResult()
                for _ in range(2):
                    if not isinstance(result,str):break
                    try:result=json.loads(result)
                    except ValueError:break
                data=b''.join(bytes(part) for part in parser.getPartList())
                if len(data)>8_000_000:raise ValueError('Oversized binary reply')
                print(json.dumps(dict(ok=True,result=result,data=base64.b64encode(data).decode('ascii'))),flush=True)
            except Exception as exc:
                print(json.dumps(dict(ok=False,error=str(exc))),flush=True)
            finally:
                # SDK keeps its request busy until the previous reply parser is
                # released (the official wrapper releases it on function return).
                parser=None
    except Exception as exc:
        print(json.dumps(dict(ready=False,error=str(exc))),flush=True)
    finally:client.close()


if __name__=='__main__':main()
