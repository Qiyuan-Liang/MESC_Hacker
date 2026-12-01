"""Lazy supervised Match FOV integration with immutable, single-use clearance.

Mandatory: Do not modify ANY existing MES program, code, or installation file.
Importing/assembling services never loads a driver. An explicitly approved finite
run owns existing MES plus the official Thorlabs SDK. No approval restoration,
automatic retry/return, illumination setter or unvalidated AO-XY fallback.
Private run/intent/report JSON files are owned by this module.
"""
from pathlib import Path
from importlib.util import spec_from_file_location,module_from_spec
import json
import math
import time
import threading
import uuid

import numpy as np
from scipy.io import loadmat
from scipy.spatial.transform import Rotation

from .native_rig import NativeRig
from .metric_grid import common_metric_images
from .services import assemble_services
from .recovery import ExternalActuatorChange
from .mode_check import require_ao2p,ModeChangeRequired,PreflightModeChangeRequired
from .geometry_preflight import require_supported_reference,ReferenceGeometryRequired
from mesc_reader_app.models import CancelledError

ROOT=Path(__file__).resolve().parents[1]
CLEARANCE=ROOT/'fov_motion/runtime/match_fov_clearance.json'
CALIBRATION=ROOT/'fov_motion/runtime/spleen_direction_20261113_b/optical_direction_calibration_draft.json'


def load(relative,name):
    spec=spec_from_file_location(name,ROOT/relative);m=module_from_spec(spec);spec.loader.exec_module(m);return m


def release_live_owner(mes,timeout=15):
    """Stop only the pinned Live once; discard local state only after Stopped.

    Uses no focus fields, tab controls, acquisition settings or motion command.
    An unverified prior result stays in the immutable audit and is not replayed.
    """
    status=mes.release_status()
    if not status['snapshot']['stopped']:
        if not status['snapshot'].get('liveOwned'):return None
        if not status.get('stopSent'):mes.stop_live()
        deadline=time.monotonic()+timeout
        while time.monotonic()<deadline:
            status=mes.release_status()
            if status['snapshot']['stopped']:break
            time.sleep(.05)
        else:return None
    mes.release_idle()
    return status


