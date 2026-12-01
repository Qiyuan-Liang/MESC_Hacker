"""Reference rejection before any controller/driver/acquisition; offline only.
Mandatory: Do not modify ANY existing MES program, code, or installation file.
"""
import threading
import numpy as np
import pytest
from scipy.spatial.transform import Rotation
from fov_motion.geometry_preflight import require_supported_reference,ReferenceGeometryRequired
from fov_motion.test_operator_integration import operator_config
from fov_motion import live_factory as factory
from mesc_reader_app.alignment_preview import PreviewSettings

@pytest.mark.parametrize('q',[[0,0,0,1],[0,0,0,-1]])
def test_identity_quaternion_signs_are_equivalent(q):
    assert require_supported_reference(dict(rotation_xyzw=q))==0

@pytest.mark.parametrize('q',[[0,0,0,0],[0,0,0,2],[float('nan'),0,0,1],[0,0,1]])
def test_invalid_geometry_is_never_normalized_into_acceptance(q):
    with pytest.raises(ReferenceGeometryRequired):require_supported_reference(dict(rotation_xyzw=q))

def test_tilted_reference_never_loads_driver_or_consumes_action_marker(operator_config,monkeypatch):
    from mesc_reader_app import match_reference
    q=Rotation.from_euler('x',26.641,degrees=True).as_quat().tolist()
    monkeypatch.setattr(match_reference,'fetch_reference',lambda *a,**kw:dict(channels=['UR'],pixels=np.zeros((1,8,8)),rotation_xyzw=q))
    def forbidden(*args):raise AssertionError('Controller loaded for an incompatible reference')
    monkeypatch.setattr(factory,'load',forbidden)
    service=factory.lazy_services('55,0,3',operator_managed=True);events=[]
    for _ in range(2):
        result=service['run'](PreviewSettings(),dict(xy='thorlabs',z='objective'),threading.Event(),events.append,dict(operator_initiated=True,channels=['UR']))
        assert result['state']=='reference_geometry_required' and result['hardwareConvergenceVerified'] is False
        assert service['supports'](dict(xy='thorlabs',z='objective'))
    assert len(events)==4 # Two reference loads and two clear geometry rejections.
    assert not list((operator_config/'fov_motion/runtime').glob('clearance_consumed_*'))
