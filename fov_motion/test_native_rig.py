"""Native integration tests with fake controllers and private synthetic frames.

Mandatory: Do not modify ANY existing MES program, code, or installation file.
No real SDK, MATLAB session, movement, capture or illumination is used.
"""
import time
import numpy as np
import pytest

from fov_motion.native_rig import NativeRig,resample_reference
from fov_motion.recovery import ExternalActuatorChange


class Mes:
    def __init__(self):self.z=-100.;self.ao=0.;self.moves=[]
    def status(self):return dict(snapshot=dict(objectiveUm=self.z,fastZUm=self.ao,sumUm=self.z+self.ao,stopped=True),pending=[],uncertain=False)
    def focus_relative(self,axis,delta):
        self.moves.append((axis,delta))
        if axis=='objective':self.z+=delta
        else:self.ao+=delta
    def wait(self,**kwargs):return self.status()
    def _call(self,command,parameters):
        assert command=='accept_external_pose'
        return self.status()


class Stage:
    def __init__(self):self.pos=[0.,0.];self.moves=[]
    def snapshot(self):return {i+1:dict(position_um=p) for i,p in enumerate(self.pos)}
    def move(self,slot,delta):self.moves.append((slot,delta));self.pos[slot-1]+=delta;return self.snapshot()


def rig(axis='objective'):
    return NativeRig(Mes(),Stage(),dict(imageShiftPerActuatorUm=[[0,-1],[1,0]],validatedForActuation=True),'YX',
        dict(stage_origins_um=[0,0],stage_limits_um=[2,2],sum_z_origin_um=-100,z_limit_um=2,
             approved=True,expires_at=time.time()+60,profile_pinned=True,remaining_captures=10,
             max_z_step_um=1,max_xy_step_um=1,stage_resolution_um=.212),z_axis=axis)


def test_focus_routes_split_known_target_and_preserve_unselected_axis():
    for axis in ('objective','ao'):
        r=rig(axis);r.focus_to_once(-98.)
        assert r.mes.moves==[(axis,1.),(axis,1.)]
        assert r.position_xyz_um()[2]==-98.
        assert r.mes.ao==(0 if axis=='objective' else 2)


def test_ten_um_spaced_live_planes_use_only_bounded_focus_increments():
    r=rig();r.clearance.update(z_limit_um=40,max_z_step_um=4)
    r.remaining_captures=20
    r.capture_frame=lambda:dict(pixels=np.zeros((1,16,16)),channels=['UG'],
        z_um=r.mes.z+r.mes.ao,pixel_size_xy_um=[1,1],viewport={})
    stack=r.acquire_stack([0,0,-100],10,10)
    np.testing.assert_allclose(stack['z_um'],[-110,-100,-90])
    assert max(abs(delta) for _,delta in r.mes.moves)<=4
    assert not r.stage.moves


def test_bounds_rejected_before_focus_or_stack_capture():
    r=rig()
    with pytest.raises(RuntimeError,match='envelope'):r.focus_to_once(-97.)
    r.remaining_captures=20
    with pytest.raises(RuntimeError,match='envelope'):r.acquire_stack([0,0,-100],20,4)
    assert r.mes.moves==[]


def test_recenter_preflights_entire_native_range_and_capture_budget():
    r=rig('ao');status=r.mes.status
    def readback():
        reply=status();reply['snapshot'].update(fastZMinUm=-.5,fastZMaxUm=2)
        return reply
    r.mes.status=readback
    assert 'native focus bounds' in r.recenter_stack_block(-100,1,1)
    assert r.recenter_stack_block(-99,1,1) is None
    r.remaining_captures=3
    assert 'Too few captures' in r.recenter_stack_block(-99,1,1)
    assert r.mes.moves==[] and r.stage.moves==[]


def test_native_capture_rejects_a_finished_frame_for_a_different_request():
    r=rig();r.clearance['stack_acquisition']='native_capture_planes'
    r.mes.capture=lambda:dict(id='current-request')
    r.mes.wait=lambda **kwargs:dict(r.mes.status(),lastResult=dict(id='previous-request',finished=True,
        imageFile='unused.mat',provenance='pinned_native_raster_capture_result'))
    with pytest.raises(RuntimeError,match='does not identify this native raster request'):
        r.capture_frame()
    assert not r.capture_history


