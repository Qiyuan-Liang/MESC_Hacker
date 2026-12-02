"""Bounded coordinator tests with fake hardware and fresh-image tokens only.

Mandatory: Do not modify ANY existing MES program, code, or installation file.
"""
import numpy as np
import pytest

from fov_motion.match_engine import MatchSettings,run_match
from fov_motion.recovery import ExternalActuatorChange


class Rig:
    z_resolution_um=.1
    def __init__(self,verified_after=1):self.pos=np.zeros(3);self.stacks=[];self.focus=[];self.frames=0;self.verified_after=verified_after
    def readiness(self):return dict(calibration_valid=True,operating_clearance_valid=True,profile_pinned=True)
    def position_xyz_um(self):return self.pos.tolist()
    def recenter_stack_block(self,center_z,half,step):return None
    def acquire_stack(self,center,half,step):
        self.stacks.append((half,step));self.pos=np.array(center)+[0,0,half];return len(self.stacks)
    def move_xy_image_delta_once(self,x,y):self.pos[:2]+=[x,y]
    def focus_to_once(self,z):self.focus.append(z);self.pos[2]=z
    def capture_frame(self):self.frames+=1;return dict(fresh=self.frames)
    def verify_frame(self,ref,frame,target):return dict(valid=self.frames>=self.verified_after,residual_xyz_um=[0,0,0])


def test_both_window_and_step_halved_and_final_plane_is_matched_not_stack_end():
    rig=Rig(verified_after=3)
    result=run_match(rig,None,lambda ref,stack:dict(peak_valid=True,residual_xyz_um=[0,0,.4]))
    assert rig.stacks==[(12,4),(6,2),(3,1)]
    assert all(round(2*half/step)+1==7 for half,step in rig.stacks)
    assert rig.frames==3 and result['state']=='matched'
    assert rig.pos[2]==0 and rig.focus==[0,0,0] # Within tolerance: hold original center.
    assert rig.pos[2]!=pytest.approx(5.8) # End of final scan was not the final focus.


def test_no_peak_stops_without_correction_or_additional_iteration():
    rig=Rig();result=run_match(rig,None,lambda *args:dict(peak_valid=False,reason='flat profile'))
    assert result['state']=='stopped_no_peak' and len(rig.stacks)==1
    assert rig.focus==[] and rig.frames==0


def test_xy_rejection_keeps_best_z_candidate_and_exact_stop_reason():
    rig=Rig()
    result=run_match(rig,None,lambda *_:dict(peak_valid=False,reason='Competing XY matches',
        classification='ambiguous_xy_correspondence',residual_xyz_um=[.5,.2,-2.],jointZncc=.554))
    assert result['stopClassification']=='ambiguous_xy_correspondence'
    assert result['stopReason']=='Competing XY matches'
    assert result['stoppedCandidate']==dict(candidate_z_residual_um=-2.,jointZncc=.554)
    assert result['events'][-1]['candidate_z_residual_um']==-2.
    assert not rig.focus and rig.frames==0


def test_shape_retains_step_on_multiple_or_no_peaks_and_refines_only_single_peak():
    rig=Rig(verified_after=4)
    result=run_match(rig,None,lambda ref,n:dict(peak_valid=True,residual_xyz_um=[0,0,0],
        next_z_step_scale=1. if n<3 else .5),MatchSettings())
    assert result['state']=='matched' and rig.stacks==[(12,4),(12,4),(12,4),(6,2)]


def test_center_winner_within_tolerance_accepts_without_extra_shape_gate():
    rig=Rig()
    result=run_match(rig,None,lambda *_:dict(peak_valid=True,residual_xyz_um=[0,0,0],
        next_z_step_scale=1.),MatchSettings(max_iterations=3))
    assert result['state']=='matched' and rig.stacks==[(12,4)]
    assert rig.pos[2]==0 and result['hardwareConvergenceVerified']


