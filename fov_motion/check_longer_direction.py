"""One supervised longer-distance XY direction/scale check on the mounted tissue.

Mandatory: Do not modify ANY existing MES program, code, or installation file.
The user's 200 um per-axis clearance supersedes the earlier 2 um test envelope.
This test uses only +/-10 um and a separate +5 um validation on each channel,
unchanged illumination and exact native frame results. No home/zero/settings,
retry or return after an uncertain command. All artifacts are private project data.
"""
from pathlib import Path
import json
import sys
import time
import uuid
import numpy as np
from scipy.io import loadmat

ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT));sys.path.insert(0,str(ROOT/'mesc_hacker_femtoapi/src'))
from fov_motion.live_factory import load
from fov_motion.direction_analysis import translation
from fov_motion.native_rig import NativeRig


def main():
    original=json.loads((ROOT/'fov_motion/runtime/match_fov_clearance.json').read_text())
    origins=np.asarray(original['stage_origins_um'],float)
    directory=ROOT/'fov_motion/runtime'/('long_direction_'+uuid.uuid4().hex);directory.mkdir()
    report=dict(operatorAxisLimitUm=200,testTravelUm=10,validationTravelUm=5,noAutomaticRetry=True,frames=[],moves=[])
    mes=None;stage=None;known_idle=False
    def persist():(directory/'report.json').write_text(json.dumps(report,indent=2,allow_nan=False),encoding='utf-8')
    def state():
        s=stage.snapshot()
        for i in (1,2):
            if s[i]['model']!=original['stage_models'][str(i)] or abs(s[i]['position_um']-origins[i-1])>200:
                raise RuntimeError('Stage identity or user-approved cumulative envelope changed')
        return s
    def move_to(slot,target):
        if abs(target-origins[slot-1])>10.001:raise RuntimeError('Direction test target exceeds its smaller ten-micrometer plan')
        for _ in range(20):
            s=state();remaining=target-s[slot]['position_um']
            if abs(remaining)<=original['stage_resolution_um']+1e-5:return
            delta=float(np.clip(remaining,-5,5))
            intent=dict(slot=slot,deltaUm=delta,targetUm=target,before=s);report['moves'].append(intent);persist()
            after=stage.move(slot,delta);state();intent['after']=after;persist()
        raise RuntimeError('Planned finite move did not reach its one-count completion tolerance')
    def capture(label):
        before=mes.status()
        if before.get('pending') or before.get('uncertain') or not before['snapshot']['stopped']:raise RuntimeError('MES not known idle')
        positions=state();mes.capture();reply=mes.wait(timeout=60);result=reply.get('lastResult',{})
        if reply.get('pending') or reply.get('uncertain') or not result.get('finished') or result.get('error'):raise RuntimeError('Capture completion is unknown')
        path=Path(result['imageFile']).resolve()
        if not path.is_relative_to(ROOT/'control_v5/runtime'):raise RuntimeError('Unexpected native image source')
        mat=loadmat(path,simplify_cells=True,mat_dtype=True);vp=mat['viewport']
        if report['frames'] and not NativeRig.same_viewport_geometry(vp,report['frames'][0]['viewport']):raise RuntimeError('Viewport changed during direction check')
        record=dict(label=label,positionsUm=[positions[i]['position_um'] for i in (1,2)],imageFile=str(path),requestId=result['id'],
            zUm=reply['snapshot']['sumUm'],viewport={k:(v.tolist() if isinstance(v,np.ndarray) else v) for k,v in vp.items()})
        report['frames'].append(record);persist();print('CAPTURED',label,record['positionsUm'],flush=True)
        return dict(record,pixels=np.asarray(mat['pixels']).transpose(2,1,0),channels=np.asarray(mat['channelNames']).reshape(-1).tolist())
    try:
        mes=load('control_v5/controller.py','long_direction_mes').MesController(dispatcher_name='mes_live_match_dispatch.m')
        connected=mes.connect();snap=connected['snapshot']
        if not snap['stopped'] or abs(snap['objectiveUm']-(-16975.2))>.051 or abs(snap['fastZUm'])>.051:raise RuntimeError('Focus differs from the reconciled first trial')
        report['nativeApproval']=mes._call('authorize_run',dict(scope='supervised_match_fov',axis='objective',maximumDeltaUm=20,
            maximumStepUm=4,captureBudget=12,objectiveOriginUm=snap['objectiveUm'],aoOriginUm=snap['fastZUm'],
            expiresAtUnix=time.time()+1800,expectedProfileJSON=original['native_profile_json']))
        stage=load('stage_xy/controller.py','long_direction_stage').Controller(travel_limit_um=200)
        devices=[d for d in stage.devices() if d['serial']==original['stage_usb_serial']]
        if len(devices)!=1:raise RuntimeError('Approved Thorlabs identity missing or ambiguous')
        stage.connect(devices[0]);initial=state()
        if any(abs(initial[i]['position_um']-origins[i-1])>.25 for i in (1,2)):raise RuntimeError('Stage origins changed since the accepted trial')
        baseline=capture('baseline');pairs=[];validations=[]
        for slot in (1,2):
            phase_base=baseline if slot==1 else capture('channel2_baseline')
            move_to(slot,float(origins[slot-1]+10));plus=capture(f'channel{slot}_plus10')
            move_to(slot,float(origins[slot-1]-10));minus=capture(f'channel{slot}_minus10')
            move_to(slot,float(origins[slot-1]+5));holdout=capture(f'channel{slot}_holdout5')
            move_to(slot,float(origins[slot-1]));pairs.append((slot,minus,plus));validations.append((phase_base,holdout))
        final=capture('final_baseline');state();known_idle=True
        columns=[];measurements=[]
        for slot,minus,plus in pairs:
            c=plus['channels'].index('UR');pitch=np.array([plus['viewport']['widthUm']/plus['pixels'].shape[2],plus['viewport']['heightUm']/plus['pixels'].shape[1]])
            m=translation(minus['pixels'][c],plus['pixels'][c],max_shift_px=30)
            if m['zncc']<.8:raise RuntimeError('Longer direction pair has insufficient correlation')
            displacement=np.asarray(m['rawArrayShiftAxis0Axis1_px'])[::-1]*pitch
            travel=plus['positionsUm'][slot-1]-minus['positionsUm'][slot-1]
            columns.append(displacement/travel);measurements.append(dict(slot=slot,actualTravelUm=travel,featureShiftUm=displacement.tolist(),zncc=m['zncc']))
        matrix=np.column_stack(columns)
        if np.linalg.cond(matrix)>3:raise RuntimeError('Longer direction transform is ill-conditioned')
        checks=[]
        for before,after in validations:
            c=after['channels'].index('UR');m=translation(before['pixels'][c],after['pixels'][c],max_shift_px=15)
            observed=np.asarray(m['rawArrayShiftAxis0Axis1_px'])[::-1]*pitch
            predicted=matrix@(np.asarray(after['positionsUm'])-before['positionsUm'])
            checks.append(dict(observedUm=observed.tolist(),predictedUm=predicted.tolist(),errorUm=float(np.linalg.norm(observed-predicted)),zncc=m['zncc']))
        error=max(c['errorUm'] for c in checks)
        if error>1 or min(c['zncc'] for c in checks)<.8:raise RuntimeError('Independent five-micrometer check exceeds the one-micrometer target')
        model=dict(imageShiftPerActuatorUm=matrix.tolist(),directionValidated=True,validatedForActuation=False,accuracyValidated=False,
            nativeOrientation='XY',displayPositiveY='up',pairedHeldOutErrorUm=error,stage_usb_serial=original['stage_usb_serial'],stage_models=original['stage_models'],
            longerDirectionCheckPassed=True,directionCheckTravelUm=10,supervisedOperatorAxisLimitUm=200,evidenceDirectory=str(directory),measurements=measurements,holdoutChecks=checks)
        (directory/'calibration.json').write_text(json.dumps(model,indent=2,allow_nan=False),encoding='utf-8')
        report.update(state='completed',model=model,stageFinal=state(),nativeFinal=mes.status()['snapshot']);persist()
        print('COMPLETED',directory,flush=True);print(json.dumps(model,indent=2),flush=True)
    except Exception as exc:
        report.update(state='stopped_no_retry_no_return',error=str(exc));persist();raise
    finally:
        # On an unknown operation retain ownership for operator reconciliation.
        # A process exit releases local handles; native pending identity remains.
        if mes is not None:
            try:
                status=mes.status()
                if not status.get('pending') and not status.get('uncertain') and status['snapshot']['stopped']:mes.detach();mes.close()
            except Exception:pass
        if stage is not None:stage.close()


if __name__=='__main__':main()
