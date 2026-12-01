"""Explicit user-approved three-plane Z-stack test; no XY/illumination setters.
Mandatory: Do not modify ANY existing MES program, code, or installation file.
No retries, return moves, latest-unit lookup, or second MATLAB process.
"""
import argparse,json,sys,time,uuid
from pathlib import Path
import numpy as np
root=Path(__file__).resolve().parents[1];sys.path[:0]=[str(root),str(root/'mesc_hacker_femtoapi/src')]
from control_v5.controller import MesController
from fov_motion.native_rig import NativeRig
from fov_motion.mode_check import require_ao2p

def main():
    p=argparse.ArgumentParser();p.add_argument('axis',choices=['inspect','objective','ao']);args=p.parse_args()
    folder=root/'control_v5/runtime'/('native_stack_113_'+args.axis+'_'+uuid.uuid4().hex);folder.mkdir()
    mes=MesController(dispatcher_name='mes_live_match_dispatch.m');report={};released=False
    try:
        reply=mes.connect();s=reply['snapshot'];require_ao2p(s)
        if reply.get('pending') or reply.get('uncertain') or not s['stopped']:raise RuntimeError('MES is not reconciled/idle')
        report['before']=s;print('Stopped readback:',json.dumps(s),flush=True)
        if args.axis!='inspect':
            profile=mes._call('inspect_profile')['profileJSON']
            mes._call('authorize_run',dict(scope='supervised_match_fov',axis=args.axis,maximumDeltaUm=2,maximumStepUm=1,
                captureBudget=3,maximumExternalRestarts=0,objectiveOriginUm=s['objectiveUm'],aoOriginUm=s['fastZUm'],
                expiresAtUnix=time.time()+300,globalObjectiveOriginUm=s['objectiveUm'],globalAOOriginUm=s['fastZUm'],expectedProfileJSON=profile))
            class NoXY:
                def snapshot(self):return {i:dict(position_um=0) for i in (1,2)}
            scope=dict(stage_origins_um=[0,0],stage_limits_um=[2,2],sum_z_origin_um=s['sumUm'],z_limit_um=2,
                approved=True,expires_at=time.time()+290,profile_pinned=True,remaining_captures=4,max_z_step_um=1,
                max_xy_step_um=1,stage_resolution_um=.212,stack_acquisition='native',require_ao2p=True,
                objective_origin_um=s['objectiveUm'],ao_origin_um=s['fastZUm'])
            rig=NativeRig(mes,NoXY(),dict(imageShiftPerActuatorUm=[[1,0],[0,1]],validatedForActuation=True),'XY',scope,z_axis=args.axis,
                report=lambda e:print(json.dumps(e),flush=True))
            selected=s['objectiveUm'] if args.axis=='objective' else s['fastZUm']
            maximum=s['objectiveMaxUm'] if args.axis=='objective' else s['fastZMaxUm']
            start=s['sumUm'] if selected+2<=maximum else s['sumUm']-2
            started=time.monotonic();stack=rig.acquire_stack([0,0,start+1],1,1)
            report.update(status='verified_completed',elapsedSeconds=time.monotonic()-started,shape=list(stack['pixels'].shape),
                z_um=stack['z_um'].tolist(),captures=rig.capture_history)
            print('VERIFIED:',json.dumps(report),flush=True)
        else:report['status']='read_only_inspection'
    except Exception as exc:
        report.update(status='stopped_error_no_retry',error=str(exc));print('STOPPED:',str(exc),flush=True)
        raise
    finally:
        try:
            if mes.token:
                status=mes.status();report['after']=status
                if not status.get('pending') and not status.get('uncertain') and status['snapshot']['stopped']:
                    mes.detach();mes.close();released=True
        except Exception as exc:report['reconciliationError']=str(exc)
        report['connectionsReleased']=released
        (folder/'result.json').write_text(json.dumps(report,indent=2,allow_nan=False),encoding='utf-8')
        print('Report:',str(folder/'result.json'),flush=True)

if __name__=='__main__':main()
