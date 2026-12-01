"""Default-off bounded metadata-only trial for one explicitly selected session."""
import argparse,json,sys,time
from datetime import datetime,timezone
from pathlib import Path
from uuid import uuid4
import re
ROOT=Path(__file__).resolve().parents[1]


def poll(factory,folder,session='11,0',seconds=60,clock=time.monotonic,pause=time.sleep):
    if not re.fullmatch(r'[0-9]+,[0-9]+',session) or not 1<=seconds<=60:raise ValueError('Invalid trial bounds')
    folder=Path(folder);folder.mkdir(parents=True,exist_ok=False);api=None;commands=0;previous=None
    with (folder/'events.jsonl').open('x',encoding='utf-8') as stream:
        def event(kind,**details):
            value=dict(utc=datetime.now(timezone.utc).isoformat(),event=kind,APICommandsSent=commands,**details)
            stream.write(json.dumps(value)+'\n');stream.flush();print(json.dumps(value),flush=True)
        try:
            api=factory();api.connect();api.ws.settimeout(2)
            start=clock();deadline=start
            while clock()-start<seconds and commands<30:
                if (folder/'STOP').exists():event('operator_stopped');break
                if clock()<deadline:pause(min(.1,deadline-clock()));continue
                tick=clock();commands+=1
                metadata=api.query('getSessionMetadata',session)
                elapsed=clock()-tick
                if elapsed>.25:raise TimeoutError(f'Metadata reply took {elapsed:.3f}s; stop instead of polling again')
                if not isinstance(metadata,dict) or not isinstance(metadata.get('unitHandles'),list) or len(metadata['unitHandles'])>2048:raise ValueError('Unsupported or oversized session metadata')
                identity=metadata.get('uuid')
                if not identity:raise ValueError('Missing session UUID')
                state=(identity,metadata['unitHandles'])
                if previous is not None and previous[0]!=identity:raise ValueError('Session identity changed')
                changed=state!=previous
                event('metadata_reply',seconds=elapsed,session=session,unitCount=len(state[1]),changed=changed,
                      unitHandles=state[1] if changed else None)
                previous=state;deadline=clock()+2
        except BaseException as exc:event('failed',error=type(exc).__name__+': '+str(exc));raise
        finally:
            if api is not None:api.close()
            event('closed',pixelReads=0,nativeCalls=0)


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--run',action='store_true');p.add_argument('--session',default='11,0')
    p.add_argument('--confirm-disposable-only',action='store_true');p.add_argument('--confirm-mes-idle',action='store_true');a=p.parse_args()
    if not a.run:
        print(json.dumps(dict(networkEnabled=False,maxCommands=30,method='getSessionMetadata',session=a.session,intervalSeconds=2,slowReplyStopsSeconds=.25,pixelReads=0,nativeCalls=0)));return
    if not a.confirm_disposable_only or not a.confirm_mes_idle:p.error('Explicit confirmations required')
    sys.path.insert(0,str(ROOT/'mesc_hacker_femtoapi/src'))
    from mesc_reader_app.femtoapi_transport import ReadOnlyFemtoAPI
    folder=ROOT/'runtime'/('targeted_poll_trial_'+uuid4().hex);print(folder,flush=True);poll(ReadOnlyFemtoAPI,folder,a.session)


if __name__=='__main__':main()
