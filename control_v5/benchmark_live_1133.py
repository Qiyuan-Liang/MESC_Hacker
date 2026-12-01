"""Explicit supervised three-plane timing test of the production Z sampler.

Mandatory: Do not modify ANY existing MES program, code, or installation file.
Requires fresh operator permission. No XY driver/movement, settings change,
task copy, recording, retry, or return after an unknown response. The XY
adapter is explicitly virtual for this Z-only timing test, not a calibration.
"""
from __future__ import annotations
import argparse
import json
from pathlib import Path
import sys
import time
import uuid

import numpy as np
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/'mesc_hacker_femtoapi/src')]
from control_v5.controller import MesController
from fov_motion.native_rig import NativeRig
from fov_motion.live_factory import release_live_owner


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('axis',choices=['objective','ao'])
    p.add_argument('--dispatcher',choices=['1133','1134'],default='1133');args=p.parse_args()
    folder=ROOT/'control_v5/runtime'/('benchmark_live_'+args.dispatcher+'_'+args.axis+'_'+uuid.uuid4().hex);folder.mkdir()
    mes=MesController(dispatcher_name='mes_live_readout_'+args.dispatcher+'.m')
    report=dict(axis=args.axis,xyDriverOpened=False,samples=[],released=False)
    def save():
        (folder/'result.json').write_text(json.dumps(report,indent=2,allow_nan=False),encoding='utf-8')
    try:
        reply=mes.connect();s=reply['snapshot'];report['before']=s
        if not s['stopped'] or reply.get('pending') or reply.get('uncertain'):raise RuntimeError('Require stopped/reconciled MES')
        profile=mes._call('inspect_profile')['profileJSON']
        mes._call('authorize_run',dict(scope='supervised_match_fov',axis=args.axis,maximumDeltaUm=2,maximumStepUm=1,
            captureBudget=4,maximumExternalRestarts=0,objectiveOriginUm=s['objectiveUm'],aoOriginUm=s['fastZUm'],
            globalObjectiveOriginUm=s['objectiveUm'],globalAOOriginUm=s['fastZUm'],expiresAtUnix=time.time()+300,expectedProfileJSON=profile))
        class NoXY:
            def snapshot(self):return {i:dict(position_um=0,status=0x100) for i in (1,2)}
            def move(self,*a):raise AssertionError('No XY actuation is permitted')
        scope=dict(stage_origins_um=[0,0],stage_limits_um=[0,0],sum_z_origin_um=s['sumUm'],z_limit_um=2,
            approved=True,expires_at=time.time()+290,profile_pinned=True,remaining_captures=4,max_z_step_um=1,
            max_xy_step_um=0,stage_resolution_um=.212,stack_acquisition='native_live',require_ao2p=True,
            objective_origin_um=s['objectiveUm'],ao_origin_um=s['fastZUm'])
        # Identity is virtual XY only; NativeRig's actual Z method is tested.
        rig=NativeRig(mes,NoXY(),dict(imageShiftPerActuatorUm=[[1,0],[0,1]],validatedForActuation=True),'XY',scope,z_axis=args.axis)
        mes.start_live();frame=rig.capture_frame()
        report['baseline']=dict(shape=list(frame['pixels'].shape),zUm=frame['z_um'])
        origin=s['sumUm'];last=None
        for offset in (-1.,0.,1.):
            start=time.perf_counter()
            mode=mes.snapshot['hardwareMode']
            if mode['frameSeconds']*(mode['displayAverage']+1)<=mes.combined_live_wait_limit_seconds:frame=rig.capture_frame(origin+offset)
            else:
                rig.focus_to_once(origin+offset);frame=rig.capture_frame()
            ended=time.perf_counter()
            z=float(np.asarray(frame['viewport']['translationUm']).reshape(3)[2])
            if abs(z-frame['model_z_um'])>.151:raise RuntimeError('Precise image/model Z mismatch')
            item=dict(offsetUm=offset,objectiveUm=mes.snapshot['objectiveUm'],fastZUm=mes.snapshot['fastZUm'],imageZUm=z,
                modelSumUm=frame['model_z_um'],coordinateProof=frame['result'].get('coordinateProof'),
                shape=list(frame['pixels'].shape),planeCycleSeconds=ended-start,
                sampleIntervalSeconds=None if last is None else ended-last,timing=mes.snapshot['hardwareMode'],
                nativeTiming=rig.capture_history[-1].get('timing'))
            report['samples'].append(item);save();print(json.dumps(item),flush=True);last=ended
        rig.focus_to_once(origin) # Planned verified return after successful samples.
        report['returnedPose']=mes.snapshot
        report['status']='passed'
    except Exception as exc:
        report.update(status='stopped_error_no_retry',error=str(exc));raise
    finally:
        try:
            if mes.token:
                status=release_live_owner(mes)
                if status is not None:
                    report['after']=status;mes.close();report['released']=True
        except Exception as exc:report['cleanupError']=str(exc)
        save();print('Report:',str(folder/'result.json'),flush=True)


if __name__=='__main__':main()