@pytest.mark.parametrize('z',[-1.,-.5,0,.5,1.])
def test_z_within_tolerance_returns_to_center_without_chasing_small_correction(z):
    r=Rig();r.accepted_stack_z_residual_um=None
    result=run_match(r,None,lambda *_:dict(peak_valid=True,residual_xyz_um=[.19,.23,z]))
    assert result['state']=='matched' and r.focus==[0.] and len(r.stacks)==1
    assert r.accepted_stack_z_residual_um==z and result['iterations'][0]['residual_xyz_um'][2]==z


def test_invalid_initial_grid_fails_before_acquisition():
    r=Rig()
    with pytest.raises(ValueError,match='actuator grid'):
        run_match(r,None,lambda *_:None,MatchSettings(initial_step_um=.25,initial_half_range_um=.75))
    assert not r.stacks and not r.focus


def test_large_z_correction_requires_another_measured_stack_despite_perfect_readback():
    rig=Rig()
    result=run_match(rig,None,lambda ref,n:dict(peak_valid=True,
        residual_xyz_um=[.1,.1,2.08 if n==1 else .25]),MatchSettings(tolerance_um=1))
    assert result['state']=='matched' and rig.frames==2 and len(rig.stacks)==2
    assert result['events'][-1]['verification']['last_stack_z_residual_um']==.25


@pytest.mark.parametrize('axis',range(3))
def test_each_axis_must_meet_tolerance_before_success(axis):
    rig=Rig();residual=np.zeros(3);residual[axis]=1.01
    result=run_match(rig,None,lambda *_:dict(peak_valid=True,residual_xyz_um=residual),
        MatchSettings(max_iterations=1,tolerance_um=1,limits_xyz_um=(5,5,20)))
    assert result['state']=='iteration_limit' and not result['hardwareConvergenceVerified']


def edge_match(z):
    return dict(peak_valid=False, classification='peak_at_search_edge', edge_recenter_z_um=z)


def test_recenter_moves_to_measured_edge_and_repeats_spacing_before_refinement():
    rig=Rig(verified_after=2);centers=[];acquire=rig.acquire_stack
    def stack(center,half,step):
        centers.append(center.copy())
        return acquire(center,half,step)
    rig.acquire_stack=stack
    result=run_match(rig,None,lambda ref,n: edge_match(-12) if n==1 else dict(peak_valid=True,residual_xyz_um=[0,0,1]),
        MatchSettings(limits_xyz_um=(2,2,30)))
    assert result['state']=='matched' and rig.stacks==[(12,4),(12,4),(6,2)]
    assert rig.focus==[-12,-12,-12] and rig.frames==2
    assert centers==[[0,0,0],[0,0,-12],[0,0,-12]]
    assert sum(e['action']=='recentering_edge_z' for e in result['events'])==1


def test_second_edge_stops_even_with_iterations_and_travel_left():
    rig=Rig()
    result=run_match(rig,None,lambda ref,n:edge_match(12*n),MatchSettings(limits_xyz_um=(2,2,50)))
    assert result['state']=='stopped_no_peak' and rig.stacks==[(12,4),(12,4)]
    assert rig.focus==[12] and rig.frames==0


@pytest.mark.parametrize('iterations,z_limit,native_block',[(5,20,None),(1,30,None),(5,30,'Native bound')])
def test_recenter_respects_original_bounds_iteration_limit_and_native_checks(iterations,z_limit,native_block):
    rig=Rig();rig.recenter_stack_block=lambda *args:native_block
    result=run_match(rig,None,lambda *_:edge_match(12),MatchSettings(max_iterations=iterations,limits_xyz_um=(2,2,z_limit)))
    assert result['state']=='stopped_no_peak' and rig.stacks==[(12,4)]
    assert rig.focus==[] and rig.frames==0


@pytest.mark.parametrize('fresh_verified',[True,False])
def test_repeated_stack_peak_requires_fresh_verification(fresh_verified):
    rig=Rig(verified_after=1 if fresh_verified else 2)
    classification='broad_peak_confirmed_across_stacks'
    result=run_match(rig,None,lambda *args:dict(peak_valid=True,classification=classification,
        residual_xyz_um=[.3,.4,.7]),MatchSettings(max_iterations=1))
    assert result['state']==('matched' if fresh_verified else 'iteration_limit')
    assert result['hardwareConvergenceVerified'] is fresh_verified
    assert rig.focus==[0] and rig.frames==1
    assert result['iterations'][0]['peakClassification']==classification