def test_live_sampler_waits_for_average_plus_one_frames_and_rechecks_pose(monkeypatch):
    from fov_motion import native_rig
    r=rig();r.clearance['stack_acquisition']='native_live'
    clock=[0.];events=[]
    monkeypatch.setattr(native_rig.time,'monotonic',lambda:clock[0])
    monkeypatch.setattr(native_rig.time,'sleep',lambda dt:clock.__setitem__(0,clock[0]+dt))
    original=r.mes.status
    def status():
        reply=original();reply['snapshot'].update(stopped=False,liveOwned=True,
            hardwareMode=dict(frameSeconds=.635,displayAverage=3))
        r.mes.snapshot=reply['snapshot'];events.append(('status',clock[0]))
        return reply
    r.mes.status=status
    def sample():
        events.append(('sample',clock[0]));raise RuntimeError('sample reached')
    r.mes.sample_live=sample
    with pytest.raises(RuntimeError,match='sample reached'):r.capture_frame()
    assert events[-1][0]=='sample' and events[-1][1]>=2.54
    assert events[-2][0]=='status' and events[-2][1]>=2.54
    assert not r.mes.moves


def test_image_center_correction_uses_negative_inverse_feature_motion():
    r=rig();r.live_sample_not_before=123.;r.move_xy_image_delta_once(1.,0.)
    assert r.stage.moves==[(2,1.)]
    assert r.live_sample_not_before is None
    np.testing.assert_allclose(r.position_xyz_um(),[1,0,-100])


def test_pixel_center_resampling_preserves_physical_coordinates():
    a=np.broadcast_to((np.arange(10)+.5)*.5,(1,8,10))
    b=resample_reference(a,[.5,.5],(4,5),[1.,1.])
    np.testing.assert_allclose(b[0,1],np.arange(5)+.5)
    with pytest.raises(ValueError,match='extents'):resample_reference(a,[.5,.5],(4,6),[1,1])


def test_draft_calibration_never_allows_position_or_motion():
    r=rig();r.calibration['validatedForActuation']=False
    with pytest.raises(RuntimeError,match='Calibration'):r.focus_to_once(-99)
    assert r.mes.moves==[]


def test_one_encoder_count_margin_is_reserved_near_stage_limit():
    r=rig();r.clearance['max_xy_step_um']=2
    with pytest.raises(RuntimeError,match='settling margin'):r.move_xy_image_delta_once(1.95,0)
    assert r.stage.moves==[]


def test_large_known_xy_correction_uses_small_verified_moves_and_stops_on_error():
    r=rig();r.clearance.update(stage_limits_um=[200,200],max_xy_step_um=3)
    r.move_xy_image_delta_once(8,0)
    assert r.stage.moves==[(2,3),(2,3),(2,2)]
    r=rig();r.clearance.update(stage_limits_um=[200,200],max_xy_step_um=3)
    def fail(slot,delta):r.stage.moves.append((slot,delta));raise TimeoutError('unknown acknowledgement')
    r.stage.move=fail
    with pytest.raises(TimeoutError):r.move_xy_image_delta_once(8,0)
    assert r.stage.moves==[(2,3)]


def test_larger_direction_prototype_needs_current_user_scope_and_longer_proof():
    r=rig();r.orientation='XY';r.calibration.update(validatedForActuation=False,directionValidated=True,nativeOrientation='XY',pairedHeldOutErrorUm=.4)
    r.clearance.update(stage_limits_um=[200,200],allow_direction_model_for_supervised_test=True,tolerance_um=1)
    assert not r.readiness()['calibration_valid']
    r.calibration.update(longerDirectionCheckPassed=True,supervisedOperatorAxisLimitUm=200)
    assert not r.readiness()['calibration_valid']
    r.clearance['operator_axis_limit_um']=200
    assert r.readiness()['calibration_valid']


def test_global_focus_limit_cannot_be_recentered_by_a_new_run():
    r=rig();r.mes.z=0
    r.clearance.update(operator_axis_limit_um=200,objective_global_origin_um=-100,ao_global_origin_um=0,sum_z_origin_um=0,z_limit_um=200)
    with pytest.raises(RuntimeError,match='global'):r.focus_to_once(150)
    assert r.mes.moves==[]


