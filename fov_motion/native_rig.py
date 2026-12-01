"""Explicitly assembled native capture/focus and calibrated stage integration.

Mandatory: Do not modify ANY existing MES program, code, or installation file.
No driver is imported/constructed here. Callers supply already-owned serialized
controllers, verified image orientation, calibration and current approval limits.
This is not automatically connected by the main viewer. No illumination setter,
automatic return, home/zero, queue, replay or AO-XY fallback is provided.
"""
from pathlib import Path
import time
from .recovery import ExternalActuatorChange

import numpy as np
from scipy.io import loadmat
from scipy import ndimage


def validate_precise_live_coordinates(image_z,result,snapshot):
    """Check a current native raster frame without conflating rounded UI Z.

    Legacy proof stays at 0.151 um. The v1217 proof separately bounds a native
    image-label discrepancy to 0.501 um, after unchanged precise focus and full
    averaging. Image/raster identity remains exact. It is not a motion tolerance.
    """
    proof=result.get('coordinateProof')
    tolerant=proof=='native_raster_viewport_and_precise_focus_model_v1217'
    if proof!='native_raster_viewport_and_precise_focus_model' and not tolerant:return False
    limit=.151
    if tolerant:
        if result.get('coordinateLabelToleranceUm')!=.501 or result.get('focusStableDuringTransfer') is not True:
            raise RuntimeError('Missing bounded Live coordinate-label/stable-focus proof')
        wait=result.get('averagingWaitSeconds')
        if not isinstance(wait,(float,int)) or not np.isfinite(wait) or wait<=0:
            raise RuntimeError('Missing native Live averaging proof')
        limit=.501
    values=np.asarray([image_z,result.get('imageZUm',np.nan),result.get('rasterViewportZUm',np.nan),
        result.get('focusModelSumUm',np.nan),snapshot.get('modelSumUm',np.nan)],float)
    if not np.isfinite(values).all():raise RuntimeError('Live coordinate proof has missing/non-finite values')
    if abs(values[0]-values[1])>1e-6 or abs(values[0]-values[2])>1e-6:
        raise RuntimeError('Live pixels do not identify the verified native raster viewport')
    if abs(values[3]-values[4])>1e-6 or abs(values[0]-values[3])>limit:
        raise RuntimeError('Live plane disagrees with the precise native focus model')
    return True


