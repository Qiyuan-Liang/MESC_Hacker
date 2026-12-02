"""Fake native task ownership/averaging/readout; no real connection or capture.
Mandatory: Do not modify ANY existing MES program, code, or installation file.
"""
import json
import numpy as np
import pytest
from fov_motion.test_native_rig import rig
from fov_motion.recovery import ExternalActuatorChange
from fov_motion.mode_check import require_ao2p,ModeChangeRequired


def native_rig(tmp_path):
    r=rig();r.clearance.update(stack_acquisition='native',require_ao2p=True);calls=[]
    status=r.mes.status
    def snapshot():
        s=status();s['snapshot']['hardwareMode']=dict(ao2pConfirmed=True,displayAverage=3,frameSeconds=.1);return s
    r.mes.status=snapshot
    def prepare(axis,start,step,count):
        calls.append(('prepare',axis,start,step,count));return dict(preparedPlan=dict(requested=dict(average=3)))
    r.mes.prepare_match_stack=prepare;r.mes.start_stack=lambda:calls.append('start')
    def wait(**kwargs):
        r.mes.z=-98;reply=dict(snapshot(),lastResult=dict(id='owned',finished=True,error=''))
        kwargs['on_status'](reply);return reply
    r.mes.wait=wait
    np.save(tmp_path/'channel.npy',np.arange(36).reshape(3,3,4))
    (tmp_path/'manifest.json').write_text(json.dumps(dict(status='export_verified',sourceUnit='12,0,9',sourceUnitUuid='new',channels=[dict(name='UG',file='channel.npy')])))
    def verify(result,download):
        calls.append(('verify',result['id']));assert result['id']=='owned'
        return dict(sourceUnit='12,0,9',sourceUuid='new',exportDirectory=str(tmp_path),
            metadata=dict(logicalDimSizes=[4,3,3],pixelSizeX=[1],pixelSizeY=[1]),viewport=dict(viewports=[dict(width=4,height=3,geomTransRot=[0,0,0,1],geomTransTransl=[0,0,-100])]))
    r.mes.verify_stack_result=verify
    return r,calls


def test_native_stack_uses_one_owned_start_and_three_frame_average(tmp_path):
    r,calls=native_rig(tmp_path)
    stack=r.acquire_stack([0,0,-99],1,1)
    assert stack['pixels'].shape==(1,3,3,4) and r.remaining_captures==7
    np.testing.assert_array_equal(stack['z_um'],[-100,-99,-98])
    assert calls==[('prepare','objective',-100.,1.,3),'start',('verify','owned')]


def test_event_wait_keeps_stage_observation_without_matlab_status_queries(tmp_path):
    r,calls=native_rig(tmp_path);wait=r.mes.wait;r.mes.native_stack_event_wait=True
    def event_wait(**kwargs):
        r.stage.pos[0]=1
        kwargs['on_wait']() # Stage reads only while MATLAB is awaiting completion.
        r.stage.pos[0]=0
        return wait(**kwargs)
    r.mes.wait=event_wait
    with pytest.raises(ExternalActuatorChange):r.acquire_stack([0,0,-99],1,1)
    assert r.capture_history[-1]['discarded']
    assert calls==[('prepare','objective',-100.,1.,3),'start']
    assert r.expected_focus.tolist()==[-98,0] and not r.mes.moves


@pytest.mark.parametrize('restored',[True,False])
def test_native_owned_stack_restores_only_after_exact_completion(tmp_path,restored):
    r,calls=native_rig(tmp_path)
    r.clearance['stack_acquisition']='native_owned_stack'
    def start():
        calls.append('start')
        return dict(id='owned')
    def restore(operation_id):
        calls.append(('restore',operation_id))
        return dict(stackSettingsRestored=restored)
    r.mes.start_stack=start;r.mes.restore_native_stack_settings=restore
    if restored:
        assert r.acquire_stack([0,0,-99],1,1)['pixels'].shape==(1,3,3,4)
        assert calls[-2:]==[('restore','owned'),('verify','owned')]
        assert r.capture_history[-1]['stackSettingsRestored'] and r.capture_history[-1]['nativeTaskRetained']
    else:
        with pytest.raises(RuntimeError,match='settings did not verify'):
            r.acquire_stack([0,0,-99],1,1)
        assert calls[-1]==('restore','owned') and ('verify','owned') not in calls


def test_native_stack_rejects_insufficient_average_before_start(tmp_path):
    r,calls=native_rig(tmp_path)
    r.mes.prepare_match_stack=lambda *a:dict(preparedPlan=dict(requested=dict(average=1)))
    with pytest.raises(RuntimeError,match='averaging'):r.acquire_stack([0,0,-99],1,1)
    assert not calls and r.remaining_captures==10


def test_external_xy_during_native_stack_discards_result_after_exact_completion(tmp_path):
    r,calls=native_rig(tmp_path);wait=r.mes.wait
    def touched(**kwargs):
        r.stage.pos[0]=1;reply=wait(**kwargs);r.stage.pos[0]=0;return reply
    r.mes.wait=touched
    with pytest.raises(ExternalActuatorChange):r.acquire_stack([0,0,-99],1,1)
    assert 'start' in calls and not any(isinstance(c,tuple) and c[0]=='verify' for c in calls)
    assert r.capture_history[-1]['discarded'] and r.remaining_captures==7


def test_camera_or_unknown_mode_never_passes_gate():
    for value in ({},{'ao2pConfirmed':False},{'ao2pConfirmed':None}):
        with pytest.raises(ModeChangeRequired):require_ao2p(dict(hardwareMode=value))
    require_ao2p(dict(hardwareMode=dict(ao2pConfirmed=True)))


def test_native_ao_return_to_start_is_reconciled_before_matched_focus(tmp_path):
    r,calls=native_rig(tmp_path);r.z_axis='ao'
    def wait(**kwargs):
        reply=dict(r.mes.status(),lastResult=dict(id='owned',finished=True,error=''))
        kwargs['on_status'](reply);return reply
    r.mes.wait=wait
    stack=r.acquire_stack([0,0,-99],1,1)
    assert stack['z_um'].tolist()==[-100,-99,-98] and r.expected_focus.tolist()==[-100,0]


def test_known_finished_stack_with_external_focus_is_discarded_but_unknown_is_not_restartable(tmp_path):
    r,calls=native_rig(tmp_path)
    r.mes.wait=lambda **kwargs:dict(r.mes.status(),pending=dict(id='owned',externalFocusChangeObserved=True,nativeCaptureFinished=True),uncertain=True)
    with pytest.raises(ExternalActuatorChange):r.acquire_stack([0,0,-99],1,1)
    assert r.capture_history[-1]['discarded'] and r.remaining_captures==7
    r,calls=native_rig(tmp_path)
    r.mes.wait=lambda **kwargs:dict(r.mes.status(),pending=dict(id='unknown'),uncertain=True)
    with pytest.raises(RuntimeError,match='unresolved'):r.acquire_stack([0,0,-99],1,1)
    assert not r.capture_history and r.remaining_captures==7
