"""Default-off isolated Qt5 SDK observer. One metadata subscription, no pixels."""
import argparse,json,os,re,sys
from datetime import datetime,timezone
from pathlib import Path
from uuid import uuid4

ROOT=Path(__file__).resolve().parents[1]


def decode_event(raw):
    if not isinstance(raw,str) or len(raw)>65536:raise ValueError('Oversized or non-text SDK event')
    value=json.loads(raw)
    for _ in range(2):
        if not isinstance(value,str):break
        value=json.loads(value)
    if not isinstance(value,dict):raise ValueError('SDK event is not an object')
    return value


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--run',action='store_true');parser.add_argument('--session',default='11,0')
    parser.add_argument('--confirm-disposable-only',action='store_true');parser.add_argument('--confirm-mes-idle',action='store_true');args=parser.parse_args()
    if not args.run:
        print(json.dumps(dict(networkEnabled=False,plannedMetadataCommands=1,SDKLoginHandshakes=1,notificationsVia='femtoAPISignal(QString)',pixelReads=0,nativeCalls=0,secondsMaximum=60)));return
    if not args.confirm_disposable_only or not args.confirm_mes_idle:parser.error('Explicit disposable/idle confirmation required')
    if not re.fullmatch(r'[0-9]+,[0-9]+',args.session):parser.error('Exact file,session required')
    # All Qt5/native-SDK imports and DLL search changes remain in this child.
    import PySide2,femtoapi
    from PySide2.QtCore import QCoreApplication,QTimer
    qt_dll=os.add_dll_directory(str(Path(PySide2.__file__).parent));api_dll=os.add_dll_directory(str(Path(femtoapi.__file__).parent))
    from femtoapi import PyFemtoAPI
    folder=ROOT/'runtime'/('sdk_notification_trial_'+uuid4().hex);folder.mkdir();print(folder,flush=True)
    app=QCoreApplication([]);client=PyFemtoAPI.APIWebSocketClient('ws://127.0.0.1:8888')
    commands=0;notifications=0;failed=[]
    with (folder/'events.jsonl').open('x',encoding='utf-8') as stream:
        def event(kind,**details):
            value=dict(utc=datetime.now(timezone.utc).isoformat(),event=kind,APICommandsSent=commands,**details)
            stream.write(json.dumps(value,allow_nan=False)+'\n');stream.flush();print(json.dumps({k:v for k,v in value.items() if k!='payload'}),flush=True)
        def received(raw):
            nonlocal notifications
            try:
                value=decode_event(raw);notifications+=1
                if notifications>100:raise ValueError('SDK event budget exceeded')
                event('notification',messageNumber=notifications,name=value.get('event'),payload=value)
            except Exception as exc:
                failed.append(str(exc));event('notification_failed',error=str(exc));app.quit()
        client.femtoAPISignal.connect(received)
        try:
            event('operator_armed',pixelReads=0)
            if not client.connectToServer():raise ConnectionError('SDK connection failed')
            login=client.login('MESCReader','ReadOnly1!')
            if login.getResultCode()>0:raise ConnectionError(login.getErrorText())
            login=None;app.processEvents()
            commands+=1;event('metadata_subscription',session=args.session)
            reply=client.sendJSCommand('FemtoAPIFile.getSessionMetadata('+json.dumps(args.session)+',"subscribe")')
            if reply.getResultCode()>0:raise ValueError(reply.getErrorText())
            seed=decode_event(reply.getJSEngineResult())
            if not isinstance(seed.get('unitHandles'),list):raise ValueError('Unsupported SDK session reply')
            reply=None;event('sdk_subscription_ready',seedUnits=len(seed['unitHandles']),payload=seed)
            stop=QTimer();stop.setInterval(100)
            stop.timeout.connect(lambda:app.quit() if (folder/'STOP').exists() else None);stop.start()
            QTimer.singleShot(60000,app.quit);app.exec_()
            if failed:raise ValueError(failed[-1])
        except BaseException as exc:
            event('failed',error=type(exc).__name__+': '+str(exc));raise
        finally:
            client.close();event('closed',notifications=notifications,pixelReads=0,nativeCalls=0)


if __name__=='__main__':main()