class NativeRig:
    z_resolution_um=.1

    def __init__(self,mes,stage,xy_calibration,orientation,clearance,z_axis='objective',report=None,cancel=None):
        if z_axis not in ('objective','ao'):raise ValueError('Explicit objective/ao Z route required')
        if orientation not in ('YX','XY'):raise ValueError('Native image row/column orientation must be verified first')
        # This installation was verified as XY by the user's MES screenshot:
        # transpose raw X,Y,channel to canonical channel,Y,X; display Y upward.
        self.mes=mes;self.stage=stage;self.calibration=xy_calibration;self.orientation=orientation
        self.clearance=clearance;self.z_axis=z_axis;self.report=report;self.cancel=cancel
        self.stage_origins=np.asarray(clearance['stage_origins_um'],float)
        self.matrix=np.asarray(xy_calibration['imageShiftPerActuatorUm'],float)
        if self.matrix.shape!=(2,2) or not np.isfinite(self.matrix).all() or np.linalg.cond(self.matrix)>20:raise ValueError('Invalid XY calibration')
        self.remaining_captures=int(clearance['remaining_captures']);self.last_step=None
        self.capture_history=[]
        self.world_xy_origin=np.asarray(clearance.get('world_xy_origin_um',[0.,0.]),float)
        self.expected_viewport=None
        self.viewport_z_offset=None
        self.expected_focus=None
        self.expected_stage=np.asarray(clearance.get('stage_start_um',clearance['stage_origins_um']),float)
        self.external_restart_count=0
        self.last_axial_supported=None
        self.accepted_stack_z_residual_um=None
        self.live_sample_not_before=None
        self.stage_query_seconds=0.

    def _fast_live(self):
        return self.clearance.get('stack_acquisition')=='native_live' and getattr(self.mes,'fast_live',False)

    def _cached_live_snapshot(self):
        # The native focus/sample command rechecks actual pose and profile
        # before dispatch. Reuse the last acknowledged snapshot between them,
        # rather than adding multiple COM round trips to each plane.
        self._check()
        s=getattr(self.mes,'snapshot',None)
        r=getattr(self.mes,'reply',None) or {}
        if not s or not s.get('liveOwned') or r.get('pending') or r.get('uncertain'):
            return self._snapshot()
        focus=np.array([s['objectiveUm'],s['fastZUm']])
        if self.expected_focus is None:self.expected_focus=focus
        elif np.any(abs(focus-self.expected_focus)>.051):
            raise ExternalActuatorChange('Acknowledged focus changed outside our move',self.expected_focus.tolist(),focus.tolist())
        return s

    @staticmethod
    def same_viewport_geometry(a,b):
        for key in ('widthUm','heightUm','pixelNumberX','pixelNumberY'):
            if not np.isclose(float(a[key]),float(b[key]),rtol=0,atol=1e-7):return False
        qa=np.asarray(a['rotationQuaternion'],float).reshape(4);qb=np.asarray(b['rotationQuaternion'],float).reshape(4)
        if not (np.allclose(qa,qb,atol=1e-8) or np.allclose(qa,-qb,atol=1e-8)):return False
        return str(a['axisOrder'])==str(b['axisOrder']) and np.allclose(
            np.asarray(a['translationUm']).reshape(3)[:2],np.asarray(b['translationUm']).reshape(3)[:2],atol=1e-7,rtol=0)

    def readiness(self):
        longer=(self.clearance.get('operator_axis_limit_um')==200 and
            self.calibration.get('longerDirectionCheckPassed') is True and
            self.calibration.get('supervisedOperatorAxisLimitUm')==200 and
            max(self.clearance['stage_limits_um'])<=200)
        prototype=(self.clearance.get('allow_direction_model_for_supervised_test') is True and
            self.calibration.get('directionValidated') is True and self.calibration.get('nativeOrientation')==self.orientation and
            (max(self.clearance['stage_limits_um'])<=2 or longer) and
            self.calibration.get('pairedHeldOutErrorUm',float('inf'))<=self.clearance.get('tolerance_um',0))
        return dict(calibration_valid=self.calibration.get('validatedForActuation') is True or prototype,
            operating_clearance_valid=self.clearance.get('approved') is True and time.time()<self.clearance['expires_at'],
            profile_pinned=self.clearance.get('profile_pinned') is True)

    def _check(self):
        if self.cancel is not None and self.cancel.is_set():raise RuntimeError('Cancelled; no further command sent')
        if not all(self.readiness().values()):raise RuntimeError('Calibration, current clearance or pinned native profile is missing')

    def _snapshot(self):
        self._check();reply=self.mes.status()
        if reply.get('pending') or reply.get('uncertain'):raise RuntimeError('MES is busy or outcome uncertain')
        snap=reply['snapshot']
        if not snap['stopped'] and not snap.get('liveOwned'):raise RuntimeError('MES is not stopped or our owned Live task')
        if self.clearance.get('require_ao2p'):
            from .mode_check import require_ao2p
            require_ao2p(snap)
        if self.clearance.get('operator_axis_limit_um')==200:
            if abs(snap['objectiveUm']-self.clearance['objective_global_origin_um'])>200.051 or abs(snap['fastZUm']-self.clearance['ao_global_origin_um'])>200.051:
                raise RuntimeError('Focus exceeds the original global operator envelope')
        focus=np.array([snap['objectiveUm'],snap['fastZUm']])
        if self.expected_focus is not None and np.any(abs(focus-self.expected_focus)>.051):
            raise ExternalActuatorChange('Uncommanded focus change observed while no owned command is pending',self.expected_focus.tolist(),focus.tolist())
        self.expected_focus=focus
        return snap

    def _stage_snapshot(self,full=False):
        query=self.stage.snapshot
        if not full and self._fast_live():query=getattr(self.stage,'pose_snapshot',query)
        started=time.monotonic()
        try:state=query()
        finally:self.stage_query_seconds+=time.monotonic()-started
        positions=np.array([state[i]['position_um'] for i in (1,2)])
        if np.any(abs(positions-self.stage_origins)>self.clearance['stage_limits_um']):raise RuntimeError('Stage outside original accepted envelope')
        if getattr(self.stage,'fault',None):raise RuntimeError('Stage command outcome is faulted; external-motion recovery is not allowed')
        moving=any(p.get('status',0)&0x2F0 for p in state.values())
        if moving or np.any(abs(positions-self.expected_stage)>self.clearance['stage_resolution_um']+1e-5):
            raise ExternalActuatorChange('Uncommanded stage change observed between owned commands',self.expected_stage.tolist(),positions.tolist())
        return state

    def _command_pose_change(self,previous_reply):
        reply=getattr(self.mes,'reply',None) or {}
        if reply is previous_reply or reply.get('attempted') is not False or reply.get('pending') or reply.get('uncertain'):return
        if not any(code in reply.get('error','') for code in ('MESZ5:Changed','MESLIVE:Bounds')):return
        snap=reply.get('snapshot') or {};focus=np.array([snap.get('objectiveUm',np.nan),snap.get('fastZUm',np.nan)])
        if self.expected_focus is not None and np.isfinite(focus).all() and np.any(abs(focus-self.expected_focus)>.051):
            raise ExternalActuatorChange('Native request rejected before dispatch because focus changed',self.expected_focus.tolist(),focus.tolist())

    def recover_external_change(self,change):
        """Quiescent read-only reconciliation, never retry of an unknown action."""
        self._check()
        maximum=int(self.clearance.get('max_external_restarts',0))
        if self.external_restart_count>=maximum:raise RuntimeError('External-move restart limit reached; stopped without another move')
        self.external_restart_count+=1;previous=None;stable=0;deadline=time.monotonic()+12
        if self.report:self.report(dict(action='waiting_for_external_motion_to_settle',restart=self.external_restart_count,maximum=maximum,reason=str(change)))
        while time.monotonic()<deadline:
            self._check();reply=self.mes.status();pending=reply.get('pending') or {}
            completed_external=isinstance(pending,dict) and pending.get('externalFocusChangeObserved') and pending.get('nativeCaptureFinished')
            if (pending or reply.get('uncertain')) and not completed_external:raise RuntimeError('Owned command is pending or uncertain; automatic restart is forbidden')
            snap=reply['snapshot'];state=self.stage.snapshot()
            if not snap['stopped'] and not snap.get('liveOwned'):
                raise RuntimeError('External recovery requires Stopped or our owned Live operation')
            for value,minimum,maximum in (('objectiveUm','objectiveMinUm','objectiveMaxUm'),('fastZUm','fastZMinUm','fastZMaxUm')):
                if minimum in snap and maximum in snap and not snap[minimum]<=snap[value]<=snap[maximum]:
                    raise RuntimeError('Manual focus movement exceeded native bounds; no restart')
            if getattr(self.stage,'fault',None):raise RuntimeError('Stage command fault is not an external-move recovery event')
            for i,p in state.items():
                if p.get('pnp',0)!=0 or p.get('enabled',1)!=1 or ('status' in p and not p['status']&0x100):raise RuntimeError('Stage health changed; automatic restart is forbidden')
                if 'stage_models' in self.clearance and p.get('model')!=self.clearance['stage_models'][str(i)]:raise RuntimeError('Stage identity changed; automatic restart is forbidden')
            positions=np.array([state[i]['position_um'] for i in (1,2)])
            if np.any(abs(positions-self.stage_origins)>self.clearance['stage_limits_um']):raise RuntimeError('Manual stage movement exceeded original bounds')
            if abs(snap['sumUm']-self.clearance['sum_z_origin_um'])>self.clearance['z_limit_um']+.051:raise RuntimeError('Manual focus movement exceeded original Z bounds')
            if self.clearance.get('operator_axis_limit_um')==200 and (abs(snap['objectiveUm']-self.clearance['objective_global_origin_um'])>200.051 or abs(snap['fastZUm']-self.clearance['ao_global_origin_um'])>200.051):
                raise RuntimeError('Manual focus movement exceeded original global bounds')
            pose=np.array([snap['objectiveUm'],snap['fastZUm'],*positions])
            idle=(snap['stopped'] or snap.get('liveOwned',False)) and not any(p.get('status',0)&(0x2F0|0xF) for p in state.values())
            thresholds=np.array([.051,.051,self.clearance['stage_resolution_um']+1e-5,self.clearance['stage_resolution_um']+1e-5])
            stable=stable+1 if idle and previous is not None and np.all(abs(pose-previous)<=thresholds) else 1 if idle else 0
            previous=pose
            if stable>=3:break
            time.sleep(.25)
        else:raise RuntimeError('External movement did not settle; no automatic restart')
        self._check()
        acknowledged=self.mes._call('accept_external_pose',dict(objectiveUm=float(pose[0]),fastZUm=float(pose[1])))
        if acknowledged.get('pending') or acknowledged.get('uncertain'):raise RuntimeError('External-pose acknowledgement unresolved; no restart')
        self.expected_focus=pose[:2].copy();self.expected_stage=pose[2:].copy()
        self.live_sample_not_before=None
        self.last_step=None;self.last_axial_supported=None;self.accepted_stack_z_residual_um=None
        if self.remaining_captures<4:raise RuntimeError('Not enough remaining capture budget for a fresh stack and verification')
        return self.position_xyz_um()

    def position_xyz_um(self):
        snap=self._snapshot();stage=self._stage_snapshot(full=True)
        actuator=np.array([stage[i]['position_um'] for i in (1,2)])
        delta=actuator-self.stage_origins
        if np.any(abs(delta)>np.asarray(self.clearance['stage_limits_um'])+1e-8):raise RuntimeError('Stage outside accepted origin envelope')
        # Feature motion is opposite the change in FOV center on the tissue.
        image_center=self.world_xy_origin-self.matrix@delta
        return [*image_center,float(snap['objectiveUm']+snap['fastZUm'])]

    def focus_to_once(self,target_z):
        self._check();origin=float(self.clearance['sum_z_origin_um']);bound=float(self.clearance['z_limit_um'])
        if not np.isfinite(target_z) or abs(target_z-origin)>bound+1e-8:raise RuntimeError('Matched/sampled focus exceeds approved envelope')
        snap=self._cached_live_snapshot() if self._fast_live() else self._snapshot()
        current=snap['objectiveUm']+snap['fastZUm']
        if self.clearance.get('operator_axis_limit_um')==200:
            axis_target=target_z-(snap['fastZUm'] if self.z_axis=='objective' else snap['objectiveUm'])
            global_origin=self.clearance['objective_global_origin_um'] if self.z_axis=='objective' else self.clearance['ao_global_origin_um']
            if abs(axis_target-global_origin)>200:raise RuntimeError('Focus target exceeds the original global operator envelope')
        origin_key='objective_origin_um' if self.z_axis=='objective' else 'ao_origin_um'
        axis_target=target_z-(snap['fastZUm'] if self.z_axis=='objective' else snap['objectiveUm'])
        if origin_key in self.clearance and abs(axis_target-self.clearance[origin_key])>self.clearance['z_limit_um']+1e-8:
            raise RuntimeError('Complete selected-axis focus target exceeds original run bounds')
        target=float(np.round(target_z/self.z_resolution_um)*self.z_resolution_um)
        if abs(target-origin)>bound+1e-8:raise RuntimeError('Quantized focus exceeds approved envelope')
        # Calibration clearance can cap each request at 1 um. Split only a planned
        # known move; never split/replay after an error or uncertain acknowledgement.
        while abs(target-current)>.051:
            self._check();delta=float(np.clip(target-current,-self.clearance['max_z_step_um'],self.clearance['max_z_step_um']))
            delta=float(np.round(delta,1))
            self._stage_snapshot();old_reply=getattr(self.mes,'reply',None)
            try:focus_reply=self.mes.focus_relative(self.z_axis,delta)
            except Exception:
                self._command_pose_change(old_reply);raise
            if self._fast_live():
                # One 300 ms movement allowance; the native status verifies
                # the target and inactive axis. Averaging can then overlap
                # the small amount of time spent on that acknowledgement.
                issued=time.monotonic()
                if focus_reply and not focus_reply.get('pending') and not focus_reply.get('uncertain') and 'liveReadReadyAtUnix' in focus_reply:
                    reply=focus_reply
                else:
                    time.sleep((focus_reply or {}).get('settleRemainingSeconds',.3))
                    reply=self.mes.wait(timeout=30,interval=.05)
                mode=reply['snapshot']['hardwareMode']
                if 'liveReadReadyAtUnix' in reply:
                    self.live_sample_not_before=time.monotonic()+max(0,reply['liveReadReadyAtUnix']-time.time())+.003
                else:self.live_sample_not_before=issued+.3+mode['frameSeconds']*(mode['displayAverage']+1)
            else:reply=self.mes.wait(timeout=30)
            if reply.get('uncertain') or reply.get('pending'):raise RuntimeError('Focus completion uncertain; no next move')
            observed=reply['snapshot'];actual=observed['objectiveUm']+observed['fastZUm']
            if abs(actual-(current+delta))>.051:raise RuntimeError('Focus readback mismatch')
            other='fastZUm' if self.z_axis=='objective' else 'objectiveUm'
            if abs(observed[other]-snap[other])>.051:raise RuntimeError('Inactive axis changed during our focus command; outcome needs reconciliation')
            self.expected_focus=np.array([observed['objectiveUm'],observed['fastZUm']])
            current=actual

    def capture_frame(self,target_z_um=None):
        fast=self._fast_live()
        if fast:self._cached_live_snapshot()
        else:self._snapshot()
        self._stage_snapshot()
        if self.remaining_captures<=0:raise RuntimeError('Accepted capture budget exhausted')
        self._check()
        self.remaining_captures-=1 # consumed BEFORE dispatch, including uncertain outcomes
        old_reply=getattr(self.mes,'reply',None)
        live=self.clearance.get('stack_acquisition')=='native_live'
        combined=fast and target_z_um is not None
        if combined:
            before=self.mes.snapshot
            delta=round(float(target_z_um)-before['sumUm'],1)
            if abs(delta)<.0999 or abs(delta)>self.clearance['max_z_step_um']+.00001:
                raise RuntimeError('Combined plane movement exceeds one bounded step')
            intended=np.array([before['objectiveUm'],before['fastZUm']])
            intended[0 if self.z_axis=='objective' else 1]+=delta
        if live and not combined:
            s=self.mes.snapshot;mode=s['hardwareMode']
            wait=mode['frameSeconds']*(mode['displayAverage']+1)
            deadline=self.live_sample_not_before if fast and self.live_sample_not_before is not None else time.monotonic()+wait
            while time.monotonic()<deadline:
                self._check();time.sleep(min(.1,max(0,deadline-time.monotonic())))
            if not fast:self._snapshot()
            if not fast:self._stage_snapshot()
            self.live_sample_not_before=None
        try:started=self.mes.focus_sample_live(self.z_axis,delta) if combined else self.mes.sample_live() if live else self.mes.capture()
        except Exception:
            self._command_pose_change(old_reply);raise
        if combined:
            observed=np.array([started['snapshot']['objectiveUm'],started['snapshot']['fastZUm']])
            if np.any(abs(observed-intended)>.051):raise RuntimeError('Combined plane focus response mismatch')
            self.expected_focus=observed
            self.live_sample_not_before=None
        watch=dict(changed=False,error=None)
        def observe(status):
            try:
                fresh=status['snapshot'];focus=np.array([fresh['objectiveUm'],fresh['fastZUm']])
                state=self._stage_snapshot() if live else self.stage.snapshot()
                positions=np.array([state[i]['position_um'] for i in (1,2)])
                if np.any(abs(focus-self.expected_focus)>.051) or np.any(abs(positions-self.expected_stage)>self.clearance['stage_resolution_um']+1e-5) or any(p.get('status',0)&0x2F0 for p in state.values()):
                    watch['changed']=True
            except ExternalActuatorChange:watch['changed']=True
            except Exception as exc:watch['error']=str(exc)
        reply=started if live else self.mes.wait(timeout=60,on_status=observe,cancel=self.cancel)
        if live:observe(reply)
        pending=reply.get('pending') or {}
        if self.cancel is not None and self.cancel.is_set() and not pending and not reply.get('uncertain'):
            from mesc_reader_app.models import CancelledError
            raise CancelledError()
        if isinstance(pending,dict) and pending.get('externalFocusChangeObserved'):
            self.capture_history.append(dict(requestId=pending['id'],discarded=True,reason='external_focus_motion'))
            raise ExternalActuatorChange('Focus changed during an exactly completed native capture; frame/iteration invalidated')
        result=reply.get('lastResult',{})
        if not result.get('finished') or result.get('error') or not result.get('imageFile'):raise RuntimeError('No exact completed native frame')
        verified_raster=self.clearance.get('stack_acquisition') in ('native_capture_planes','native_owned_stack','native_live')
        provenance='pinned_native_live_sample' if live else 'pinned_native_raster_capture_result'
        if verified_raster and (
                not started or result.get('id')!=started.get('id') or
                result.get('provenance')!=provenance):
            raise RuntimeError('Capture result does not identify this native raster request')
        self.capture_history.append(dict(requestId=result['id'],imageFile=result['imageFile'],z_um=float(reply['snapshot']['sumUm']),
            timing={key:reply[key] for key in ('nativeCallSeconds','preflightSeconds','focusCallbackSeconds') if key in reply},
            averagingWaitSeconds=result.get('averagingWaitSeconds')))
        try:
            if watch['error']:raise RuntimeError('Pose observation failed during capture: '+watch['error'])
            if watch['changed']:raise ExternalActuatorChange('Uncommanded actuator motion observed during capture; full iteration invalidated')
            actual=np.array([reply['snapshot']['objectiveUm'],reply['snapshot']['fastZUm']])
            if np.any(abs(actual-self.expected_focus)>.051):raise ExternalActuatorChange('Focus changed during capture',self.expected_focus.tolist(),actual.tolist())
            # Live observe() already checked the full stage state after sampling.
            if not live:self._stage_snapshot()
        except ExternalActuatorChange:
            self.capture_history[-1].update(discarded=True,reason='external_motion');raise
        path=Path(result['imageFile']).resolve()
        if not path.is_relative_to(Path(__file__).resolve().parents[1]/'control_v5/runtime'):raise RuntimeError('Unexpected capture source')
        if verified_raster and (
                path.parent.name!='operation_'+result['id'] or path.name!='capture.mat'):
            raise RuntimeError('Capture export does not identify the exact native raster request')
        mat=loadmat(path,simplify_cells=True);pixels=np.asarray(mat['pixels'])
        if live:path.unlink()
        if pixels.ndim==2:pixels=pixels[:,:,None]
        if pixels.ndim!=3 or not np.isfinite(pixels).all():raise RuntimeError('Unsupported native frame layout')
        frame=pixels.transpose(2,0,1) if self.orientation=='YX' else pixels.transpose(2,1,0)
        vp=mat['viewport'];expected=(int(vp['pixelNumberY']),int(vp['pixelNumberX']))
        if frame.shape[-2:]!=expected:raise RuntimeError('Native frame/viewport orientation mismatch')
        if self.expected_viewport is not None and not self.same_viewport_geometry(vp,self.expected_viewport):
            raise RuntimeError('Acquisition viewport size/orientation/XY origin changed during the run')
        image_z=float(np.asarray(vp['translationUm']).reshape(3)[2])
        precise=live and validate_precise_live_coordinates(image_z,result,reply['snapshot'])
        raw_viewport=vp
        if precise and result.get('coordinateProof')=='native_raster_viewport_and_precise_focus_model_v1217':
            # Keep raw labels in the receipt, but anchor a new matched geometry
            # to the stable precise focus rather than a lagging display label.
            vp=dict(vp);origin=np.asarray(vp['translationUm'],float).reshape(3).copy()
            origin[2]=float(reply['snapshot']['modelSumUm']);vp['translationUm']=origin
            if result.get('coordinateLabelMismatchAccepted') and self.report:
                self.report(dict(action='live_z_label_offset',image_z_um=image_z,
                    model_z_um=float(origin[2]),difference_um=image_z-float(origin[2]),limit_um=.501))
        offset=float(image_z-reply['snapshot']['sumUm'])
        if not precise and self.viewport_z_offset is not None and abs(offset-self.viewport_z_offset)>.051:
            raise RuntimeError('Captured plane coordinate differs from the pinned native focus convention')
        return dict(pixels=frame,pixel_size_xy_um=[float(vp['widthUm'])/expected[1],float(vp['heightUm'])/expected[0]],
            channels=np.asarray(mat['channelNames']).reshape(-1).tolist(),z_um=float(reply['snapshot']['sumUm']),
            model_z_um=reply['snapshot'].get('modelSumUm'),image_z_um=image_z,result=result,viewport=vp,raw_viewport=raw_viewport)

    def _stack_targets(self,center_z,half,step):
        intervals=2*half/step
        if abs(intervals-round(intervals))>1e-7 or intervals<2:raise ValueError('Search range must contain an integer number of Z steps and >=3 planes')
        return np.asarray(center_z-half+np.arange(int(round(intervals))+1)*step,float)

    def recenter_stack_block(self,center_z,half,step):
        self._check()
        targets=self._stack_targets(center_z,half,step)
        if len(targets)+1>self.remaining_captures:
            return 'Too few captures remain for the recentered Z stack and verification.'
        if np.any(abs(targets-self.clearance['sum_z_origin_um'])>self.clearance['z_limit_um']+1e-8):
            return 'The recentered Z stack would exceed the original Z movement limit.'
        if not np.allclose(targets/self.z_resolution_um,np.round(targets/self.z_resolution_um),atol=1e-6,rtol=0):
            return 'The recentered Z stack is off the verified actuator grid.'
        snap=self._snapshot()
        axis,inactive=('objective','fastZ') if self.z_axis=='objective' else ('fastZ','objective')
        endpoints=targets[[0,-1]]-snap[inactive+'Um']
        lo,hi=snap.get(axis+'MinUm',np.nan),snap.get(axis+'MaxUm',np.nan)
        if not np.isfinite([lo,hi]).all() or endpoints[0]<lo-1e-8 or endpoints[1]>hi+1e-8:
            return 'The recentered Z stack would exceed the native focus bounds.'
        if self.clearance.get('operator_axis_limit_um')==200:
            if np.any(abs(endpoints-self.clearance[self.z_axis+'_global_origin_um'])>200+1e-8):
                return 'The recentered Z stack would exceed the original global focus bounds.'
        self._stage_snapshot()
        return None

    def acquire_stack(self,center,half,step):
        self._check()
        self._stage_snapshot(full=True)
        targets=self._stack_targets(center[2],half,step)
        if len(targets)+1>self.remaining_captures:raise RuntimeError('Not enough approved captures for this stack plus final verification')
        if np.any(abs(targets-self.clearance['sum_z_origin_um'])>self.clearance['z_limit_um']+1e-8):raise RuntimeError('Stack exceeds approved focus envelope')
        if not np.allclose(targets/self.z_resolution_um,np.round(targets/self.z_resolution_um),atol=1e-6,rtol=0):
            raise ValueError('Requested Z grid is below the verified actuator increment')
        snap=self._cached_live_snapshot() if self._fast_live() else None
        if snap is not None:
            selected,inactive=('objective','fastZ') if self.z_axis=='objective' else ('fastZ','objective')
            endpoints=targets[[0,-1]]-snap[inactive+'Um']
            if endpoints[0]<snap[selected+'MinUm']-.00001 or endpoints[1]>snap[selected+'MaxUm']+.00001:
                raise RuntimeError('Complete Z stack exceeds native focus bounds; no plane moved')
        if self.clearance.get('stack_acquisition') in ('native','native_owned_stack'):
            from .native_stack import acquire_native_stack
            return acquire_native_stack(self,targets,float(step))
        frames=[]
        for i,z in enumerate(targets):
            self._check()
            plane_started=time.monotonic()
            stage_started=self.stage_query_seconds
            if self.report:self.report(dict(action='sampling_plane',plane=i+1,planes=len(targets),target_z_um=float(z)))
            fast=self._fast_live()
            if fast:
                mode=self.mes.snapshot['hardwareMode']
                fast=mode['frameSeconds']*(mode['displayAverage']+1)<=getattr(self.mes,'combined_live_wait_limit_seconds',2)
            if fast:
                current=self.mes.snapshot['sumUm'];maximum=self.clearance['max_z_step_um']
                # Only the final known bounded move is combined with a read.
                # Large approaches retain verified intermediate focus moves.
                while abs(z-current)>maximum+.051:
                    self.focus_to_once(float(current+np.sign(z-current)*maximum));current=self.mes.snapshot['sumUm']
                frames.append(self.capture_frame(float(z)) if abs(z-current)>.051 else self.capture_frame())
            else:
                self.focus_to_once(float(z));frames.append(self.capture_frame())
            if self.report:self.report(dict(action='plane_sampled',plane=i+1,planes=len(targets),
                elapsedSeconds=time.monotonic()-plane_started,target_z_um=float(z),
                stageQuerySeconds=self.stage_query_seconds-stage_started))
        if any(f['channels']!=frames[0]['channels'] or f['pixels'].shape!=frames[0]['pixels'].shape for f in frames):raise RuntimeError('Frame channels/geometry changed during stack')
        self.last_step=float(step)
        return dict(pixels=np.stack([f['pixels'] for f in frames],axis=1),z_um=np.array([f['z_um'] for f in frames]),
            pixel_size_xy_um=frames[0]['pixel_size_xy_um'],channels=frames[0]['channels'],viewport=frames[0]['viewport'])

    def move_xy_image_delta_once(self,dx,dy):
        self._check();delta=-np.linalg.solve(self.matrix,np.array([dx,dy],float))
        self._snapshot();state=self._stage_snapshot();current=np.array([state[i]['position_um'] for i in (1,2)])
        if not np.isfinite(delta).all() or np.any(abs(current+delta-self.stage_origins)>self.clearance['stage_limits_um']):raise RuntimeError('XY correction exceeds approved envelope')
        active=np.abs(delta)>=self.clearance['stage_resolution_um']
        # The verified native completion tolerance is one encoder count. Reserve
        # that margin rather than assuming a boundary target settles exactly.
        safe_limits=np.asarray(self.clearance['stage_limits_um'])-self.clearance['stage_resolution_um']
        if np.any(np.abs(current+delta-self.stage_origins)[active]>safe_limits[active]):
            raise RuntimeError('XY target leaves no one-count settling margin inside the approved envelope')
        targets=current+delta
        for i in (1,2):
            for _ in range(128):
                self._check();self._snapshot();fresh=self._stage_snapshot()
                positions=np.array([fresh[j]['position_um'] for j in (1,2)])
                if np.any(abs(positions-self.stage_origins)>self.clearance['stage_limits_um']):
                    raise RuntimeError('Stage moved outside the accepted cumulative envelope')
                remaining=float(targets[i-1]-positions[i-1])
                if abs(remaining)<=self.clearance['stage_resolution_um']+1e-8:break
                request=float(np.clip(remaining,-self.clearance['max_xy_step_um'],self.clearance['max_xy_step_um']))
                # Each completed quantized move is checked by the native backend.
                # An exception exits immediately; no uncertain request is repeated.
                if self.report:self.report(dict(action='moving_stage_channel',channel=i,step_um=request,target_um=float(targets[i-1]),remaining_um=remaining))
                completed=self.stage.move(i,request)
                self.expected_stage=np.array([completed[j]['position_um'] for j in (1,2)])
                self.live_sample_not_before=None # A prior Z deadline cannot certify frames after XY motion.
                if self.report:self.report(dict(action='stage_step_verified',channel=i,position_um=float(completed[i]['position_um'])))
            else:raise RuntimeError('Finite planned XY correction did not reach one-count tolerance')

    def verify_frame(self,reference,frame,target):
        # XY is measured from a NEW frame; Z uses the last acquired maximum's
        # offset from the search center and verified native placement. This is not
        # independent axial metrology or an unattended safety certification.
        measure=reference['measure_pair'];r=measure(reference,frame)
        z_error=frame['z_um']-target[2]
        # User acceptance is the measured best-plane offset, without an extra
        # sampling/peak-shape veto. Native placement remains separately checked.
        z_residual=self.accepted_stack_z_residual_um
        tolerance=reference['tolerance_um']+1e-8
        valid=r['valid'] and z_residual is not None and abs(z_residual)<=tolerance and abs(z_error)<=tolerance
        viewport={k:v.tolist() if isinstance(v,np.ndarray) else v for k,v in frame['viewport'].items()}
        self.roi_verification_geometry=dict(currentViewport=viewport,referenceOffsetXY_um=r['residual_xy_um'],
            focusSumUm=frame['z_um'],captureResult=frame['result'])
        return dict(valid=bool(valid),xy_valid=bool(r['valid']),residual_xyz_um=[*r['residual_xy_um'],z_residual],
            focusPlacementErrorUm=float(z_error),
            z_sampling_um=self.last_step,axialValidation='best sampled offset + native focus placement; no independent metrology')


def resample_reference(reference_cyx,reference_pitch_xy,current_shape_yx,current_pitch_xy):
    """Same orientation/FOV extent only. Physical pixel centers, not raw resize."""
    a=np.asarray(reference_cyx);old=np.asarray(reference_pitch_xy,float);new=np.asarray(current_pitch_xy,float)
    if a.ndim!=3 or not np.isfinite(a).all() or old.shape!=(2,) or new.shape!=(2,) or np.any(old<=0) or np.any(new<=0):raise ValueError('Invalid calibrated image grid')
    new_h,new_w=current_shape_yx
    if not np.allclose([a.shape[2]*old[0],a.shape[1]*old[1]],[new_w*new[0],new_h*new[1]],rtol=1e-5):
        raise ValueError('Different FOV extents require a verified viewport-transform adapter')
    yy,xx=np.meshgrid((np.arange(new_h)+.5)*new[1]/old[1]-.5,(np.arange(new_w)+.5)*new[0]/old[0]-.5,indexing='ij')
    return np.stack([ndimage.map_coordinates(channel.astype(float),[yy,xx],order=1,mode='nearest') for channel in a])
