"""Explicit read-only connection preflight for the supervised tissue session.

Mandatory: Do not modify ANY existing MES program, code, or installation file.
No movement/capture/illumination commands. Uses existing MES and official stage
SDK with the same exclusive owners as the standalone testers. JSON is owned here.
"""
from pathlib import Path
import json
import sys
import uuid
import time
from importlib.util import spec_from_file_location,module_from_spec

ROOT=Path(__file__).resolve().parents[1]


def load(relative,name):
    spec=spec_from_file_location(name,ROOT/relative);m=module_from_spec(spec);spec.loader.exec_module(m);return m


def inspect():
    report=dict(hardwareCommandsSent=False,inspection='connection_and_readback_only',checkedAt=time.time(),connectionsRetained=False)
    mes=None;stage=None
    try:
        mes=load('control_v5/controller.py','match_mes_preflight').MesController(dispatcher_name='mes_live_readout_1217.m')
        reply=mes.inspect_readiness();report['mes']=dict(snapshot=reply.get('snapshot'),pending=reply.get('pending'),uncertain=reply.get('uncertain'))
    except Exception as exc:report['mesError']=str(exc)
    finally:
        if mes is not None:mes.close()
    try:
        stage=load('stage_xy/controller.py','match_stage_preflight').Controller()
        devices=stage.devices();report['stageDevices']=devices
        matching=[d for d in devices if d['serial']=='TP03852161-698754' and d['port']=='COM12']
        if len(matching)!=1:raise RuntimeError('Verified stage identity missing or ambiguous')
        stage.connect(matching[0]);report['stageSnapshot']=stage.snapshot()
    except Exception as exc:report['stageError']=str(exc)
    finally:
        if stage is not None:stage.close()
    try:
        from mesc_reader_app.femtoapi_transport import ReadOnlyFemtoAPI
        api = ReadOnlyFemtoAPI()
        try:
            api.connect().query('getFileList')
        finally:
            api.close()
        report['femtoapiReachable'] = True
    except Exception as exc:
        report['femtoapiError'] = str(exc)
    directory=ROOT/'fov_motion'/'runtime';directory.mkdir(exist_ok=True)
    path=directory/('preflight_'+uuid.uuid4().hex+'.json');path.write_text(json.dumps(report,indent=2),encoding='utf-8')
    print(json.dumps(report,indent=2));print('Report:',path)
    return report


if __name__=='__main__':inspect()
