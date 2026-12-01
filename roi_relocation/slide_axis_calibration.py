"""Explicit operator-approved return and constant-power single-axis calibration.
Mandatory: Do not modify ANY existing MES program, code, or installation file.
New grant2026-11-18: three additional7-plane AO stacks, Z-stack power10 unchanged,
original stage bounds +/-10um and AO0 +/-12um. All returns use verified encoder
counts; no ROI write, power setter, objective move, task copy or action retry.
"""
import argparse,json,sys,time
from pathlib import Path
import numpy as np
ROOT=Path(__file__).resolve().parents[1];sys.path[:0]=[str(ROOT),str(ROOT/'mesc_hacker_femtoapi/src')]
from control_v5.controller import assert_native_start_resolved
from mesc_reader_app.femtoapi_transport import normalize_handle
from mesc_reader_app.registration import register_plane_volume
from stage_xy.controller import Controller
from roi_relocation.slide_relocation_trial import Trial
from roi_relocation.slide_trial_guards import APPROVED_ORIGINS_UM,check_stage


def build_axis_model(samples):
    if len(samples)!=2 or [s['slot'] for s in samples]!=[1,2]:raise ValueError('Exactly one isolated sample per channel required')
    shifts=np.asarray([s['fit']['referenceCenterOffsetXY_um'] for s in samples],float).T
    actual=np.asarray([s['actualTravelUm'] for s in samples],float)
    if not np.isfinite(shifts).all() or not np.isfinite(actual).all() or np.any(actual<=0):raise ValueError('Known positive actual stage travel required')
    matrix=shifts/actual[None,:]
    if np.linalg.cond(matrix)>10:raise ValueError('Ill-conditioned optical axis mapping')
    return dict(imageShiftPerActuatorUm=matrix.tolist(),imageZShiftPerActuatorUm=[s['fit']['matchedZ_um']/s['actualTravelUm'] for s in samples],
        directionMeasured=True,validatedForActuation=False,accuracyValidated=False,pairedHeldOutValidated=False,
        note='Isolated current-profile direction/scale measurements only; no automatic replacement of production calibration or independent physical accuracy claim.')


