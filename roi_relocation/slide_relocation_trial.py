"""Approved finite slide test using three native-owned AO stacks (21 planes).
Mandatory: Do not modify ANY existing MES program, code, or installation file.
User approval2026-11-18: original stage origins +/-10um, AO0 +/-12um, unchanged
illumination, no ROI write. Existing task only; no copies/callback replacements,
objective commands, serial laser access, action replay or return on uncertainty.
This is a controlled baseline/offset/recovery experiment, not an adaptive release.
"""
import argparse,json,subprocess,sys,time,uuid
from pathlib import Path
import numpy as np
from copy import deepcopy
ROOT=Path(__file__).resolve().parents[1];sys.path[:0]=[str(ROOT),str(ROOT/'mesc_hacker_femtoapi/src')]
from control_v5.controller import MesController,POWERSHELL,ROOT as CONTROL
from stage_xy.controller import Controller
from mesc_reader_app.femtoapi_transport import ReadOnlyFemtoAPI,normalize_handle,download_recording
from mesc_reader_app.registration import register_plane_volume
from roi_relocation.native_centered_stack import call as native_call
from roi_relocation.slide_trial_guards import APPROVED_ORIGINS_UM,check_stage,check_target,consume_planes,image_correction,accept_match


class Trial:
    def __init__(self,approval,preflight_from=None,continue_from=None):
        self.folder=ROOT/'roi_relocation/runtime'/('slide_relocation_'+uuid.uuid4().hex);self.folder.mkdir()
        self.approval=approval;self.owner=MesController();self.api=ReadOnlyFemtoAPI();self.stage=None
        self.report=dict(state='preparing',approval=approval,planesConsumed=0,moves=[],stacks=[],roiWritesSent=False,
            taskCopiesCreated=False,illuminationChangesSent=False,objectiveMovesSent=False)
        self.deadline=time.time()+1800;self.profile=None;self.expected_stage=None;self.initial=None
        self.preflight_origin=None
        self.reused_baseline=None;self.previous_target=None
        if preflight_from is not None:
            previous=json.loads((preflight_from/'result.json').read_text())
            if previous.get('planesConsumed')!=0 or previous.get('moves') or previous.get('stacks') or previous.get('error')!='NativeCentered:Changed: Focus changed or native end callback is nonempty':
                raise ValueError('Only the reconciled zero-action receipt-shape preflight may be repeated')
            self.deadline=previous['expiresAt']
            if time.time()>self.deadline:raise ValueError('Original scope expired')
            self.initial=previous['initialNative'];self.preflight_origin=previous['initialStage']
            self.profile={k:self.initial[k] for k in ('matlabPid','secondaryViewport','average','secondaryAverage','channels','shutters','deviceStart','deviceInterm','deviceStop')}
            self.report['zeroActionPreflightFrom']=str(preflight_from)
        if continue_from is not None:
            old=json.loads((continue_from/'result.json').read_text());marker=json.loads((CONTROL/'runtime/NATIVE_START_UNRESOLVED.json').read_text())
            if old['planesConsumed']!=7 or old['moves'] or len(old['stacks'])!=1 or marker.get('resolved') is not True or marker.get('currentApprovedStackAOPower')!=10:
                raise ValueError('Require exact reconciled seven-plane/no-motion baseline and explicit power10 approval')
            native_run=Path(old['stacks'][0]['nativeRun']);verified=json.loads((native_run/'verified.json').read_text())
            if not verified.get('apiVerified') or not verified.get('finished') or verified.get('operatorApprovedCurrentAOPower')!=10 or verified.get('recordedAOPower')!=15:
                raise ValueError('Original baseline identity/operator power scope differs')
            self.deadline=old['expiresAt']
            if time.time()>self.deadline:raise ValueError('Original trial expiry reached; no automatic renewal')
            self.initial=deepcopy(old['initialNative']);self.preflight_origin=old['initialStage']
            for key in ('deviceStart','deviceInterm','deviceStop'):
                if self.initial[key]['AO']!=15:raise ValueError('Original power profile differs')
                self.initial[key]['AO']=10
            self.profile={k:self.initial[k] for k in ('matlabPid','secondaryViewport','average','secondaryAverage','channels','shutters','deviceStart','deviceInterm','deviceStop')}
            cache=Path(verified['pixelExport']);manifest=json.loads((cache/'manifest.json').read_text())
            if manifest['sourceUnitUuid']!=verified['unitUuid']:raise ValueError('Wrong cached baseline')
            record=dict(old['stacks'][0],unit=normalize_handle(verified['unitHandle'],3),unitUuid=verified['unitUuid'],pixelExport=str(cache),base=verified['base'],viewport=verified['viewport'],nativeFocus=verified['focus'],projectReferenceReleased=True,recordedAOPower=15)
            self.reused_baseline=dict(pixels=np.stack([np.load(cache/c['file'],allow_pickle=False) for c in manifest['channels']]),channels=self.initial['channels'],pitch=[verified['base']['pixelSizeX'][0],verified['base']['pixelSizeY'][0]],z=np.arange(7)*4-12,record=record)
            self.report.update(planesConsumed=7,stacks=[record],continuedFrom=str(continue_from),operatorApprovedPowerChange='Use 10; reuse baseline',baselineAOPower=15,remainingStackAOPower=10)
            self.previous_target=(old['targetSession'],old['targetFileUuid'])
            with (continue_from/'power10_continuation_allocated.json').open('x',encoding='utf-8') as f:json.dump(dict(continuation=str(self.folder),expiresAt=self.deadline,planesAlreadyConsumed=7,planesRemaining=14),f)

    def save(self):
        (self.folder/'result.json').write_text(json.dumps(self.report,indent=2,allow_nan=False),encoding='utf-8')

    def script(self,name,prefix):
        out=subprocess.run([str(POWERSHELL),'-NoProfile','-File',str(CONTROL/'automation_call.ps1'),'-Script',str(CONTROL/name)],capture_output=True,text=True,encoding='utf-8',errors='replace',timeout=30,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        log=self.folder/(prefix+'_'+uuid.uuid4().hex+'.txt');log.write_text(out.stdout+'\n'+out.stderr,encoding='utf-8')
        paths=[Path(line.strip()) for line in out.stdout.splitlines() if line.strip().startswith(str(CONTROL/'runtime'))]
        if out.returncode or len(paths)!=1 or not (paths[0]/'report.json').is_file():raise RuntimeError('No verified native read/selection receipt: '+out.stdout[-700:])
        return json.loads((paths[0]/'report.json').read_text(encoding='utf-8'))

    def fresh_native(self):
        r=self.script('inspect_native_stack_gui.m','native_read')
        if r['state']!='Stopped' or not r['mode']['ao2pConfirmed'] or not r['validatorIsNativeStack'] or not r['endCallbacksEmpty']:
            raise RuntimeError('Native stack not stopped/ready in AO2P')
        f=r['focus']
        if not f.get('nativeGuiCrossChecked') or abs(f['fastZUm'])>.051:raise RuntimeError('Fresh calibrated AO0 focus required')
        signature={k:r[k] for k in ('matlabPid','secondaryViewport','average','secondaryAverage','channels','shutters','deviceStart','deviceInterm','deviceStop')}
        if self.profile is None:
            self.profile=signature;self.initial=r
            if r['stepUm']!=4 or r['layers']!=7 or r['secondaryViewport']['rotationWXYZ']!=[1,0,0,0]:raise RuntimeError('Require existing axial7-plane/4um profile')
            if abs(r['secondaryViewport']['translationUm'][2]-f['sumUm'])>.051:raise RuntimeError('Viewport/focus units differ')
        elif signature!=self.profile or abs(f['objectiveUm']-self.initial['focus']['objectiveUm'])>.051:
            raise RuntimeError('Native process, profile, geometry or held objective changed')
        return r

    def stage_snapshot(self):
        s=self.stage.snapshot();check_stage(s)
        if self.expected_stage is not None and any(s[i]['encoder']!=self.expected_stage[i]['encoder'] for i in (1,2)):
            raise RuntimeError('Uncommanded stage change; no automatic recovery in this test')
        return s

    def stack(self,label):
        self.fresh_native();before=self.stage_snapshot()
        if time.time()>self.deadline:raise RuntimeError('Original trial expiry reached')
        session=normalize_handle(self.api.query('getCurrentSession'),2)
        if session!=self.report['targetSession'] or self.api.query('getFileMetadata',session.split(',')[0])['uuid']!=self.report['targetFileUuid']:
            raise RuntimeError('Native recording destination changed')
        catalog=self.api.inventory()
        if any(u['base'].get('isBeingRecorded') is not False for f in catalog for u in f['units']):raise RuntimeError('Another recording is active')
        run=CONTROL/'runtime'/('centered_native_'+uuid.uuid4().hex);run.mkdir()
        plan=dict(scope='approved slide relocation '+label,expectedFocus=self.initial['focus'],expiresAt=self.deadline,
            targetSession=session,targetFileUuid=self.report['targetFileUuid'],existingUnits=[u['handle'] for f in catalog for u in f['units']],
            expectedChannels=self.initial['channels'],expectedFirstZUm=self.initial['focus']['sumUm']-12,stepUm=4,layers=7,maximumAODisplacementUm=12,
            taskCopiesAllowed=False,illuminationChangesAllowed=False,physicalObjectiveOrXYMovesAllowed=False)
        (run/'plan.json').write_text(json.dumps(plan,indent=2),encoding='utf-8')
        configured=native_call('configure',run,plan)
        (run/'configured.json').write_text(json.dumps(configured,indent=2),encoding='utf-8')
        self.report['planesConsumed']=consume_planes(self.report['planesConsumed'])
        entry=dict(label=label,nativeRun=str(run),beforeStage=before,consumedBeforeStart=self.report['planesConsumed'])
        self.report['stacks'].append(entry);self.save()
        start=native_call('start',run,plan);entry['start']=start;self.save()
        print('STARTED',label,'planes consumed',self.report['planesConsumed'],flush=True)
        timeout=time.monotonic()+90
        # Native calls are short and results are reconciled; no repeated start.
        while True:
            time.sleep(1)
            result=native_call('status',run,plan)
            if result.get('finished'):break
            if time.monotonic()>timeout:raise TimeoutError('Native stack outcome unresolved; no repeat/return')
        unit=normalize_handle(result['unitHandle'],3)
        if ','.join(unit.split(',')[:2])!=session or unit in plan['existingUnits']:raise RuntimeError('Wrong native result unit')
        base=self.api.unit_metadata(unit,'BaseUnitMetadata');views=self.api.unit_metadata(unit,'ReferenceViewport')['viewports'];g=configured['configured']
        post=self.api.inventory();new_units=[u['handle'] for f in post for u in f['units'] if u['handle'].startswith(session+',') and u['handle'] not in plan['existingUnits']]
        if new_units!=[unit]:raise RuntimeError('Ambiguous native completion; more than one new measurement unit')
        if base['isBeingRecorded'] is not False or base.get('methodType')!='zStack' or base.get('zMode')!='fast' or base['logicalDimSizes']!=[g['nx'],g['ny'],7] or len(views)!=1:
            raise RuntimeError('Unexpected stack type/route/dimensions')
        if base['displayAverage']!=g['average'] or base['frameLoop']!=g['average']:raise RuntimeError('Native averaging/frameLoop changed')
        device_meta=self.api.unit_metadata(unit,'Device');recorded_power=[d['position'] for d in device_meta['devices'] if d['name']=='AO']
        if recorded_power!=[self.initial['deviceStart']['AO']]:raise RuntimeError('Recorded Z-stack power differs from the frozen native profile')
        v=views[0];np.testing.assert_allclose(v['geomTransTransl'],[*np.asarray(g['firstXY']).reshape(2),plan['expectedFirstZUm']],atol=1e-6,rtol=0)
        np.testing.assert_allclose(v['geomTransRot'],[0,0,0,1],atol=1e-8,rtol=0)
        np.testing.assert_allclose([base['pixelSizeZ'][0],base['maxZ']-base['minZ']],[4,24],atol=1e-6,rtol=0)
        cache,manifest=download_recording(self.api,unit)
        if [c['name'] for c in manifest['channels']]!=self.initial['channels'] or manifest['sourceUnitUuid']!=base['uuid']:
            raise RuntimeError('Stack channel/unit identity changed')
        if self.api.unit_metadata(unit,'BaseUnitMetadata')!=base or self.api.unit_metadata(unit,'ReferenceViewport')['viewports']!=views or self.api.query('getFileMetadata',session.split(',')[0])['uuid']!=plan['targetFileUuid']:
            raise RuntimeError('Source metadata changed while reading')
        pixels=np.stack([np.load(cache/c['file'],allow_pickle=False) for c in manifest['channels']])
        self.fresh_native();after=self.stage_snapshot()
        release=native_call('release',run,plan)
        entry.update(unit=unit,unitUuid=base['uuid'],pixelExport=str(cache),base=base,viewport=v,nativeFocus=result['focus'],afterStage=after,projectReferenceReleased=release['projectReferenceReleased'],recordedAOPower=recorded_power[0]);self.save()
        (run/'verified.json').write_text(json.dumps(dict(result,apiVerified=True,unitUuid=base['uuid'],base=base,viewport=v,pixelExport=str(cache)),indent=2),encoding='utf-8')
        print('VERIFIED',label,unit,base['uuid'],flush=True)
        return dict(pixels=pixels,channels=self.initial['channels'],pitch=[base['pixelSizeX'][0],base['pixelSizeY'][0]],z=np.arange(7)*4-12,record=entry)

    def move(self,slot,delta,label):
        self.fresh_native();before=self.stage_snapshot();check_target(before,slot,delta)
        if time.time()>self.deadline:raise RuntimeError('Original trial expiry reached')
        entry=dict(slot=slot,requestedDeltaUm=float(delta),label=label,before=before)
        self.report['moves'].append(entry);self.save()
        after=self.stage.move(slot,float(delta));check_stage(after);self.expected_stage=after;entry['after']=after;self.save()
        print('MOVED',label,'channel',slot,'actual um',after[slot]['position_um']-before[slot]['position_um'],flush=True)

    def match(self,reference,current,label):
        result=register_plane_volume(reference,current['pixels'],current['pitch'],current['z'],max_shift_px=[15/current['pitch'][1],15/current['pitch'][0]])
        self.report[label+'Match']=result;self.save()
        accept_match(result,label=='final')
        print('MATCH',label,result['referenceCenterOffsetXY_um'],result['matchedZ_um'],result['jointZncc'],flush=True)
        return result

    def run(self):
        self.owner._claim()
        try:
            self.api.connect();session=normalize_handle(self.api.query('getCurrentSession'),2);file=self.api.query('getFileMetadata',session.split(',')[0])
            if self.previous_target is not None and (session,file['uuid'])!=self.previous_target:raise RuntimeError('Original target changed; no new destination adopted')
            self.report.update(targetSession=session,targetFileUuid=file['uuid'],expiresAt=self.deadline,approvedStageOriginsUm=APPROVED_ORIGINS_UM.tolist(),stageLimitUm=10,aoOriginUm=0,aoLimitUm=12,maximumPlanes=21)
            self.script('select_native_stack_panel.m','select_stack')
            self.fresh_native();self.stage=Controller(travel_limit_um=10)
            devices=[d for d in self.stage.devices() if d['serial']=='TP03852161-698754']
            if len(devices)!=1 or devices[0]['port']!='COM12':raise RuntimeError('Expected exact MCM301 on COM12; no remap')
            self.stage.connect(devices[0]);initial=self.stage.snapshot();check_stage(initial)
            if self.preflight_origin is not None and any(initial[i]['encoder']!=self.preflight_origin[str(i)]['encoder'] for i in (1,2)):
                raise RuntimeError('Stage changed since the zero-action preflight; no new origin adopted')
            self.expected_stage=initial
            self.report.update(initialNative=self.initial,initialStage=initial,device=devices[0],stageAudit=str(self.stage.audit_path));self.save()
            baseline=self.reused_baseline if self.reused_baseline is not None else self.stack('baseline');reference=baseline['pixels'][:,3].copy()
            np.savez(self.folder/'baseline_reference.npz',pixels=reference,pitch=baseline['pitch'])
            self.move(1,5,'deliberate_offset');self.move(2,5,'deliberate_offset')
            offset=self.stack('offset');fit=self.match(reference,offset,'offset')
            model=json.loads((ROOT/'fov_motion/runtime/long_direction_8eaa1e1670a44e0cb50baf03d0975f39/calibration.json').read_text())
            if not model['directionValidated'] or not model['longerDirectionCheckPassed'] or model['nativeOrientation']!='XY' or model['stage_usb_serial']!=devices[0]['serial'] or model['stage_models']!={str(i):initial[i]['model'] for i in (1,2)}:
                raise RuntimeError('Supervised direction model identity differs')
            matrix=np.asarray(model['imageShiftPerActuatorUm']);now=self.stage_snapshot();actual=np.array([now[i]['position_um']-initial[i]['position_um'] for i in (1,2)])
            measured=np.asarray(fit['referenceCenterOffsetXY_um']);error=float(np.linalg.norm(measured-matrix@actual))
            self.report['directionCheck']=dict(actualStageDeltaUm=actual.tolist(),predictedFeatureXYUm=(matrix@actual).tolist(),measuredFeatureXYUm=measured.tolist(),errorUm=error,independentMetrology=False);self.save()
            if error>1:raise RuntimeError('Observed feature motion differs from the existing supervised direction model')
            correction=image_correction(matrix,measured);targets={i:now[i]['position_um']+correction[i-1] for i in (1,2)}
            self.report['imageBasedCorrectionDeltaUm']=correction.tolist();self.save()
            for slot in (1,2):
                for _ in range(2):
                    state=self.stage_snapshot();remaining=targets[slot]-state[slot]['position_um'];resolution=state[slot]['nm_per_count']/1000
                    if abs(remaining)<resolution*1.0001:break
                    self.move(slot,float(np.clip(remaining,-5,5)),'image_based_recovery')
            final=self.stack('final');self.match(reference,final,'final')
            self.report.update(state='controlled_relocation_verified',finalStage=self.stage_snapshot(),finalNative=self.fresh_native(),
                finalFocusBasis='Native AO0 is the exact acquired baseline/reference plane; no objective command or fitted-plane interpolation is claimed as independent metrology')
            self.save();print('SUCCESS',self.folder,flush=True)
        except Exception as exc:
            self.report.update(state='stopped_no_retry_no_return',error=str(exc));self.save();print('STOPPED',str(exc),self.folder,flush=True);raise
        finally:
            if self.stage is not None:self.stage.close()
            self.api.close();self.owner.close()


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--approved-20261118',action='store_true',required=True);parser.add_argument('--preflight-from',type=Path);parser.add_argument('--continue-after-power10',type=Path);args=parser.parse_args()
    trial=Trial(dict(userReply='Yes start slide test. Note I restarted the system because it next day now',powerChangeReply='Use 10; reuse baseline' if args.continue_after_power10 else None,dateLocal='2026-11-18 Asia/Shanghai',scope='originalStageOrigins +/-10um,AO0 +/-12um,21planes,noROIwrite; operator approved stackpower10 after baseline15'),args.preflight_from,args.continue_after_power10)
    print('PLAN',trial.folder,flush=True);trial.run()


if __name__=='__main__':main()
