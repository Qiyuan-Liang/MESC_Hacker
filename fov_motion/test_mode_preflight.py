"""No camera-mode run can reach a stage driver or acquisition, offline only.
Mandatory: Do not modify ANY existing MES program, code, or installation file.
"""
import threading
from types import SimpleNamespace
import numpy as np
import pytest
from fov_motion.test_operator_integration import operator_config
from fov_motion import live_factory as factory
from mesc_reader_app.alignment_preview import PreviewSettings


@pytest.mark.parametrize('native_rejection',[False,True])
def test_preflight_requests_manual_mode_change_and_can_be_rechecked(operator_config,monkeypatch,native_rejection):
    calls=[];events=[]
    snap=dict(stopped=True,hardwareMode=dict(ao2pConfirmed=False))
    class Mes:
        token=''
        def connect(self):
            calls.append('connect-readonly')
            if native_rejection:raise RuntimeError('MESLIVE:ModeRequired: Switch back to AO 2P mode')
            self.token='read-only';return dict(snapshot=snap)
        def status(self):return dict(snapshot=snap,pending=[],uncertain=False)
        def detach(self):self.token='';calls.append('detach')
        def close(self):calls.append('close')
    def load(path,name):
        assert path=='control_v5/controller.py' # Any stage-driver attempt fails this test.
        return SimpleNamespace(MesController=lambda **kwargs:Mes())
    from mesc_reader_app import match_reference
    monkeypatch.setattr(match_reference,'fetch_reference',lambda *a,**kw:dict(channels=['UR'],pixels=np.zeros((1,4,4)),rotation_xyzw=[0,0,0,1]))
    monkeypatch.setattr(factory,'load',load)
    service=factory.lazy_services('55,0,3',operator_managed=True)
    result=service['run'](PreviewSettings(),dict(xy='thorlabs',z='objective'),threading.Event(),events.append,dict(operator_initiated=True,channels=['UR']))
    assert result['state']=='mode_change_required' and not result['hardwareConvergenceVerified']
    assert any(e['action']=='mode_change_required' for e in events)
    assert service['supports'](dict(xy='thorlabs',z='objective')) # Read-only preflight is repeatable, not a fault reset.
    assert not any('move' in c or 'start' in c for c in calls)