def read_clearance(allow_successful_run=False):
    if not CLEARANCE.is_file():raise ValueError('No current run clearance; only the earlier ±2 µm direction test was approved')
    c=json.loads(CLEARANCE.read_text(encoding='utf-8'))
    if c.get('approved') is not True:raise ValueError('The ±20 µm live-run plan is awaiting operator clearance')
    if c.get('scope')!='supervised_match_fov' or not isinstance(c.get('id'),str) or not c['id'].isalnum():raise ValueError('Invalid run clearance identity')
    numbers=[c['expires_at'],c['z_limit_um'],c['max_z_step_um'],*c['stage_limits_um'],*c['stage_origins_um'],c['objective_origin_um'],c['ao_origin_um']]
    if not np.isfinite(numbers).all() or not 0<c['expires_at']-time.time()<=1801:raise ValueError('Run clearance expired or has invalid values')
    axis_limit=200 if c.get('operator_axis_limit_um')==200 else 2
    z_limit=200 if c.get('operator_axis_limit_um')==200 else 20
    if not 0<c['z_limit_um']<=z_limit or not 0<c['max_z_step_um']<=4 or len(c['stage_limits_um'])!=2 or not all(0<x<=axis_limit for x in c['stage_limits_um']):
        raise ValueError('Run exceeds its explicitly accepted per-axis prototype bounds')
    if c.get('operator_axis_limit_um')==200 and (not all(k in c for k in ('objective_global_origin_um','ao_global_origin_um')) or not np.isfinite([c['objective_global_origin_um'],c['ao_global_origin_um']]).all()):
        raise ValueError('Original global focus origins must stay pinned across trials')
    if isinstance(c['capture_budget'],bool) or not isinstance(c['capture_budget'],int) or not 1<=c['capture_budget']<=61:raise ValueError('Invalid finite capture budget')
    if len(c['stage_origins_um'])!=2:raise ValueError('Two accepted stage origins required')
    if 'stage_start_um' in c and (len(c['stage_start_um'])!=2 or not np.isfinite(c['stage_start_um']).all()):raise ValueError('Two finite pinned current stage positions required')
    marker=CLEARANCE.parent/('clearance_consumed_'+c['id']+'.json')
    if marker.exists():
        if not allow_successful_run or c.get('operator_axis_limit_um')!=200:
            raise ValueError('This run clearance was already consumed; reconcile its report before another run')
        # A NEW deliberate Run may reuse the same current operator scope only
        # after exact successful, idle completion. No failure/unknown restart.
        matches=[]
        for path in (ROOT/'fov_motion/runtime').glob('match_run_*/result.json'):
            try:r=json.loads(path.read_text())
            except (OSError,ValueError):continue
            if r.get('clearanceId')==c['id'] and r.get('referenceHandle')==c['reference']:matches.append((path,r))
        if len(matches)!=1:raise ValueError('Previous run has no unique reconciled success; no automatic restart')
        path,r=matches[0];native=r.get('nativeFocusFinal',{});stage=r.get('rawStageFinalPositionUm',{})
        if r.get('state')!='matched' or r.get('requiresHardwareReconciliation') is not False or native.get('stopped') is not True or not all(str(i) in stage for i in (1,2)):
            raise ValueError('Previous run did not finish with verified idle owners; reconcile it first')
        current=[native.get('objectiveUm'),native.get('fastZUm'),stage['1'],stage['2']]
        try:finite=np.isfinite(np.asarray(current,dtype=float)).all()
        except (ValueError,TypeError):finite=False
        if not finite:raise ValueError('Previous successful position is invalid')
        c=dict(c,id=uuid.uuid4().hex,objective_origin_um=current[0],ao_origin_um=current[1],stage_start_um=current[2:],
            prepared_from_success=str(path),previous_clearance_id=c['id'])
        marker=CLEARANCE.parent/('clearance_consumed_'+c['id']+'.json')
    return c,marker


def calibration_path(c):
    if not c.get('calibration_file'):return CALIBRATION
    path=Path(c['calibration_file']).resolve()
    if not path.is_relative_to(ROOT/'fov_motion/runtime') or path.name!='calibration.json':raise ValueError('Calibration must be a private project proof')
    return path


def focus_plan_at_current_pose(c,snapshot,half_range,z_axis):
    """Explicit Run accepts a fresh search center inside UNCHANGED global bounds."""
    if not snapshot['stopped']:raise ValueError('MES is not stopped')
    if c.get('operator_axis_limit_um')!=200:
        if abs(snapshot['objectiveUm']-c['objective_origin_um'])>.051 or abs(snapshot['fastZUm']-c['ao_origin_um'])>.051:
            raise ValueError('Focus differs from the accepted small-travel plan')
        return c
    if abs(snapshot['objectiveUm']-c['objective_global_origin_um'])>200 or abs(snapshot['fastZUm']-c['ao_global_origin_um'])>200:
        raise ValueError('Current focus exceeds the original global envelope')
    selected='objective' if z_axis=='objective' else 'ao'
    origin=snapshot['objectiveUm'] if selected=='objective' else snapshot['fastZUm']
    remaining=200-abs(origin-c[selected+'_global_origin_um'])
    if half_range>min(c['z_limit_um'],remaining):raise ValueError('Search exceeds remaining travel in the original global envelope')
    return dict(c,objective_origin_um=snapshot['objectiveUm'],ao_origin_um=snapshot['fastZUm'],z_limit_um=min(c['z_limit_um'],remaining))


def native_test_reference(expected_id,record_file=None):
    folder=ROOT/'fov_motion/runtime/spleen_direction_20261113_b'
    from .native_reference import read_reference
    return read_reference(record_file or folder/'baseline_result.json',expected_id)