def test_unrepresentable_grid_rejected_before_motion_at_large_absolute_z():
    r=rig();r.mes.z=-16975.8;r.clearance['sum_z_origin_um']=-16975.8
    with pytest.raises(ValueError,match='increment'):r.acquire_stack([0,0,-16975.8],.75,.25)
    assert not r.mes.moves


def test_manual_position_change_is_detected_and_reconciled_without_moving(monkeypatch):
    from fov_motion import native_rig
    monkeypatch.setattr(native_rig.time,'sleep',lambda seconds:None)
    for axis in ('stage','objective','ao'):
        r=rig();r.clearance['max_external_restarts']=2;r.position_xyz_um()
        if axis=='stage':r.stage.pos[0]=.5
        elif axis=='objective':r.mes.z+=.5
        else:r.mes.ao+=.5
        with pytest.raises(ExternalActuatorChange) as caught:r.position_xyz_um()
        assert len(r.recover_external_change(caught.value))==3
        assert r.external_restart_count==1 and r.mes.moves==[] and r.stage.moves==[]


def test_recovery_never_clears_generic_pending_command_or_stage_fault(monkeypatch):
    from fov_motion import native_rig
    monkeypatch.setattr(native_rig.time,'sleep',lambda seconds:None)
    r=rig();r.clearance['max_external_restarts']=2
    original=r.mes.status
    r.mes.status=lambda:dict(original(),pending=dict(kind='focus',id='unknown'),uncertain=True)
    with pytest.raises(RuntimeError,match='pending or uncertain'):r.recover_external_change(ExternalActuatorChange('touch'))
    assert not r.mes.moves


def test_transient_manual_stage_motion_during_capture_is_not_used_even_if_it_returns():
    r=rig();r.mes.capture=lambda:None
    def wait(**kwargs):
        r.stage.pos[0]=1;kwargs['on_status'](r.mes.status());r.stage.pos[0]=0;kwargs['on_status'](r.mes.status())
        return dict(r.mes.status(),lastResult=dict(finished=True,error='',id='owned-frame',imageFile='unused.mat'))
    r.mes.wait=wait
    with pytest.raises(ExternalActuatorChange,match='observed during capture'):r.capture_frame()
    assert r.capture_history[-1]['discarded'] and r.remaining_captures==9 and not r.mes.moves


def test_capture_focus_change_only_recovers_exact_finished_capture_without_resetting_limits(monkeypatch):
    from fov_motion import native_rig
    monkeypatch.setattr(native_rig.time,'sleep',lambda seconds:None)
    r=rig();r.clearance['max_external_restarts']=2;r.mes.capture=lambda:None
    original=r.mes.status;pending=dict(id='owned',externalFocusChangeObserved=True,nativeCaptureFinished=True)
    def wait(**kwargs):
        r.mes.ao=.5
        r.mes.status=lambda:dict(original(),pending=pending,uncertain=True)
        return r.mes.status()
    def acknowledge(command,parameters):
        assert command=='accept_external_pose' and parameters['fastZUm']==.5
        r.mes.status=original
        return original()
    r.mes.wait=wait;r.mes._call=acknowledge;before=r.clearance.copy()
    with pytest.raises(ExternalActuatorChange) as caught:r.capture_frame()
    r.recover_external_change(caught.value)
    assert r.clearance==before and r.remaining_captures==9 and r.external_restart_count==1
    assert r.capture_history[-1]['discarded'] and not r.mes.moves


def test_predispatch_rejection_is_distinguished_from_an_attempted_unknown_command():
    r=rig();r.position_xyz_um();previous={};r.mes.reply=previous
    def reject(axis,delta):
        r.mes.reply=dict(attempted=False,error='MESZ5:Changed',snapshot=dict(objectiveUm=-99.5,fastZUm=0))
        raise RuntimeError('rejected before action')
    r.mes.focus_relative=reject
    with pytest.raises(ExternalActuatorChange):r.focus_to_once(-99)
    def unknown(axis,delta):
        r.mes.reply=dict(attempted=True,error='MESZ5:Changed',snapshot=dict(objectiveUm=-99.5,fastZUm=0))
        raise TimeoutError('unknown acknowledgement')
    r.mes.focus_relative=unknown
    with pytest.raises(TimeoutError):r.focus_to_once(-99)
    assert not r.mes.moves


