"""Offline main-app integration tests: every driver and acquisition is fake.

Mandatory: Do not modify ANY existing MES program, code, or installation file.
No microscope connection, movement, native file access or illumination command.
"""
import json
import threading
from types import SimpleNamespace
import numpy as np
import pytest
from fov_motion import live_factory as factory,operator_plan
from mesc_reader_app.alignment_preview import PreviewSettings


@pytest.fixture
def operator_config(tmp_path,monkeypatch):
    model=tmp_path/'fov_motion/runtime/calibration/calibration.json';model.parent.mkdir(parents=True)
    model.write_text(json.dumps(dict(nativeOrientation='XY',directionValidated=True,longerDirectionCheckPassed=True,
        pairedHeldOutErrorUm=.28,stage_usb_serial='test-stage',stage_models={'1':'test-one','2':'test-two'})))
    config=tmp_path/'fov_motion/operator_config.json';config.write_text(json.dumps(dict(calibrationFile='runtime/calibration/calibration.json')))
    monkeypatch.setattr(operator_plan,'ROOT',tmp_path);monkeypatch.setattr(operator_plan,'CONFIG',config)
    monkeypatch.setattr(factory,'ROOT',tmp_path);monkeypatch.setattr(factory,'CLEARANCE',tmp_path/'unused-old-permission.json')
    return tmp_path


def test_operator_intent_defaults_to_7_planes_41_frame_budget_without_old_permission(operator_config):
    options=dict(operator_initiated=True,channels=['UR'])
    c=operator_plan.intent(PreviewSettings(),'55,0,3',dict(xy='thorlabs',z='ao'),options)
    assert c['reference']=='55,0,3' and c['initial_z_half_range_um']==12
    assert c['initial_z_plane_count']==7 and c['capture_budget']==57 and c['planned_capture_budget']==41 and c['allowed_z_routes']==['ao']
    assert c['stack_acquisition']=='native_live'
    assert 'objective_origin_um' not in c and 'native_profile_json' not in c # runtime reads, never stale data
    native=operator_plan.intent(PreviewSettings(),'55,0,3',dict(xy='thorlabs',z='ao'),dict(options,acquisition='native'))
    assert native['stack_acquisition']=='native_owned_stack'
    with pytest.raises(ValueError,match='Live sampling'):operator_plan.intent(PreviewSettings(),'55,0,3',dict(xy='thorlabs',z='ao'),dict(options,acquisition='unknown'))
    with pytest.raises(ValueError,match='deliberate'):operator_plan.intent(PreviewSettings(),'55,0,3',dict(xy='thorlabs',z='ao'),{})
    with pytest.raises(ValueError,match='captures'):operator_plan.intent(PreviewSettings(initial_z_plane_count=21),'55,0,3',dict(xy='thorlabs',z='ao'),options)


def test_ten_um_live_sampling_keeps_four_um_motion_limit(operator_config):
    options=dict(operator_initiated=True,channels=['UG'])
    settings=PreviewSettings(initial_z_step_um=10)
    c=operator_plan.intent(settings,'55,0,3',dict(xy='thorlabs',z='objective'),options)
    assert c['initial_z_step_um']==10 and c['initial_z_half_range_um']==30
    assert c['max_z_step_um']==4 and c['capture_budget']==57
    with pytest.raises(ValueError,match='Choose Live sampling'):
        operator_plan.intent(settings,'55,0,3',dict(xy='thorlabs',z='objective'),dict(options,acquisition='native'))
    with pytest.raises(ValueError,match='at most 10'):
        operator_plan.intent(PreviewSettings(initial_z_step_um=10.1),'55,0,3',dict(xy='thorlabs',z='objective'),options)
    with pytest.raises(ValueError,match='Z spans'):
        operator_plan.intent(PreviewSettings(initial_z_plane_count=13,initial_z_step_um=10,max_iterations=1),
            '55,0,3',dict(xy='thorlabs',z='objective'),options)


