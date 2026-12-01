"""Supervised spleen direction tests, one explicit phase per invocation.

Mandatory: Do not modify ANY existing MES program, code, or installation file.
User approved +/-1 um requests within +/-2 um of accepted positions, using the
already configured illumination. No illumination/settings setters, no retries,
no return after an uncertain/error result. Native profile is pinned server-side.
Private JSON/NPY/MAT reports under runtime are owned by this module.
"""
from pathlib import Path
from importlib.util import spec_from_file_location,module_from_spec
import argparse
import json
import sys
import time

import numpy as np
from scipy.io import loadmat

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'mesc_hacker_femtoapi/src'))


def module(relative,name):
    spec=spec_from_file_location(name,ROOT/relative);m=module_from_spec(spec);spec.loader.exec_module(m);return m


def save_json(path,value):
    path.write_text(json.dumps(value,indent=2,allow_nan=False),encoding='utf-8')


def execute_phase(phase,directory):
    directory=Path(directory).resolve();directory.mkdir(parents=True,exist_ok=True)
    if not directory.is_relative_to(ROOT/'fov_motion'/'runtime'):raise ValueError('Use project runtime only')
    before=json.loads((ROOT/'fov_motion/runtime/preflight_09bcee67ea934e5fb56607ce781af53a.json').read_text())
    origins=before['mes']['snapshot'];stage_origins=before['stageSnapshot']
    client=module('control_v5/controller.py','tissue_mes_controller').MesController(dispatcher_name='mes_match_dispatch.m')
    stage=None;report=dict(phase=phase,scope='spleen_direction_test',maximumDisplacementUm=2)
    path=directory/(phase+'.json')
    if path.exists():raise ValueError('Phase already has a report; do not repeat or overwrite it')
    def persist():save_json(path,report)
    def capture(name,rectangular=False):
        if (directory/(name+'_capture_intent.json')).exists():raise RuntimeError('Capture intent already exists; do not retry')
        save_json(directory/(name+'_capture_intent.json'),dict(intent='capture_once',name=name))
        accepted=client._call('capture_rectangular') if rectangular else client.capture()
        terminal=client.wait(timeout=60)
        result=terminal.get('lastResult',{})
        if not result.get('finished') or result.get('error') or not result.get('imageFile'):
            raise RuntimeError('No exact completed capture: '+str(result))
        image_file=Path(result['imageFile']).resolve()
        if not image_file.is_relative_to(ROOT/'control_v5/runtime'):raise RuntimeError('Unexpected image file')
        mat=loadmat(image_file,simplify_cells=True)
        record=dict(result=result,viewport=mat['viewport'],pixelShape=list(mat['pixels'].shape),
            channelNames=str(mat['channelNames']),imageFile=str(image_file))
        # Keep original numeric pixels and viewport; orientation is reviewed before
        # registration, rather than guessing from equal square dimensions.
        np.save(directory/(name+'.npy'),mat['pixels'],allow_pickle=False)
        record['viewport']={k:(v.tolist() if isinstance(v,np.ndarray) else v) for k,v in record['viewport'].items()}
        save_json(directory/(name+'_result.json'),record)
        report[name]=record;persist();print('Captured',name,record['pixelShape'],record['viewport'],flush=True)
    def stage_check(state):
        for slot,p in state.items():
            origin=stage_origins[str(slot)]
            if p['model']!=origin['model'] or abs(p['position_um']-origin['position_um'])>2.00001:
                raise RuntimeError('Stage identity/envelope mismatch')
    try:
        report['connection']=client.connect();persist()
        if phase=='authorize' or phase.startswith('restore'):
            report['approval']=client._call('authorize_tissue',dict(scope='spleen_direction_test',maxDeltaUm=2,
                objectiveOriginUm=origins['objectiveUm'],aoOriginUm=origins['fastZUm'],restoreOriginalReceipt=phase.startswith('restore')))
        elif phase=='baseline':capture('baseline')
        elif phase.startswith('orientation'):capture(phase,rectangular=True)
        elif phase.startswith(('xy1','xy2')):
            slot=int(phase[2]);stage=module('stage_xy/controller.py','tissue_stage_controller').Controller()
            devices=[d for d in stage.devices() if d['serial']=='TP03852161-698754']
            if len(devices)!=1:raise RuntimeError('Stage identity missing')
            stage.connect(devices[0]);initial=stage.snapshot();stage_check(initial)
            if any(initial[s]['encoder']!=stage_origins[str(s)]['encoder'] for s in initial):
                raise RuntimeError('Stage is not at the accepted baseline; do not recenter bounds')
            steps=[('plus',1.),('return_plus',-1.),('minus',-1.),('return_minus',1.)]
            if phase.endswith('_extended'):
                steps=[('plus_first',1.),('plus',1.),('return_plus_first',-1.),('return_plus',-1.),
                    ('minus_first',-1.),('minus',-1.),('return_minus_first',1.),('return_minus',1.)]
            for label,delta in steps:
                fresh=stage.snapshot();stage_check(fresh)
                target=fresh[slot]['position_um']+delta
                if abs(target-stage_origins[str(slot)]['position_um'])>2:raise RuntimeError('Proposed stage move exceeds tissue limit')
                report[label+'_intent']=dict(slot=slot,deltaUm=delta,before=fresh);persist()
                after=stage.move(slot,delta);stage_check(after);report[label+'_after']=after;persist()
                if label in ('plus','minus'):capture(phase+'_'+label)
            if any(stage.snapshot()[s]['encoder']!=initial[s]['encoder'] for s in initial):raise RuntimeError('Stage did not return to verified original counts')
        elif phase in ('objective','ao'):
            key='objectiveUm' if phase=='objective' else 'fastZUm'
            if abs(client.snapshot[key]-origins[key])>.051:raise RuntimeError('Z axis not at accepted baseline')
            for label,delta in [('plus',1.),('return_plus',-1.),('minus',-1.),('return_minus',1.)]:
                client.status()
                if abs(client.snapshot[key]+delta-origins[key])>2:raise RuntimeError('Proposed focus move exceeds tissue limit')
                report[label+'_intent']=dict(axis=phase,deltaUm=delta,before=client.snapshot);persist()
                client.focus_relative(phase,delta);terminal=client.wait(timeout=30)
                if terminal.get('uncertain'):raise RuntimeError('Focus outcome uncertain')
                report[label+'_after']=client.snapshot.copy();persist()
                if label in ('plus','minus'):capture(phase+'_'+label)
            if abs(client.snapshot[key]-origins[key])>.051:raise RuntimeError('Focus did not return to verified starting display')
        else:raise ValueError('Unknown explicit phase')
        report['status']='completed';persist();print('COMPLETED',phase,'report:',path,flush=True)
    except Exception as exc:
        report['status']='stopped_no_retry_no_return';report['error']=str(exc);persist();raise
    finally:
        if stage is not None:stage.close()
        client.close()


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('phase',choices=['authorize','restore','restore2','baseline','orientation','orientation2','orientation3','xy1','xy2','xy1_extended','xy2_extended','objective','ao']);p.add_argument('directory')
    a=p.parse_args();execute_phase(a.phase,a.directory)