def test_unapproved_rig_never_acquires():
    rig=Rig();rig.readiness=lambda:dict(calibration_valid=False,operating_clearance_valid=True,profile_pinned=True)
    with pytest.raises(RuntimeError,match='calibration'):run_match(rig,None,lambda *_:None)
    assert rig.stacks==[]


def test_uncertain_focus_never_retried_or_auto_returned():
    rig=Rig();calls=[]
    def lost(z):calls.append(z);raise TimeoutError('uncertain focus')
    rig.focus_to_once=lost
    with pytest.raises(TimeoutError):run_match(rig,None,lambda *_:dict(peak_valid=True,residual_xyz_um=[0,0,2]))
    assert calls==[2.] and rig.frames==0 and len(rig.stacks)==1


def test_correction_exceeding_cumulative_limit_is_rejected():
    rig=Rig()
    r=run_match(rig,None,lambda *_:dict(peak_valid=True,residual_xyz_um=[3,0,.4]))
    assert r['state']=='z_matched_xy_limit' and rig.focus==[0]
    np.testing.assert_allclose(rig.pos,[0,0,0])


def test_refinement_stops_before_sampling_when_fixed_plane_count_cannot_fit():
    rig=Rig(verified_after=2)
    def matcher(ref,stack):return dict(peak_valid=True,residual_xyz_um=[0,0,10])
    with pytest.raises(RuntimeError,match='plane count'):
        run_match(rig,None,matcher,MatchSettings(limits_xyz_um=(2,2,12)))
    assert rig.stacks==[(12,4)] and rig.focus==[10]


def test_external_touch_discards_stack_and_restarts_same_iteration_without_shrinking():
    rig=Rig();original=rig.acquire_stack;attempts=[];matches=[]
    def acquire(center,half,step):
        attempts.append((center.copy(),half,step))
        if len(attempts)==1:
            rig.pos=np.array([.5,0,2.]);raise ExternalActuatorChange('manual knob')
        return original(center,half,step)
    rig.acquire_stack=acquire;rig.recover_external_change=lambda error:rig.pos.tolist()
    result=run_match(rig,None,lambda ref,stack:matches.append(stack) or dict(peak_valid=True,residual_xyz_um=[0,0,0]))
    assert result['state']=='matched' and result['externalRestarts']==1 and len(matches)==1
    assert attempts==[([0.,0.,0.],12,4),([.5,0.,0.],12,4)] # same trusted Z center, fresh actual XY
    assert result['iterations'][0]['iteration']==1 and result['iterations'][0]['attempt']==2


def test_unknown_command_and_out_of_bounds_manual_change_never_restart():
    rig=Rig();calls=[]
    def fail(*args):calls.append(1);raise TimeoutError('unknown command')
    rig.acquire_stack=fail;rig.recover_external_change=lambda error:calls.append('BAD recovery')
    with pytest.raises(TimeoutError):run_match(rig,None,lambda *a:None)
    assert calls==[1]
    rig=Rig();rig.acquire_stack=lambda *a:(_ for _ in ()).throw(ExternalActuatorChange('manual'))
    rig.recover_external_change=lambda error:[3,0,0]
    with pytest.raises(RuntimeError,match='original'):run_match(rig,None,lambda *a:None)


def test_repeated_touches_are_bounded_without_new_iteration_or_infinite_retry():
    rig=Rig();calls=[]
    def touch(*args):calls.append(1);raise ExternalActuatorChange('still touching')
    rig.acquire_stack=touch;rig.recover_external_change=lambda error:rig.pos.tolist()
    with pytest.raises(RuntimeError,match='restart limit'):run_match(rig,None,lambda *a:None)
    assert len(calls)==3