class Calibration(Trial):
    def __init__(self,stopped_trial):
        super().__init__(dict(userReply='Return and recalibrate',dateLocal='2026-11-18 Asia/Shanghai',scope='21 additional planes, stackpower10,originalstageorigins +/-10um,AO0 +/-12um,noROIwrite'))
        self.old=json.loads((stopped_trial/'result.json').read_text());self.report['previousStoppedTrial']=str(stopped_trial)
        if self.old['planesConsumed']!=14 or len(self.old['moves'])!=2 or len(self.old['stacks'])!=2 or self.old['state']!='stopped_no_retry_no_return':raise ValueError('Unexpected stopped trial basis')
        self.return_counts={i:self.old['initialStage'][str(i)]['encoder'] for i in (1,2)}
        self.expected_offset={i:self.old['stacks'][-1]['afterStage'][str(i)]['encoder'] for i in (1,2)}
        self.report.update(returnEncoderTargets=self.return_counts,newAdditionalPlaneBudget=21,priorConsumedPlanes=14)

    def return_counts_once(self,slot,target,label):
        before=self.stage_snapshot();difference=target-before[slot]['encoder']
        if difference==0:return
        if abs(difference)!=23:raise RuntimeError('Unexpected return distance; no guessed/iterated return')
        self.move(slot,float(np.sign(difference)*5),label)
        if self.stage_snapshot()[slot]['encoder']!=target:raise RuntimeError('Return count mismatch; no corrective retry')

    def calibration_fit(self,reference,volume,label):
        result=register_plane_volume(reference,volume['pixels'],volume['pitch'],volume['z'],max_shift_px=[15/volume['pitch'][1],15/volume['pitch'][0]])
        self.report[label+'Fit']=result;self.save()
        if result['qualityFlags'] or result['jointZncc']<.7 or result['bestPlaneIndex0'] in (0,6):raise RuntimeError('Ambiguous isolated-axis registration')
        separate=[]
        for channel in range(reference.shape[0]):
            r=register_plane_volume(reference[channel:channel+1],volume['pixels'][channel:channel+1],volume['pitch'],volume['z'],max_shift_px=[15/volume['pitch'][1],15/volume['pitch'][0]])
            separate.append(dict(channel=volume['channels'][channel],xyUm=r['referenceCenterOffsetXY_um'],zUm=r['matchedZ_um'],score=r['jointZncc'],flags=r['qualityFlags']))
        xy=np.asarray([x['xyUm'] for x in separate]);self.report[label+'PerChannel']=separate;self.save()
        if any(x['flags'] or x['score']<.7 for x in separate) or np.linalg.norm(xy.max(axis=0)-xy.min(axis=0))>.75:
            raise RuntimeError('Channels disagree on isolated XY motion')
        print('CALIBRATION',label,'XY',result['referenceCenterOffsetXY_um'],'Z',result['matchedZ_um'],'ZNCC',result['jointZncc'],flush=True)
        return result,separate

    def run_calibration(self):
        self.owner._claim()
        try:
            assert_native_start_resolved();self.api.connect();session=normalize_handle(self.api.query('getCurrentSession'),2);file=self.api.query('getFileMetadata',session.split(',')[0])
            if session!=self.old['targetSession'] or file['uuid']!=self.old['targetFileUuid']:raise RuntimeError('Recording destination changed')
            self.report.update(targetSession=session,targetFileUuid=file['uuid'],expiresAt=self.deadline,approvedStageOriginsUm=APPROVED_ORIGINS_UM.tolist(),stageLimitUm=10,aoOriginUm=0,aoLimitUm=12,maximumPlanes=21)
            self.script('select_native_stack_panel.m','select_stack');self.fresh_native()
            if abs(self.initial['focus']['objectiveUm']-self.old['initialNative']['focus']['objectiveUm'])>.051 or any(self.initial[k]['AO']!=10 for k in ('deviceStart','deviceInterm','deviceStop')):
                raise RuntimeError('Held objective or approved current power10 profile changed')
            self.stage=Controller(travel_limit_um=10);devices=[d for d in self.stage.devices() if d['serial']=='TP03852161-698754']
            if len(devices)!=1 or devices[0]['port']!='COM12':raise RuntimeError('Exact COM12 MCM301 required')
            self.stage.connect(devices[0]);now=self.stage.snapshot();check_stage(now)
            if any(now[i]['encoder']!=self.expected_offset[i] for i in (1,2)):raise RuntimeError('Stage no longer at verified stopped offset; no return sent')
            self.expected_stage=now;self.report.update(initialStage=now,initialNative=self.initial,device=devices[0],stageAudit=str(self.stage.audit_path));self.save()
            for slot in (1,2):self.return_counts_once(slot,self.return_counts[slot],'operator_approved_return_to_test_start')
            origin=self.stage_snapshot();self.report['returnedTestStart']=origin;self.save();print('RETURNED initial test counts',self.return_counts,flush=True)
            baseline=self.stack('constant_power_baseline');reference=baseline['pixels'][:,3].copy();np.savez(self.folder/'baseline_reference.npz',pixels=reference,pitch=baseline['pitch'])
            samples=[]
            for slot in (1,2):
                before=self.stage_snapshot();self.move(slot,5,'isolated_positive_jog')
                after=self.stage_snapshot();volume=self.stack('isolated_channel_'+str(slot));fit,separate=self.calibration_fit(reference,volume,'channel'+str(slot))
                samples.append(dict(slot=slot,actualTravelUm=after[slot]['position_um']-before[slot]['position_um'],fit=fit,perChannel=separate))
                self.return_counts_once(slot,origin[slot]['encoder'],'verified_encoder_return')
            self.report.update(state='isolated_axis_calibration_measured_and_returned',axisSamples=samples,draftCalibration=build_axis_model(samples),finalStage=self.stage_snapshot(),finalNative=self.fresh_native(),
                physicalMetrologyValidated=False,automaticCalibrationPromoted=False)
            self.save();print('SUCCESS',self.folder,flush=True);print(json.dumps(self.report['draftCalibration'],indent=2),flush=True)
        except Exception as e:
            self.report.update(state='stopped_no_retry_no_return',error=str(e));self.save();print('STOPPED',str(e),self.folder,flush=True);raise
        finally:
            if self.stage is not None:self.stage.close()
            self.api.close();self.owner.close()


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--approved-return-and-recalibrate',action='store_true',required=True);p.add_argument('stoppedTrial',type=Path);a=p.parse_args()
    trial=Calibration(a.stoppedTrial);print('PLAN',trial.folder,flush=True);trial.run_calibration()


if __name__=='__main__':main()