def test_viewport_pin_allows_z_focus_only_not_changed_scan_geometry():
    a=dict(widthUm=500,heightUm=500,pixelNumberX=400,pixelNumberY=400,rotationQuaternion=[1,0,0,0],translationUm=[0,0,-100],axisOrder='312')
    b=dict(a,translationUm=[0,0,-99]);assert NativeRig.same_viewport_geometry(a,b)
    for changed in [dict(a,widthUm=400),dict(a,translationUm=[1,0,-100]),dict(a,axisOrder='123')]:
        assert not NativeRig.same_viewport_geometry(a,changed)


def test_confirmed_external_pose_can_reconcile_while_owned_live_keeps_running(monkeypatch):
    from fov_motion import native_rig
    monkeypatch.setattr(native_rig.time,'sleep',lambda seconds:None)
    r=rig();r.clearance['max_external_restarts']=2
    original=r.mes.status
    r.mes.status=lambda:dict(original(),snapshot=dict(original()['snapshot'],stopped=False,liveOwned=True))
    r.position_xyz_um();r.stage.pos[0]=.5
    with pytest.raises(ExternalActuatorChange) as caught:r.position_xyz_um()
    bounds=r.clearance.copy()
    r.recover_external_change(caught.value)
    assert r.external_restart_count==1 and r.clearance==bounds and r.remaining_captures==10
    assert r.expected_stage.tolist()==[.5,0] and not r.mes.moves and not r.stage.moves


def test_fast_live_plane_uses_three_hundred_ms_plus_actual_average_without_extra_status(monkeypatch):
    from fov_motion import native_rig
    r=rig();r.clearance['stack_acquisition']='native_live';r.mes.fast_live=True
    clock=[0.];events=[]
    monkeypatch.setattr(native_rig.time,'monotonic',lambda:clock[0])
    monkeypatch.setattr(native_rig.time,'sleep',lambda dt:clock.__setitem__(0,clock[0]+dt))
    original=r.mes.status
    def acknowledged():
        s=dict(original()['snapshot'],stopped=False,liveOwned=True,hardwareMode=dict(frameSeconds=.123,displayAverage=4))
        r.mes.snapshot=s;r.mes.reply=dict(snapshot=s,pending=[],uncertain=False)
        return r.mes.reply
    acknowledged()
    def forbidden():raise AssertionError('Redundant per-plane status call')
    r.mes.status=forbidden
    def settled(**kwargs):
        events.append(('settled',clock[0]));return acknowledged()
    r.mes.wait=settled
    def sample():
        events.append(('sample',clock[0]));raise RuntimeError('sample reached')
    r.mes.sample_live=sample
    r.focus_to_once(-99)
    with pytest.raises(RuntimeError,match='sample reached'):r.capture_frame()
    assert events[0]==('settled',.3)
    assert events[-1][0]=='sample' and abs(events[-1][1]-.915)<1e-8
    assert r.mes.moves==[('objective',1.)]


