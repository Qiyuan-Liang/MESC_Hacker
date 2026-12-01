"""Explicitly prepare the user's controlled displacement-and-return experiment.

Mandatory: Do not modify ANY existing MES program, code, or installation file.
Requires a reconciled idle live Match FOV report. Captures a NEW reference,
moves both stage channels +5 um and Objective +4 um, then records a finite new
Match FOV receipt under the user's current 200 um motion authorization. It never
starts the relocation loop, changes illumination, retries or automatically returns.
All intent/image/reference/clearance files are private project-owned artifacts.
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
from fov_motion.live_factory import load,CLEARANCE
from fov_motion.native_rig import NativeRig
from fov_motion.direction_analysis import translation


def prepare(completed_run):
    previous=Path(completed_run).resolve()
    if not previous.is_relative_to(ROOT/'fov_motion/runtime'):raise ValueError('Use a private native run report')
    report_file=previous/'result.json'
    if not report_file.is_file():report_file=previous/'supervised_finalization.json'
    result=json.loads(report_file.read_text())
    if result['state'] not in ('matched','stopped_no_peak','z_matched_xy_limit') or result.get('requiresHardwareReconciliation') or not result.get('nativeFocusFinal',{}).get('stopped'):
        raise ValueError('Do not displace unresolved or non-idle hardware')
    c=json.loads(CLEARANCE.read_text())
    if c.get('operator_axis_limit_um')!=200:raise ValueError('Current broader operator clearance is missing')
    if time.time()>c['expires_at']:raise ValueError('Current setup clearance expired; no displacement')
    directory=ROOT/'fov_motion/runtime'/('relocation_'+uuid.uuid4().hex);directory.mkdir()
    report=dict(referenceRun=str(previous),referenceRunState=result['state'],newReferenceBasis='Fresh current FOV; no claim that the previous reference was aligned',operatorAxisLimitUm=200,stageRequestUm=[5,5],objectiveRequestUm=4,frames=[],moves=[])
    def persist():(directory/'preparation.json').write_text(json.dumps(report,indent=2,allow_nan=False),encoding='utf-8')
    mes=None;stage=None
    def snapshot():
        state=stage.snapshot()
        for i in (1,2):
            if state[i]['model']!=c['stage_models'][str(i)] or abs(state[i]['position_um']-c['stage_origins_um'][i-1])>200:
                raise RuntimeError('Stage identity or original 200 um envelope changed')
        return state
    def capture(label):
        state=snapshot();mes.capture();reply=mes.wait(timeout=60);r=reply.get('lastResult',{})
        if reply.get('pending') or reply.get('uncertain') or not r.get('finished') or r.get('error'):raise RuntimeError('No exact completed native capture')
        path=Path(r['imageFile']).resolve()
        if not path.is_relative_to(ROOT/'control_v5/runtime') or path.parent.name!='operation_'+r['id']:raise RuntimeError('Wrong native capture identity')
        mat=loadmat(path,simplify_cells=True,mat_dtype=True)
        record=dict(result=r,imageFile=str(path),positionsUm=[state[i]['position_um'] for i in (1,2)],zUm=reply['snapshot']['sumUm'])
        (directory/(label+'_reference_record.json')).write_text(json.dumps(record,indent=2),encoding='utf-8')
        report['frames'].append(dict(label=label,**record));persist();print('CAPTURED',label,record['positionsUm'],record['zUm'],flush=True)
        return dict(record,pixels=np.asarray(mat['pixels']).transpose(2,1,0),viewport=mat['viewport'],channels=np.asarray(mat['channelNames']).reshape(-1).tolist())
    try:
        mes=load('control_v5/controller.py','relocation_mes').MesController(dispatcher_name='mes_live_match_dispatch.m')
        snap=mes.connect()['snapshot'];expected=result['nativeFocusFinal']
        if not snap['stopped'] or abs(snap['objectiveUm']-expected['objectiveUm'])>.051 or abs(snap['fastZUm']-expected['fastZUm'])>.051:raise RuntimeError('Native focus differs from the reconciled aligned plane')
        report['nativeApproval']=mes._call('authorize_run',dict(scope='supervised_match_fov',axis='objective',maximumDeltaUm=20,
            maximumStepUm=4,captureBudget=2,objectiveOriginUm=snap['objectiveUm'],aoOriginUm=snap['fastZUm'],expiresAtUnix=time.time()+1800,
            globalObjectiveOriginUm=c.get('objective_global_origin_um',-16966.5),globalAOOriginUm=c.get('ao_global_origin_um',0),
            expectedProfileJSON=c['native_profile_json']))
        stage=load('stage_xy/controller.py','relocation_stage').Controller(travel_limit_um=200)
        devices=[d for d in stage.devices() if d['serial']==c['stage_usb_serial']]
        if len(devices)!=1:raise RuntimeError('Approved Thorlabs identity missing or ambiguous')
        stage.connect(devices[0]);initial=snapshot()
        if any(abs(initial[i]['position_um']-result['rawStageFinalPositionUm'][str(i)])>.25 for i in (1,2)):raise RuntimeError('Stage moved since the matched run')
        reference=capture('baseline')
        for slot in (1,2):
            state=snapshot()
            if abs(state[slot]['position_um']+5-c['stage_origins_um'][slot-1])>200-c['stage_resolution_um']:raise RuntimeError('Displacement would leave the approved global envelope')
            report['moves'].append(dict(slot=slot,deltaUm=5,before=state));persist()
            report['moves'][-1]['after']=stage.move(slot,5);snapshot();persist()
        if abs(snap['objectiveUm']+4-(-16966.5))>200:raise RuntimeError('Objective displacement would leave the original global envelope')
        report['objectiveBefore']=mes.status()['snapshot'];persist();mes.focus_relative('objective',4);terminal=mes.wait(timeout=30)
        if terminal.get('pending') or terminal.get('uncertain'):raise RuntimeError('Objective displacement outcome uncertain')
        displaced=capture('displaced')
        if not NativeRig.same_viewport_geometry(reference['viewport'],displaced['viewport']):raise RuntimeError('Scan viewport changed during the deliberate displacement')
        channel=reference['channels'].index('UR');m=translation(reference['pixels'][channel],displaced['pixels'][channel],max_shift_px=15)
        pitch=np.array([reference['viewport']['widthUm']/reference['pixels'].shape[2],reference['viewport']['heightUm']/reference['pixels'].shape[1]])
        observed=np.asarray(m['rawArrayShiftAxis0Axis1_px'])[::-1]*pitch
        model=json.loads(Path(c['calibration_file']).read_text());actual=np.asarray(displaced['positionsUm'])-reference['positionsUm']
        predicted=np.asarray(model['imageShiftPerActuatorUm'])@actual
        error=float(np.linalg.norm(observed-predicted))
        report['displacementCheck']=dict(observedFeatureShiftUm=observed.tolist(),predictedFeatureShiftUm=predicted.tolist(),errorUm=error,zncc=m['zncc'],actualStageDeltaUm=actual.tolist(),actualZDeltaUm=displaced['zUm']-reference['zUm'])
        if m['zncc']<.7 or error>2:raise RuntimeError('Deliberate displacement did not agree with the accepted direction model')
        final=snapshot();native=mes.status()['snapshot'];report.update(state='ready_for_relocation',stageFinal=final,nativeFinal=native);persist()
        receipt=dict(c,id=uuid.uuid4().hex,approved=True,expires_at=time.time()+1800,
            reference='capture:'+reference['result']['id'],reference_record_file=str(directory/'baseline_reference_record.json'),
            stage_start_um=[final[i]['position_um'] for i in (1,2)],objective_origin_um=native['objectiveUm'],ao_origin_um=native['fastZUm'],
            objective_global_origin_um=c.get('objective_global_origin_um',-16966.5),ao_global_origin_um=c.get('ao_global_origin_um',0),
            note='User explicitly requested a deliberate stage displacement followed by image-based relocation, under the current 200 um per-axis scope. New exact baseline reference; +5 um requests on each stage channel and +4 um objective confirmed; finite max61-frame/five-iteration return trial, unchanged profile.',
            relocation_preparation=str(directory))
        CLEARANCE.write_text(json.dumps(receipt,indent=2,allow_nan=False),encoding='utf-8')
        print('READY',directory,flush=True);print(json.dumps(report['displacementCheck'],indent=2),flush=True)
    except Exception as exc:
        report.update(state='stopped_no_retry_no_return',error=str(exc));persist();raise
    finally:
        if mes is not None:
            try:
                state=mes.status()
                if not state.get('pending') and not state.get('uncertain') and state['snapshot']['stopped']:mes.detach();mes.close()
            except Exception:pass
        if stage is not None:stage.close()


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('completed_run');prepare(parser.parse_args().completed_run)
