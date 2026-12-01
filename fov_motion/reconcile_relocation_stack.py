"""Analyze exact already completed frames after a missing STATUS reply.

Mandatory: Do not modify ANY existing MES program, code, or installation file.
Default is offline only. --finalize permits one explicitly logged new focus and
verification capture after exact completion/readiness reconciliation. It never
resends the failed status/start/capture, resumes the old loop or restores its grant.
Private reconciliation reports and immutable finalization intent belong here.
"""
from pathlib import Path
import argparse
import json
import sys
import time
import uuid
import numpy as np
from scipy.io import loadmat

ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT));sys.path.insert(0,str(ROOT/'mesc_hacker_femtoapi/src'))
from fov_motion.native_reference import read_reference
from fov_motion.native_rig import NativeRig
from fov_motion.live_factory import load,CLEARANCE
from mesc_reader_app.registration import register_plane_volume
from fov_motion.direction_analysis import translation


def reconcile(run_path,client_path,finalize=False):
    run=Path(run_path).resolve();client=Path(client_path).resolve()
    if not run.is_relative_to(ROOT/'fov_motion/runtime') or not client.is_relative_to(ROOT/'control_v5/runtime'):raise ValueError('Only private owned evidence may be reconciled')
    events=[json.loads(l) for l in (run/'events.jsonl').read_text().splitlines()]
    search=[e for e in events if e['action']=='acquiring_stack'][-1]
    completed={};requests={};final=None
    for p in sorted(client.glob('*/reply.json'),key=lambda p:p.stat().st_mtime):
        reply=json.loads(p.read_text());r=reply.get('lastResult') or {}
        if isinstance(r,dict) and r.get('finished') is True and r.get('stopReason')=='Finished':completed[r['id']]=r;final=reply
    for p in client.glob('*/request.json'):
        request=json.loads(p.read_text())
        if request['command']=='capture' and request['createdAt']>=search['time']:requests[request['id']]=request
    records=[r for key,r in sorted(completed.items(),key=lambda item:requests.get(item[0],{}).get('createdAt',0)) if key in requests]
    if len(records)<3 or final.get('pending') or final.get('uncertain') or not final['snapshot']['stopped']:raise RuntimeError('Exact completed stack/native idle state is not established')
    frames=[];z=[];view=None
    for r in records:
        p=Path(r['imageFile']).resolve()
        if p.parent.name!='operation_'+r['id'] or not p.is_relative_to(ROOT/'control_v5/runtime'):raise RuntimeError('Completed image identity mismatch')
        mat=loadmat(p,simplify_cells=True,mat_dtype=True)
        if view is not None and not NativeRig.same_viewport_geometry(mat['viewport'],view):raise RuntimeError('Completed frame geometry changed')
        view=mat['viewport'];frames.append(np.asarray(mat['pixels']).transpose(2,1,0));z.append(r['after']['sumUm'])
    c=json.loads(CLEARANCE.read_text());reference=read_reference(c['reference_record_file'],c['reference'].split(':')[1])
    channels=np.asarray(mat['channelNames']).reshape(-1).tolist();indices=[channels.index(n) for n in c['alignment_channels']]
    ref_indices=[reference['channels'].index(n) for n in c['alignment_channels']]
    stack=np.stack(frames,axis=1);pitch=[view['widthUm']/view['pixelNumberX'],view['heightUm']/view['pixelNumberY']]
    profile=register_plane_volume(reference['pixels'][ref_indices],stack[indices],pitch,z,max_shift_px=[80,80])
    evidence=dict(status='offline_reconciled_completed_frames',failedCommand='status',actionResent=False,completedFrames=len(records),
        requestIds=[r['id'] for r in records],capturedZ_um=z,profile=profile,nativeKnownIdle=final['snapshot'],sourceClient=str(client))
    (run/'readonly_reconciliation.json').write_text(json.dumps(evidence,indent=2,allow_nan=False),encoding='utf-8')
    print(json.dumps(evidence,indent=2),flush=True)
    if not finalize:return
    if profile['qualityFlags'] or max(abs(v) for v in profile['referenceCenterOffsetXY_um'])>c['tolerance_um']:
        raise RuntimeError('Reconciled images do not support one-micrometer finalization; no command sent')
    if time.time()>c['expires_at']:raise RuntimeError('Current supervised clearance expired')
    target=round(profile['matchedZ_um'],1)
    with (run/'finalization_intent.json').open('x',encoding='utf-8') as f:json.dump(dict(targetZUm=target,correctionXYUm=profile['referenceCenterOffsetXY_um'],action='new bounded sub-tolerance XY correction, matched-focus and fresh capture only',noReplay=True),f)
    mes=None;stage=None;verdict=None;released=False
    try:
        mes=load('control_v5/controller.py','finalize_mes').MesController(dispatcher_name='mes_live_match_dispatch.m');snap=mes.connect()['snapshot']
        if not snap['stopped'] or abs(snap['objectiveUm']-final['snapshot']['objectiveUm'])>.051 or abs(snap['fastZUm']-final['snapshot']['fastZUm'])>.051:raise RuntimeError('Focus changed since exact read-only reconciliation')
        mes._call('authorize_run',dict(scope='supervised_match_fov',axis='objective',maximumDeltaUm=20,maximumStepUm=4,captureBudget=1,
            objectiveOriginUm=snap['objectiveUm'],aoOriginUm=snap['fastZUm'],expiresAtUnix=time.time()+1800,expectedProfileJSON=c['native_profile_json']))
        stage=load('stage_xy/controller.py','finalize_stage').Controller(travel_limit_um=200)
        devices=[d for d in stage.devices() if d['serial']==c['stage_usb_serial']]
        if len(devices)!=1:raise RuntimeError('Approved stage identity is absent/ambiguous')
        stage.connect(devices[0]);state=stage.snapshot()
        baseline=json.loads((Path(c['relocation_preparation'])/'baseline_reference_record.json').read_text())
        if any(state[i]['model']!=c['stage_models'][str(i)] or abs(state[i]['position_um']-baseline['positionsUm'][i-1])>1 for i in (1,2)):
            raise RuntimeError('Stage is not at the verified returned pose')
        model=json.loads(Path(c['calibration_file']).read_text());scope=dict(c,sum_z_origin_um=snap['sumUm'],objective_origin_um=snap['objectiveUm'],ao_origin_um=snap['fastZUm'],remaining_captures=1,profile_pinned=True)
        rig=NativeRig(mes,stage,model,'XY',scope);rig.expected_viewport=view
        rig.move_xy_image_delta_once(*profile['referenceCenterOffsetXY_um'])
        rig.focus_to_once(target);fresh=rig.capture_frame()
        measurements=[translation(reference['pixels'][a],fresh['pixels'][b]) for a,b in zip(ref_indices,indices)]
        residual=np.mean([np.asarray(m['rawArrayShiftAxis0Axis1_px'])[::-1]*pitch for m in measurements],axis=0)
        valid=max(abs(residual))<=c['tolerance_um'] and abs(fresh['z_um']-target)<=.051 and min(m['zncc'] for m in measurements)>.8
        verdict=dict(state='matched' if valid else 'verification_failed',completionMode='supervised_reconciliation_after_missing_status_reply',
            uninterruptedAutomationPassed=False,referenceHandle=c['reference'],inputManifest=c['reference_record_file'],profile=profile,
            finalResidualXY_um=residual.tolist(),finalMatchedZ_um=target,nativeFocusFinal=mes.status()['snapshot'],
            rawStageFinalPositionUm={str(i):p['position_um'] for i,p in stage.snapshot().items()},freshCapture=fresh['result'],
            independentPhysicalAccuracyVerified=False,unattendedOperationValidated=False)
    finally:
        if mes is not None:
            try:
                state=mes.status()
                if not state.get('pending') and not state.get('uncertain') and state['snapshot']['stopped']:mes.detach();mes.close();released=True
            except Exception:pass
        if stage is not None:stage.close()
        if verdict is not None:
            verdict['requiresHardwareReconciliation']=not released
            (run/'supervised_finalization.json').write_text(json.dumps(verdict,indent=2,allow_nan=False),encoding='utf-8')
            print('FINALIZED',json.dumps(verdict),flush=True)


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('run');p.add_argument('client');p.add_argument('--finalize',action='store_true');a=p.parse_args();reconcile(a.run,a.client,a.finalize)
