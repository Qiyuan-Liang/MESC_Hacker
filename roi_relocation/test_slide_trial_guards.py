"""Offline limits, direction and budget tests; no hardware imports.
Mandatory: Do not modify ANY existing MES program, code, or installation file.
"""
import numpy as np
import pytest
from roi_relocation.slide_trial_guards import check_stage,check_target,consume_planes,image_correction,accept_match,APPROVED_ORIGINS_UM


def states():
    return {i:dict(model=f'PLS-{283776-i}',pnp=0,enabled=1,status=0x80000100,position_um=APPROVED_ORIGINS_UM[i-1],nm_per_count=211.62635803222656) for i in (1,2)}


def test_restart_does_not_reset_original_stage_window():
    s=states();s[2]['position_um']-=1.693010864258
    check_stage(s);check_target(s,2,5)
    s[2]['position_um']=APPROVED_ORIGINS_UM[1]+9.9
    with pytest.raises(ValueError):check_target(s,2,.5)
    s[2]['position_um']+=1
    with pytest.raises(ValueError):check_stage(s)


def test_one_request_limit_and_all_three_stacks_count():
    with pytest.raises(ValueError):check_target(states(),1,5.1)
    consumed=0
    for _ in range(3):consumed=consume_planes(consumed)
    assert consumed==21
    with pytest.raises(ValueError):consume_planes(consumed)


def test_inverse_feature_motion_corrects_stage_in_the_opposite_direction():
    matrix=np.array([[-.013,.8976],[-.9023,-.0392]])
    np.testing.assert_allclose(image_correction(matrix,matrix@np.array([4.867,4.867])),[-4.867,-4.867])
    with pytest.raises(ValueError):image_correction(np.zeros((2,2)),[1,1])


def test_ambiguous_axial_drift_and_large_final_error_reject():
    r=dict(qualityFlags=[],jointZncc=.99,bestPlaneIndex0=3,matchedZ_um=.1,referenceCenterOffsetXY_um=[.2,.1])
    accept_match(r,True)
    for change in (dict(qualityFlags=['Broad peak']),dict(matchedZ_um=2),dict(referenceCenterOffsetXY_um=[2,0])):
        with pytest.raises(ValueError):accept_match(dict(r,**change),True)