def lazy_services(reference_handle,identities=None,operator_managed=False,reference_plane_index0=None,
                  reference_loader=None):
    """Safe assembly for the GUI. Driver construction occurs only in run()."""
    owners={};release_evidence={}
    operator_origins={};run_lock=threading.Lock()
    def supports(routes):
        if routes.get('xy')!='thorlabs' or routes.get('z') not in ('objective','ao') or not reference_handle:return False
        try:
            if operator_managed:
                from .operator_plan import calibration_file
                return calibration_file().is_file()
            c,_=read_clearance(allow_successful_run=True)
            return c.get('reference')==reference_handle and routes['z'] in c.get('allowed_z_routes',['objective','ao']) and calibration_path(c).is_file()
        except (ValueError,OSError,KeyError):return False
    def readiness_text():
        try:
            if operator_managed:
                if owners:return 'Run first checks and releases the previous operation. New acquisition starts only after exact reconciliation.'
                from .operator_plan import calibration_file
                calibration_file()
                return 'Operator test: Run acquires new frames and moves the selected actuators. Current pose, profile and limits are checked before motion.'
            c,_=read_clearance(allow_successful_run=True)
            if c.get('reference')!=reference_handle:return 'Live run unavailable: clearance pins a different reference.'
            return 'Scoped live run available until '+time.strftime('%H:%M:%S',time.localtime(c['expires_at']))+'. Reference, current pose, profile and original bounds are checked before motion.'
        except Exception as exc:return 'Live run unavailable: '+str(exc)
    def close():
        mes=owners.get('mes');stage=owners.get('stage')
        if mes and not mes.token:mes.close();owners.pop('mes',None);mes=None
        if stage and stage.h<0:stage.close();owners.pop('stage',None);stage=None
        retired = False
        mes_closed = False
        stale_connection = False
        if mes:
            old_pid = (mes.snapshot or {}).get('matlabPid')
            try:
                if getattr(mes,'fast_live',False):
                    # Cleanup is task-state only: it must work after the user
                    # changes tabs, collapses Focusing, or moves a disabled XY
                    # channel. Reconcile before deciding whether Stop is needed.
                    status=release_live_owner(mes)
                    if status is None:return False
                elif getattr(mes,'snapshot',None) and mes.snapshot.get('liveOwned'):
                    stopped = mes.stop_live()
                    if stopped and stopped.get('pending'):
                        mes.wait(timeout=15)
                    status=mes.status()
                else:status=mes.status()
            except Exception as original:
                mes_closed = str(original).startswith(('MESBridge:NoMatlab:', 'MESLIVE:NotRunning:'))
                if str(original).startswith('MESZ5:Connection:'):
                    # Same exclusive Python lease, fresh passive inspection.
                    # Never detach another token or clear an unknown action.
                    current = mes.inspect_readiness()
                    fresh = current.get('snapshot', {})
                    stale_connection = (fresh.get('stopped') is True and
                        fresh.get('focusReadbackCoherent') is True and
                        fresh.get('matlabPid') == old_pid and
                        not current.get('pending') and not current.get('uncertain'))
                    if not stale_connection:raise original
                if not mes_closed and not stale_connection:
                    if not old_pid or str(original).startswith(('MESBridge:SessionCount:', 'MESBridge:AutomationUnavailable:')):
                        raise
                    from control_v5.verify_retired_match_owner import verify_replacement
                    try:
                        verify_replacement(old_pid)
                    except Exception:
                        raise original from None
                    retired = True
            else:
                if (not getattr(mes,'fast_live',False) and (status.get('pending') or status.get('uncertain'))) or not status['snapshot']['stopped']:return False
        if stage and not mes_closed:
            state=stage.snapshot()
            if any(p['status']&0x2F0 for p in state.values()):return False
        if mes:
            release_evidence.update(nativeState=status['snapshot'].get('state','Stopped' if status['snapshot'].get('stopped') else 'unknown') if not (mes_closed or retired or stale_connection) else 'session_absent_or_reconciled',
                nativeStopped=bool(status['snapshot'].get('stopped')) if not (mes_closed or retired or stale_connection) else None)
            if not retired and not mes_closed and not stale_connection and mes.token:
                mes.detach()
            mes.close();owners.pop('mes',None)
        if stage:stage.close();owners.pop('stage',None)
        return True
    def check_connections():
        if owners:
            r=dict(connectionsRetained=True,checkedAt=time.time(),hardwareCommandsSent=False)
            if owners.get('mes'):r['mes']=owners['mes'].status()
            if owners.get('stage'):r['stageSnapshot']=owners['stage'].snapshot()
            return r
        return load('fov_motion/inspect_runtime.py','match_read_only_check').inspect()
    def execute(settings,routes,cancel,report,options):
        release_evidence.clear()
        wanted=options.get('channels',['UG'])
        if len(wanted)!=1:raise ValueError('Select exactly one alignment channel; no hardware connected')
        options=dict(options,channels=list(wanted))
        if not supports(routes):raise RuntimeError(readiness_text()+'; selected route must be validated, with no fallback')
        if operator_managed:
            from .operator_plan import intent
            c=intent(settings,reference_handle,routes,options)
            marker=ROOT/'fov_motion/runtime'/('clearance_consumed_'+c['id']+'.json')
        else:c,marker=read_clearance(allow_successful_run=True)
        settings.validate()
        if settings.initial_z_half_range_um>c['z_limit_um']:raise ValueError('Starting search exceeds approved Z travel')
        if settings.max_iterations>c.get('maximum_iterations',5):raise ValueError('Requested iterations exceed the accepted run plan')
        calibration=json.loads(calibration_path(c).read_text())
        if calibration.get('nativeOrientation')!='XY' or calibration.get('directionValidated') is not True:
            raise ValueError('Screenshot-verified native XY image convention/direction model is missing')
        if calibration.get('stage_usb_serial')!=c['stage_usb_serial'] or calibration.get('stage_models')!=c['stage_models']:
            raise ValueError('Calibration device identities differ from the accepted run')
        if calibration.get('pairedHeldOutErrorUm',math.inf)>settings.tolerance_um:raise ValueError('Requested tolerance is tighter than the validated small-travel direction check')
        if reference_loader is not None:
            report(dict(action='loading_reference_read_only',handle=reference_handle))
            reference=reference_loader()
        elif reference_handle.startswith('capture:'):reference=native_test_reference(reference_handle.split(':',1)[1],c.get('reference_record_file'))
        else:
            from mesc_reader_app.match_reference import fetch_reference
            report(dict(action='loading_reference_read_only',handle=reference_handle))
            kwargs=dict(expected=identities)
            if reference_plane_index0 is not None:kwargs['plane_index0']=reference_plane_index0
            reference=fetch_reference(reference_handle,**kwargs)
        selection=reference.get('identity',{}).get('selection')
        if selection:report(dict(action='reference_plane_pinned',selection={k:selection[k] for k in ('kind','planeIndex0','planeNumber1','planeCenterXYZ_um','stepUm')}))
        if any(n not in reference['channels'] for n in options.get('channels',[])):
            raise ValueError('Selected alignment channel is absent from the reference; no hardware connected')
        require_supported_reference(reference)
        native=options.get('acquisition','live')=='native'
        c=dict(c,stack_acquisition='native_owned_stack' if native else 'native_live')
        if cancel.is_set():raise RuntimeError('Cancelled before hardware connection')
        with marker.open('x',encoding='utf-8') as f:
            json.dump(dict(clearanceId=c['id'],time=time.time(),intent='one finite supervised run',routes=routes),f)
        if c.get('prepared_from_success'):
            # Persist only on this deliberate invocation, never from supports()
            # or window opening. The original expiry/global origins are retained.
            CLEARANCE.write_text(json.dumps(c,indent=2,allow_nan=False),encoding='utf-8')
        directory=ROOT/'fov_motion/runtime'/('match_run_'+uuid.uuid4().hex);directory.mkdir()
        events=[];iteration_context=[0,1]
        def audit(event):
            if event.get('action')=='acquiring_stack':iteration_context[:]=[event['iteration'],event.get('attempt',1)]
            if event.get('action')=='depth_profile':
                with (directory/'depth_profiles.jsonl').open('a',encoding='utf-8') as f:f.write(json.dumps(event)+'\n')
                (directory/f'iteration_{iteration_context[0]}_attempt_{iteration_context[1]}_profile.json').write_text(json.dumps(event),encoding='utf-8')
            if event.get('action')=='overlay':
                np.savez(directory/'last_overlay.npz',reference=event['reference'],current=event['current'],
                    channels=np.asarray(event['channels']),pixel_size_xy_um=event['pixel_size_xy_um'],
                    shiftYX_px=event.get('shiftYX_px',[0.,0.]),origin_xy_um=event.get('origin_xy_um',[0.,0.]))
                np.savez(directory/f'iteration_{iteration_context[0]}_attempt_{iteration_context[1]}_overlay.npz',reference=event['reference'],current=event['current'],
                    channels=np.asarray(event['channels']),pixel_size_xy_um=event['pixel_size_xy_um'],shiftYX_px=event.get('shiftYX_px',[0.,0.]),origin_xy_um=event.get('origin_xy_um',[0.,0.]))
            if event.get('action') not in ('overlay','depth_profile'):
                events.append(event)
                with (directory/'events.jsonl').open('a',encoding='utf-8') as f:f.write(json.dumps(dict(time=time.time(),**event))+'\n')
            report(event)
        result=None
        try:
            audit(dict(action='connecting_existing_mes'))
            mes=load('control_v5/controller.py','live_match_mes').MesController(
                dispatcher_name='mes_native_stack_1132.m' if native else 'mes_live_readout_1217.m')
            owners['mes']=mes
            try:
                reply=mes.connect();snap=reply['snapshot'];require_ao2p(snap)
            except Exception as exc:
                if isinstance(exc,ModeChangeRequired) or 'MESLIVE:ModeRequired' in str(exc):raise PreflightModeChangeRequired(str(exc)) from exc
                raise
            if reply.get('pending') or reply.get('uncertain'):raise RuntimeError('MES operation is pending/uncertain')
            if operator_managed:
                if not snap['stopped']:raise RuntimeError('Stop Live/recording in MES before starting Match FOV')
                if 'objective' not in operator_origins:
                    operator_origins.update(objective=snap['objectiveUm'],ao=snap['fastZUm'])
                c.update(objective_origin_um=snap['objectiveUm'],ao_origin_um=snap['fastZUm'],
                    objective_global_origin_um=operator_origins['objective'],ao_global_origin_um=operator_origins['ao'])
                c['native_profile_json']=mes._call('inspect_profile')['profileJSON']
            c=focus_plan_at_current_pose(c,snap,settings.initial_z_half_range_um,routes['z'])
            approval=mes._call('authorize_run',dict(scope='supervised_match_fov',axis=routes['z'],
                maximumDeltaUm=c['z_limit_um'],maximumStepUm=c['max_z_step_um'],captureBudget=c['capture_budget'],
                maximumExternalRestarts=c.get('max_external_restarts',0),
                objectiveOriginUm=c['objective_origin_um'],aoOriginUm=c['ao_origin_um'],expiresAtUnix=c['expires_at'],
                globalObjectiveOriginUm=c.get('objective_global_origin_um',c['objective_origin_um']),globalAOOriginUm=c.get('ao_global_origin_um',c['ao_origin_um']),
                expectedProfileJSON=c['native_profile_json']))
            (directory/'native_approval.json').write_text(json.dumps(approval,indent=2),encoding='utf-8')
            audit(dict(action='mes_connected',connections='MES: connected/stopped, profile pinned | Thorlabs: not yet connected'))
            audit(dict(action='connecting_thorlabs_stage'))
            stage=load('stage_xy/controller.py','live_match_stage').Controller(travel_limit_um=max(c['stage_limits_um']));owners['stage']=stage
            stage.cancel = cancel
            devices=[d for d in stage.devices() if d['serial']==c['stage_usb_serial'] and d['port']=='COM12']
            if len(devices)!=1:raise RuntimeError('Approved Thorlabs device identity is absent or ambiguous')
            stage.connect(devices[0]);state=stage.snapshot()
            if operator_managed:
                if 'stage' not in operator_origins:operator_origins['stage']=[state[i]['position_um'] for i in (1,2)]
                c.update(stage_origins_um=list(operator_origins['stage']),stage_start_um=[state[i]['position_um'] for i in (1,2)])
            accepted_start=c.get('stage_start_um',c['stage_origins_um'])
            if any(state[i]['model']!=c['stage_models'][str(i)] for i in (1,2)):
                raise RuntimeError('Stage identity changed')
            if any(state[i]['status']&(0x2F0|0xF) or state[i]['pnp']!=0 or state[i]['enabled']!=1 for i in (1,2)):
                raise RuntimeError('Stage is not stationary, healthy and already enabled')
            if c.get('operator_axis_limit_um')==200:
                if any(abs(state[i]['position_um']-c['stage_origins_um'][i-1])>c['stage_limits_um'][i-1] for i in (1,2)):
                    raise RuntimeError('Current stage exceeds original global envelope')
                c['stage_start_um']=[state[i]['position_um'] for i in (1,2)]
            elif any(abs(state[i]['position_um']-accepted_start[i-1])>.25 for i in (1,2)):
                raise RuntimeError('Stage identity/starting position changed; do not silently adopt another origin')
            (directory/'accepted_plan.json').write_text(json.dumps(c,indent=2,allow_nan=False),encoding='utf-8')
            audit(dict(action='current_pose_accepted_within_original_bounds',objective_um=c['objective_origin_um'],ao_um=c['ao_origin_um'],stage_um=c.get('stage_start_um',accepted_start),original_global_limits_unchanged=True))
            audit(dict(action='stage_connected',connections='MES: connected/stopped | Thorlabs: connected/stationary | Z route: '+routes['z']))
            scope=dict(c,sum_z_origin_um=c['objective_origin_um']+c['ao_origin_um'],remaining_captures=c['capture_budget'],
                profile_pinned=True,validated_z_routes=['objective','ao'],tolerance_um=settings.tolerance_um)
            rig=NativeRig(mes,stage,calibration,'XY',scope,z_axis=routes['z'],report=audit,cancel=cancel)
            if not native:
                audit(dict(action='starting_native_live'))
                live=mes.start_live()
                if not live['snapshot'].get('liveOwned'):
                    raise RuntimeError('MES did not confirm the requested native Live operation')
                audit(dict(action='live_sampling_timing',**{k:live['snapshot']['hardwareMode'][k] for k in
                    ('frameSeconds','displayAverage','movementSeconds','planeIntervalSeconds','timingSource') if k in live['snapshot']['hardwareMode']}))
            else:audit(dict(action='native_stack_experimental',reason='Native sequencer selected; creates a recording and restores stack settings after verified completion.'))
            audit(dict(action='baseline_capture_and_geometry_check'))
            while True:
                try:first=rig.capture_frame();break
                except ExternalActuatorChange as change:
                    audit(dict(action='baseline_discarded_external_move',reason=str(change)))
                    rig.recover_external_change(change)
            native_q=np.asarray(first['viewport']['rotationQuaternion']).reshape(4)[[1,2,3,0]]
            if not np.allclose(native_q,[0,0,0,1]) and not np.allclose(native_q,[0,0,0,-1]):
                raise RuntimeError('Current viewport differs from the axis-aligned direction calibration')
            if (Rotation.from_quat(reference['rotation_xyzw']).inv()*Rotation.from_quat(native_q)).magnitude()>1e-6:
                raise RuntimeError('Reference/current rotations differ; no verified rotation adapter')
            vp=first['viewport'];current_stage=stage.snapshot()
            initial_delta=np.array([current_stage[i]['position_um'] for i in (1,2)])-rig.stage_origins
            rig.world_xy_origin=np.asarray(vp['translationUm']).reshape(3)[:2]+[vp['widthUm']/2,vp['heightUm']/2]+rig.matrix@initial_delta
            rig.expected_viewport=vp;rig.viewport_z_offset=float(np.asarray(vp['translationUm']).reshape(3)[2]-first['z_um'])
            common_metric_images(reference['pixels'],first['pixels'],reference['pixel_size_xy_um'],first['pixel_size_xy_um'])
            reference['rotations_verified']=True
            result=assemble_services(rig,reference)['run'](settings,routes,cancel,audit,options)
            result['clearanceId']=c['id'];result['referenceHandle']=reference_handle
            result['expiresAt']=c['expires_at']
            result['runDirectory']=str(directory)
            result['registeredFovCoordinateFrame']='Initial MES viewport XY plus calibrated stage displacement; native objective+AO Z, all in reported micrometers'
            final_stage = stage.snapshot()
            result['rawStageFinalPositionUm']={str(i):p['position_um'] for i,p in final_stage.items()}
            result['rawStageFinalCounts']={str(i):p['encoder'] for i,p in final_stage.items()}
            result['nativeFocusFinal']=mes.snapshot
            if result.get('state')=='matched' and hasattr(rig,'roi_verification_geometry') and 'identity' in reference:
                result['roiRelocationEvidence']=dict(rig.roi_verification_geometry,oldViewport=reference['identity']['viewport'],
                    sourceFrame=reference['identity'].get('sourceFrame',{}))
            result['stageAuditFile']=str(stage.audit_path)
            return result
        except Exception as exc:
            (directory/'error.json').write_text(json.dumps(dict(error=str(exc),noAutomaticRetry=True,events=events),indent=2),encoding='utf-8')
            raise
        finally:
            # Release only a reconciled idle owner. Uncertain owners remain held
            # for read-only status/operator intervention rather than being replayed.
            try:
                owner = owners.get('mes')
                released = False if owner and owner.token and getattr(owner,'transport_timed_out',False) else close()
                if result is not None:
                    result['requiresHardwareReconciliation']=not released
                    result['cleanupEvidence']=dict(release_evidence,connectionsReleased=released)
                if released:report(dict(action='connections_released',connections='MES / Thorlabs: released; native applications left running'))
                else:report(dict(action='hardware_state_unresolved',reason='Owner retained; use native controls/read-only reconciliation'))
            except Exception as exc:
                if result is not None:
                    result['requiresHardwareReconciliation']=True
                    result['cleanupEvidence']=dict(release_evidence,connectionsReleased=False,error=str(exc))
                report(dict(action='hardware_state_unresolved',reason=str(exc)))
            if result is not None:(directory/'result.json').write_text(json.dumps(result,indent=2,allow_nan=False),encoding='utf-8')
    def run(*args,**kwargs):
        if not run_lock.acquire(blocking=False):raise RuntimeError('Match FOV is already running; commands are not queued')
        try:
            if owners and not close():
                raise RuntimeError('The previous MES operation is still active or its outcome is unresolved.')
            return execute(*args,**kwargs)
        except CancelledError:
            return dict(state='cancelled',hardwareConvergenceVerified=False)
        except Exception as exc:
            if isinstance(exc,ReferenceGeometryRequired):
                args[3](dict(action='reference_geometry_required',reason=str(exc)))
                return dict(state='reference_geometry_required',hardwareConvergenceVerified=False,reason=str(exc))
            if isinstance(exc,PreflightModeChangeRequired):
                args[3](dict(action='mode_change_required',reason=str(exc)))
                return dict(state='mode_change_required',hardwareConvergenceVerified=False)
            raise
        finally:run_lock.release()
    def validate_plan(settings,routes,options):
        if operator_managed:
            from .operator_plan import intent
            intent(settings,reference_handle,routes,options)
    return dict(reference_handle=reference_handle,reference_plane_index0=reference_plane_index0,supports=supports,run=run,validate_plan=validate_plan,
        has_retained_owner=lambda: bool(owners),
        close=lambda:False if run_lock.locked() else close(),check_connections=check_connections,readiness_text=readiness_text)
