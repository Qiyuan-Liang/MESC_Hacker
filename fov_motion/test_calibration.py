"""Offline calibration and adapter tests; fake controllers only.

Mandatory: Do not modify ANY existing MES program, code, or installation file.
"""
import numpy as np
import pytest

from fov_motion.calibration import fit_calibration,predict_actuator_delta
from fov_motion.adapters import MesZ,ThorlabsXY


def test_xy_sign_swap_scale_and_bias_recovered_without_unlocking_motion():
    a=np.array([[1,0],[-1,0],[0,1],[0,-1],[2,0],[0,-2]],float)
    matrix=np.array([[0,-.8],[1.1,.05]])
    result=fit_calibration(a,a@matrix.T+[.03,-.02],['ch1','ch2'],'serials, objective, zoom')
    np.testing.assert_allclose(result['imageShiftPerActuatorUm'],matrix,atol=1e-12)
    np.testing.assert_allclose(predict_actuator_delta(result,[-1.6,2.3]),[2,2],atol=1e-12)
    assert not result['validatedForActuation'] and not result['hardwareCommandAllowed']


def test_z_route_keeps_sign_and_requires_both_directions():
    a=np.array([[-2],[-1],[1],[2.]])
    result=fit_calibration(a,-.95*a,['ao'],'MES AO / optics')
    assert result['imageShiftPerActuatorUm'][0][0]==pytest.approx(-.95)
    with pytest.raises(ValueError,match='positive and negative'):fit_calibration(abs(a),a,['ao'],'MES AO')


def test_singular_model_rejected():
    a=np.array([[1,1],[-1,-1],[2,2],[-2,-2],[3,3],[-3,-3]])
    with pytest.raises(ValueError,match='singular'):fit_calibration(a,a,['ch1','ch2'],'serials')


def test_adapters_preserve_explicit_route_and_single_dispatch():
    calls=[]
    class XY:
        def snapshot(self):return {1:dict(position_um=1.),2:dict(position_um=2.)}
        def move(self,slot,delta):calls.append((slot,delta));return self.snapshot()
    xy=ThorlabsXY(XY());assert xy.positions_um()==dict(ch1=1.,ch2=2.)
    with pytest.raises(ValueError):xy.move_once('x',1)
    with pytest.raises(ValueError):xy.move_once('ch1',11)
    xy.move_once('ch1',1);assert calls==[(1,1)]
    class Z:
        def status(self):return dict(snapshot=dict(objectiveUm=-100.,fastZUm=2.))
        def focus_relative(self,axis,delta):calls.append((axis,delta));return self.status()
    z=MesZ(Z(),'ao');assert z.positions_um()==dict(objective=-100.,ao=2.)
    with pytest.raises(ValueError):z.move_once('objective',1)
    z.move_once('ao',1);assert calls[-1]==('ao',1)


def test_unknown_outcome_is_not_retried_by_adapter():
    calls=[]
    class Lost:
        def move(self,*args):calls.append(args);raise TimeoutError('uncertain')
    xy=ThorlabsXY(Lost())
    with pytest.raises(TimeoutError):xy.move_once('ch2',1)
    assert len(calls)==1


def test_busy_adapter_discards_request_without_backend_call():
    calls=[]
    class Fake:
        def move(self,*args):calls.append(args)
    adapter=ThorlabsXY(Fake())
    with adapter.exclusive():
        with pytest.raises(RuntimeError,match='discarded'):adapter.move_once('ch1',1)
    assert calls==[]