@pytest.mark.parametrize('precise',[False,True,'v1217'])
def test_combined_live_plane_has_one_native_request_and_no_extra_status_or_python_wait(monkeypatch,tmp_path,precise):
    from fov_motion import native_rig
    from scipy.io import savemat
    monkeypatch.setattr(native_rig,'__file__',str(tmp_path/'fov_motion/native_rig.py'))
    r=rig();r.clearance['stack_acquisition']='native_live';r.mes.fast_live=True
    def snapshot(z):
        return dict(objectiveUm=z,fastZUm=0,sumUm=z,modelSumUm=z,stopped=False,liveOwned=True,hardwareMode=dict(frameSeconds=.123,displayAverage=4))
    r.mes.snapshot=snapshot(-100);r.mes.reply=dict(pending=[],uncertain=False)
    if precise:r.viewport_z_offset=-.16 # Native raster can resynchronize after the baseline.
    def forbidden(*a,**k):raise AssertionError('Unnecessary native round trip or Python wait')
    r.mes.status=forbidden;r.mes.wait=forbidden
    monkeypatch.setattr(native_rig.time,'sleep',forbidden)
    identity='f'*32;path=tmp_path/'control_v5/runtime'/('operation_'+identity)/'capture.mat'
    path.parent.mkdir(parents=True)
    def combined(axis,delta):
        assert (axis,delta)==('objective',1.)
        r.mes.moves.append((axis,delta));r.mes.snapshot=snapshot(-99)
        image_z=-99.25 if precise=='v1217' else -99
        savemat(path,dict(pixels=np.zeros((8,8,2)),channelNames=np.array(['UG','UR']),viewport=dict(
            widthUm=8,heightUm=8,pixelNumberX=8,pixelNumberY=8,translationUm=[0,0,image_z],rotationQuaternion=[1,0,0,0],axisOrder='312')))
        result=dict(id=identity,finished=True,error='',imageFile=str(path),provenance='pinned_native_live_sample')
        if precise:result.update(coordinateProof='native_raster_viewport_and_precise_focus_model',imageZUm=-99,rasterViewportZUm=-99,focusModelSumUm=-99)
        if precise=='v1217':result.update(coordinateProof='native_raster_viewport_and_precise_focus_model_v1217',
            imageZUm=image_z,rasterViewportZUm=image_z,coordinateLabelToleranceUm=.501,
            focusStableDuringTransfer=True,coordinateLabelMismatchAccepted=True,averagingWaitSeconds=.615)
        return dict(id=identity,snapshot=r.mes.snapshot,pending=[],uncertain=False,lastResult=result)
    r.mes.focus_sample_live=combined
    stage_calls=[];stage_snapshot=r.stage.snapshot
    r.stage.snapshot=lambda:stage_calls.append(True) or stage_snapshot()
    frame=r.capture_frame(-99)
    assert frame['z_um']==-99 and frame['pixels'].shape==(2,8,8)
    assert not path.exists() and r.remaining_captures==9 and r.mes.moves==[('objective',1.)]
    assert len(stage_calls)==2 # Full stationary/health read before and after sampling.
    if precise=='v1217':
        assert frame['image_z_um']==-99.25
        assert frame['viewport']['translationUm'][2]==-99
        assert frame['raw_viewport']['translationUm'][2]==-99.25


def test_fast_stack_checks_both_native_endpoints_before_any_plane_moves():
    r=rig();r.clearance.update(stack_acquisition='native_live',z_limit_um=3);r.mes.fast_live=True
    r.mes.snapshot=dict(objectiveUm=-100,fastZUm=0,sumUm=-100,liveOwned=True,stopped=False,
        objectiveMinUm=-101,objectiveMaxUm=-99,fastZMinUm=-1000,fastZMaxUm=1000,
        hardwareMode=dict(frameSeconds=.123,displayAverage=4))
    r.mes.reply=dict(pending=[],uncertain=False)
    with pytest.raises(RuntimeError,match='Complete Z stack exceeds native'):r.acquire_stack([0,0,-100],2,1)
    assert not r.mes.moves and r.remaining_captures==10


@pytest.mark.parametrize('residual,valid',[(0.,True),(-1.,True),(1.,True),(1.01,False),(None,False)])
def test_fresh_verification_uses_measured_z_tolerance_without_finer_sampling_veto(residual,valid):
    r=rig();r.last_step=4.;r.last_axial_supported=False;r.accepted_stack_z_residual_um=residual
    reference=dict(tolerance_um=1.,measure_pair=lambda *_:dict(valid=True,residual_xy_um=[.19,.23]))
    frame=dict(z_um=-100.,viewport={},result={})
    verified=r.verify_frame(reference,frame,[0,0,-100])
    assert verified['valid'] is valid and verified['residual_xyz_um'][2]==residual
    assert verified['focusPlacementErrorUm']==0 and not r.mes.moves


def test_bad_fresh_xy_cannot_be_overridden_by_good_z():
    r=rig();r.accepted_stack_z_residual_um=0
    verified=r.verify_frame(dict(tolerance_um=1.,measure_pair=lambda *_:dict(valid=False,residual_xy_um=[3.,0.])),
        dict(z_um=-100.,viewport={},result={}),[0,0,-100])
    assert not verified['valid']


def test_good_sampled_residual_cannot_override_wrong_frame_placement():
    r=rig();r.accepted_stack_z_residual_um=0
    verified=r.verify_frame(dict(tolerance_um=1.,measure_pair=lambda *_:dict(valid=True,residual_xy_um=[0.,0.])),
        dict(z_um=-98.,viewport={},result={}),[0,0,-100])
    assert not verified['valid'] and verified['focusPlacementErrorUm']==2
