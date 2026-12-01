"""Separate connection-only diagnostic. Default is a no-network description.

Not imported by MESC Hacker. --run requires explicit operator confirmations.
It never sends a FemtoAPI command, subscribes, reads pixels or controls MES.
"""
from datetime import datetime,timezone
import argparse
import json
from pathlib import Path
import sys
import time
from uuid import uuid4

ROOT=Path(__file__).resolve().parents[1]


def plan():
    return dict(stage='connection-only',networkEnabledByDefault=False,
        durationSecondsMaximum=60,APICommands=0,pixelReads=0,nativeCalls=0,
        handshake='existing localhost text WebSocket endpoint only',
        prerequisites=['valuable recordings saved and closed','separate disposable test file',
                       'MES idle and responsive','MESC Hacker and other test clients closed'],
        stopConditions=['any native warning','start or Save delay/error','connection failure'],
        stopMethod='create STOP in the trial folder or interrupt this script; no native cancel/reset is sent')


def run_trial(factory,folder,duration=30,clock=time.monotonic,pause=time.sleep):
    if not 1<=duration<=60:raise ValueError('Duration must be between 1 and 60 seconds')
    folder=Path(folder);folder.mkdir(parents=True,exist_ok=False)
    api=None
    with (folder/'events.jsonl').open('x',encoding='utf-8') as stream:
        def event(kind,**details):
            value=dict(utc=datetime.now(timezone.utc).isoformat(),event=kind,APICommandsSent=0,**details)
            stream.write(json.dumps(value)+'\n');stream.flush()
            print(json.dumps(value),flush=True)
        event('operator_armed',durationSeconds=duration)
        try:
            api=factory();api.connect();event('idle_connection_opened')
            start=clock()
            while clock()-start<duration:
                if (folder/'STOP').exists():event('operator_stopped');break
                pause(min(.1,max(0,duration-(clock()-start))))
        except BaseException as exc:
            event('connection_trial_failed',error=type(exc).__name__+': '+str(exc))
            raise
        finally:
            if api is not None:api.close()
            event('connection_closed',nativeStateReconciled=False)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run',action='store_true')
    parser.add_argument('--confirm-disposable-only',action='store_true')
    parser.add_argument('--confirm-mes-idle',action='store_true')
    parser.add_argument('--seconds',type=float,default=30)
    args=parser.parse_args()
    if not args.run:
        print(json.dumps(plan(),indent=2));return
    if not args.confirm_disposable_only or not args.confirm_mes_idle:
        parser.error('Both explicit operator confirmations are required; no connection was opened')
    sys.path.insert(0,str(ROOT/'mesc_hacker_femtoapi/src'))
    from mesc_reader_app.femtoapi_transport import ReadOnlyFemtoAPI
    folder=ROOT/'runtime'/('idle_connection_trial_'+uuid4().hex)
    print(str(folder),flush=True)
    run_trial(ReadOnlyFemtoAPI,folder,args.seconds)


if __name__=='__main__':main()
