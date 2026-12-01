"""Default-off session notification probe: two metadata commands, no pixels.

Not imported by the viewer. Native acquisition remains operator controlled.
"""
import argparse
from datetime import datetime,timezone
import json
from pathlib import Path
import re
import sys
import time
from uuid import uuid4

ROOT=Path(__file__).resolve().parents[1]


def observe(factory,folder,seconds=60,clock=time.monotonic):
    if not 1<=seconds<=60:raise ValueError('Use 1–60 seconds')
    folder=Path(folder);folder.mkdir(parents=True,exist_ok=False)
    api=None;commands=0;messages=0
    with (folder/'events.jsonl').open('x',encoding='utf-8') as stream:
        def event(kind,**data):
            record=dict(utc=datetime.now(timezone.utc).isoformat(),event=kind,APICommandsSent=commands,**data)
            stream.write(json.dumps(record,allow_nan=False)+'\n');stream.flush()
            print(json.dumps({k:v for k,v in record.items() if k!='payload'}),flush=True)
        event('operator_armed',pixelReads=0)
        try:
            api=factory();api.connect();event('connected')
            commands+=1;event('metadata_request',method='getCurrentSession')
            session=api.query('getCurrentSession')
            if not isinstance(session,str) or not re.fullmatch(r'[0-9]+,[0-9]+',session):raise ValueError('No exact current session')
            commands+=1;event('metadata_request',method='getSessionMetadata',session=session,subscribe=True)
            seed=api.query('getSessionMetadata',session,'subscribe')
            if not isinstance(seed,dict) or not isinstance(seed.get('unitHandles'),list):raise ValueError('Unsupported session subscription reply')
            event('session_subscription_ready',session=session,seedUnits=len(seed['unitHandles']),payload=seed)
            api.ws.settimeout(.2);start=clock()
            while clock()-start<seconds:
                if (folder/'STOP').exists():event('operator_stopped');break
                try:raw=api.ws.recv()
                except Exception as exc:
                    if isinstance(exc,TimeoutError) or type(exc).__name__=='WebSocketTimeoutException':continue
                    raise
                if not isinstance(raw,str) or not raw or len(raw)>65536:raise ValueError('Unexpected or oversized notification')
                data=json.loads(raw)
                for _ in range(2):
                    if not isinstance(data,str):break
                    data=json.loads(data)
                messages+=1
                if messages>100:raise ValueError('Notification budget exceeded')
                event('notification',messageNumber=messages,name=data.get('event') if isinstance(data,dict) else None,payload=data)
        except BaseException as exc:
            event('failed',error=type(exc).__name__+': '+str(exc));raise
        finally:
            if api is not None:api.close()
            event('closed',notifications=messages,pixelReads=0,nativeCalls=0)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run',action='store_true');parser.add_argument('--confirm-disposable-only',action='store_true');parser.add_argument('--confirm-mes-idle',action='store_true')
    args=parser.parse_args()
    if not args.run:
        print(json.dumps(dict(networkEnabled=False,plannedMetadataCommands=2,commandsDuringObservation=0,pixelReads=0,nativeCalls=0,secondsMaximum=60)));return
    if not args.confirm_disposable_only or not args.confirm_mes_idle:parser.error('Explicit disposable/idle confirmations required')
    sys.path.insert(0,str(ROOT/'mesc_hacker_femtoapi/src'))
    from mesc_reader_app.femtoapi_transport import ReadOnlyFemtoAPI
    folder=ROOT/'runtime'/('session_notification_trial_'+uuid4().hex);print(folder,flush=True)
    observe(ReadOnlyFemtoAPI,folder)


if __name__=='__main__':main()
