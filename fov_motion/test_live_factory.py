"""Clearance and lazy wiring tests; no hardware/controller construction.

Mandatory: Do not modify ANY existing MES program, code, or installation file.
"""
import json
import time
import pytest
from fov_motion import live_factory as factory


@pytest.fixture
def receipt(tmp_path,monkeypatch):
    path=tmp_path/'clearance.json';monkeypatch.setattr(factory,'CLEARANCE',path)
    c=dict(approved=True,scope='supervised_match_fov',id='testreceipt',expires_at=time.time()+120,
        z_limit_um=20,max_z_step_um=4,stage_limits_um=[2,2],stage_origins_um=[1,2],
        objective_origin_um=-100,ao_origin_um=0,capture_budget=61,reference='12,0,3')
    def write(**updates):
        d=dict(c,**updates);path.write_text(json.dumps(d));return d
    write();return path,write


def test_clearance_must_be_explicit_current_bounded_and_unconsumed(receipt):
    path,write=receipt;c,marker=factory.read_clearance();assert c['capture_budget']==61
    marker.write_text('{}')
    with pytest.raises(ValueError,match='consumed'):factory.read_clearance()
    marker.unlink()
    for updates in [dict(approved=False),dict(expires_at=time.time()-1),dict(z_limit_um=21),dict(stage_limits_um=[3,2]),dict(capture_budget=True)]:
        write(**updates)
        with pytest.raises(ValueError):factory.read_clearance()


def test_lazy_assembly_never_loads_driver_and_ao_xy_has_no_fallback(receipt,monkeypatch):
    def forbidden(*args):raise AssertionError('Driver loaded during service assembly')
    monkeypatch.setattr(factory,'load',forbidden)
    services=factory.lazy_services('12,0,3')
    assert services['supports'](dict(xy='ao',z='objective')) is False
    assert services['close']() is True


def test_multiple_alignment_channels_rejected_before_any_hardware_or_reference_load(receipt,monkeypatch):
    def forbidden(*args,**kwargs):raise AssertionError('Invalid channel selection touched hardware/reference')
    monkeypatch.setattr(factory,'load',forbidden)
    services=factory.lazy_services('12,0,3',reference_loader=forbidden)
    from threading import Event
    with pytest.raises(ValueError,match='exactly one'):
        services['run'](None,dict(xy='thorlabs',z='objective'),Event(),lambda e:None,dict(channels=['UG','UR']))


def test_extended_axis_scope_must_be_explicit_and_never_exceeds_two_hundred(receipt):
    path,write=receipt
    write(operator_axis_limit_um=200,stage_limits_um=[200,200],objective_global_origin_um=-100,ao_global_origin_um=0);assert factory.read_clearance()[0]['stage_limits_um']==[200,200]
    write(operator_axis_limit_um=200,stage_limits_um=[201,200])
    with pytest.raises(ValueError):factory.read_clearance()


def test_new_deliberate_run_can_reuse_only_exact_success_without_extending_scope(receipt,monkeypatch,tmp_path):
    path,write=receipt;monkeypatch.setattr(factory,'ROOT',tmp_path)
    c=write(operator_axis_limit_um=200,stage_limits_um=[200,200],objective_global_origin_um=-100,ao_global_origin_um=0)
    marker=path.parent/('clearance_consumed_'+c['id']+'.json');marker.write_text('{}')
    folder=tmp_path/'fov_motion/runtime/match_run_success';folder.mkdir(parents=True)
    result=dict(clearanceId=c['id'],referenceHandle=c['reference'],state='matched',requiresHardwareReconciliation=False,
        nativeFocusFinal=dict(stopped=True,objectiveUm=-101.,fastZUm=0.),rawStageFinalPositionUm={'1':1.5,'2':2.5})
    report=folder/'result.json';report.write_text(json.dumps(result))
    candidate,new_marker=factory.read_clearance(allow_successful_run=True)
    assert candidate['id']!=c['id'] and candidate['expires_at']==c['expires_at']
    assert candidate['stage_origins_um']==c['stage_origins_um'] and candidate['objective_global_origin_um']==-100
    assert candidate['stage_start_um']==[1.5,2.5] and candidate['objective_origin_um']==-101
    assert not new_marker.exists() and json.loads(path.read_text())['id']==c['id'] # read-only readiness
    for updates in [dict(state='stopped_no_peak'),dict(requiresHardwareReconciliation=True),dict(referenceHandle='another'),dict(nativeFocusFinal=dict(stopped=False))]:
        report.write_text(json.dumps(dict(result,**updates)))
        with pytest.raises((ValueError,TypeError)):factory.read_clearance(allow_successful_run=True)


def test_current_run_center_can_change_but_original_global_envelope_cannot():
    c=dict(operator_axis_limit_um=200,objective_origin_um=-100,ao_origin_um=0,objective_global_origin_um=-100,ao_global_origin_um=0,z_limit_um=20)
    current=dict(stopped=True,objectiveUm=-95,fastZUm=0)
    accepted=factory.focus_plan_at_current_pose(c,current,20,'objective')
    assert accepted['objective_origin_um']==-95 and accepted['objective_global_origin_um']==-100
    assert c['objective_origin_um']==-100 # no mutable adoption from a readiness check
    with pytest.raises(ValueError,match='remaining'):factory.focus_plan_at_current_pose(c,dict(current,objectiveUm=95),20,'objective')
    with pytest.raises(ValueError,match='global'):factory.focus_plan_at_current_pose(c,dict(current,fastZUm=201),20,'objective')
    with pytest.raises(ValueError,match='stopped'):factory.focus_plan_at_current_pose(c,dict(current,stopped=False),20,'objective')


def test_requested_twenty_um_cannot_use_two_um_clearance(receipt,monkeypatch):
    from mesc_reader_app.alignment_preview import PreviewSettings
    path,write=receipt;write(z_limit_um=2)
    # supports checks only existence, while run checks the actual requested scope.
    monkeypatch.setattr(factory,'CALIBRATION',path)
    def forbidden(*args):raise AssertionError('Driver loaded before scope validation')
    monkeypatch.setattr(factory,'load',forbidden)
    service=factory.lazy_services('12,0,3')
    with pytest.raises(ValueError,match='travel'):service['run'](PreviewSettings(),dict(xy='thorlabs',z='objective'),None,None,{})