@pytest.mark.parametrize('axis',['objective','ao'])
@pytest.mark.parametrize('acquisition',['live','native'])
@pytest.mark.parametrize('async_stop',[False,True])
@pytest.mark.parametrize('gone',[None,'MESBridge:NoMatlab: MATLAB exited','MESLIVE:NotRunning: MES closed','MESZ5:Connection: Connection identity changed. Connect again.'])
def test_main_selected_api_reference_builds_fresh_plan_and_routes_without_loading_on_open(operator_config,monkeypatch,axis,gone,async_stop,acquisition):
    calls=[];snap=dict(objectiveUm=-100.,fastZUm=0.,sumUm=-100.,stopped=True,focusReadbackCoherent=True,matlabPid=123,hardwareMode=dict(ao2pConfirmed=True))
    states={1:dict(model='test-one',position_um=10.,encoder=40,status=0x100,pnp=0,enabled=1),
            2:dict(model='test-two',position_um=20.,encoder=80,status=0x100,pnp=0,enabled=1)}
    profile='{"channels":["UR"],"shutters":[]}'
    shutting_down=False
    class Mes:
        token=''
        snapshot=None
        def connect(self):
            nonlocal shutting_down
            shutting_down=False
            self.token='new';self.snapshot=snap.copy();calls.append('connect_mes');return dict(snapshot=self.snapshot,pending=[],uncertain=False)
        def _call(self,command,params=None):
            calls.append((command,params))
            return dict(profileJSON=profile) if command=='inspect_profile' else dict(ok=True)
        def start_live(self):
            calls.append('start_live')
            self.snapshot=dict(self.snapshot,liveOwned=True,stopped=False)
            return dict(snapshot=self.snapshot)
        def stop_live(self):
            calls.append('stop_live')
            if not async_stop:self.snapshot=dict(self.snapshot,liveOwned=False,stopped=True)
            return dict(pending=dict(id='owned-stop',kind='live_stop') if async_stop else [])
        def wait(self,**kwargs):
            calls.append('wait_owned_stop')
            self.snapshot=dict(self.snapshot,liveOwned=False,stopped=True)
            return dict(snapshot=self.snapshot,pending=[],uncertain=False)
        def status(self):
            if gone and shutting_down:raise RuntimeError(gone)
            return dict(snapshot=snap.copy(),pending=[],uncertain=False)
        def inspect_readiness(self):
            calls.append('inspect_stale_owner')
            return dict(snapshot=snap.copy(),pending=[],uncertain=False)
        def detach(self):self.token='';calls.append('detach_mes')
        def close(self):calls.append('close_mes')
    class Stage:
        h=-1;audit_path='fake-audit'
        def __init__(self,**kwargs):pass
        def devices(self):return [dict(serial='test-stage',port='COM12')]
        def connect(self,device):self.h=1;calls.append('connect_stage')
        def snapshot(self):return states
        def close(self):self.h=-1;calls.append('close_stage')
    def loader(path,name):
        calls.append(('load',path))
        return SimpleNamespace(MesController=lambda **kwargs:Mes()) if path.startswith('control_v5') else SimpleNamespace(Controller=Stage)
    class Rig:
        def __init__(self,mes,stage,calibration,orientation,scope,**kwargs):
            self.scope=scope;self.stage_origins=np.array(scope['stage_origins_um']);self.matrix=np.eye(2)
        def capture_frame(self):
            return dict(pixels=np.zeros((1,16,16)),pixel_size_xy_um=[1,1],z_um=snap['sumUm'],viewport=dict(
                widthUm=16,heightUm=16,pixelNumberX=16,pixelNumberY=16,rotationQuaternion=[1,0,0,0],translationUm=[-8,-8,snap['sumUm']]))
    plans=[]
    def assembler(rig,reference):
        def run(settings,routes,cancel,report,options):
            nonlocal shutting_down
            plans.append(dict(rig.scope));assert routes['z']==axis
            assert settings.initial_z_plane_count==7 and settings.initial_z_half_range_um==12
            shutting_down=True
            return dict(state='matched',iterations=[],events=[])
        return dict(run=run)
    from mesc_reader_app import match_reference
    references=[]
    def fetch(handle,expected):
        references.append((handle,expected));return dict(pixels=np.zeros((1,16,16)),pixel_size_xy_um=[1,1],channels=['UR'],rotation_xyzw=[0,0,0,1])
    monkeypatch.setattr(factory,'load',loader);monkeypatch.setattr(factory,'NativeRig',Rig);monkeypatch.setattr(factory,'assemble_services',assembler)
    service=factory.lazy_services('55,0,3',{'55,0,3':{'unitUuid':'selected-unit'}},operator_managed=True)
    assert service['supports'](dict(xy='thorlabs',z=axis)) and not calls
    assert not service['supports'](dict(xy='ao',z=axis))
    def failed_reference(*args, **kwargs):
        raise ValueError('Reference temporarily unavailable')
    monkeypatch.setattr(match_reference,'fetch_reference',failed_reference)
    with pytest.raises(ValueError, match='temporarily unavailable'):
        service['run'](PreviewSettings(),dict(xy='thorlabs',z=axis),threading.Event(),lambda e:None,dict(operator_initiated=True,channels=['UR']))
    assert not calls and service['supports'](dict(xy='thorlabs',z=axis))
    monkeypatch.setattr(match_reference,'fetch_reference',fetch)
    for offset in (0.,1.):
        snap.update(objectiveUm=-100+offset,sumUm=-100+offset);states[1]['position_um']=10+offset
        result=service['run'](PreviewSettings(),dict(xy='thorlabs',z=axis),threading.Event(),lambda e:None,dict(operator_initiated=True,channels=['UR'],acquisition=acquisition))
        assert result['state']=='matched' and not result['requiresHardwareReconciliation']
        cleanup=result['cleanupEvidence'];assert cleanup['connectionsReleased']
        if gone:
            assert cleanup['nativeStopped'] is None and cleanup['nativeState']=='session_absent_or_reconciled'
        else:
            assert cleanup['nativeStopped'] and cleanup['nativeState']=='Stopped'
    assert references==[('55,0,3',{'55,0,3':{'unitUuid':'selected-unit'}})]*2
    assert plans[0]['native_profile_json']==profile and plans[1]['objective_global_origin_um']==-100
    assert plans[1]['stage_origins_um']==[10,20] and plans[1]['stage_start_um']==[11,20]
    approvals=[c[1] for c in calls if isinstance(c,tuple) and c[0]=='authorize_run']
    assert all(p['axis']==axis and p['captureBudget']==57 and p['expectedProfileJSON']==profile for p in approvals)
    assert calls.count('close_mes')==2 and calls.count('close_stage')==2
    assert all(p['stack_acquisition']==('native_owned_stack' if acquisition=='native' else 'native_live') for p in plans)
    assert calls.count('start_live')==(2 if acquisition=='live' else 0) and calls.count('stop_live')==(2 if acquisition=='live' else 0)
    assert calls.count('wait_owned_stop')==(2 if async_stop and acquisition=='live' else 0)
    if acquisition=='live':assert calls.index('connect_mes')<calls.index('connect_stage')<calls.index('start_live')<calls.index('stop_live')<calls.index('close_mes')
    assert calls.count('detach_mes')==(0 if gone else 2)
    assert calls.count('inspect_stale_owner')==(2 if gone and gone.startswith('MESZ5:Connection:') else 0)
    assert not factory.CLEARANCE.exists()
