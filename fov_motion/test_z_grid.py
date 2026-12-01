"""Native-grid planning regressions; no microscope access.
Mandatory: Do not modify ANY existing MES program, code, or installation file.
"""
import numpy as np
import pytest
from fov_motion.z_grid import plan_steps,next_step


def test_default_five_iteration_plan_never_requests_quarter_micron():
    np.testing.assert_allclose(plan_steps(4,7,5),[4,2,1,.5,.2])


@pytest.mark.parametrize('count',[3,6,7,8])
def test_every_planned_endpoint_and_plane_is_on_native_grid(count):
    for step in plan_steps(4,count,9):
        z=17.3+(np.arange(count)-(count-1)/2)*step
        np.testing.assert_allclose(z/.1,np.round(z/.1),atol=1e-8)


def test_unrepresentable_initial_settings_reject_before_acquisition():
    with pytest.raises(ValueError,match='multiples'):plan_steps(.25,7,5)
    with pytest.raises(ValueError,match='multiples'):plan_steps(.1,6,5)
    assert next_step(.1,7,.1)==.1
    assert next_step(4,7,.1,1)==4
