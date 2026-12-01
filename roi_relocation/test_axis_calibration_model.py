"""Pure actual-travel calibration tests, without hardware imports/connections.
Mandatory: Do not modify ANY existing MES program, code, or installation file.
"""
import numpy as np
import pytest
from roi_relocation.slide_axis_calibration import build_axis_model


def test_actual_quantized_travel_is_used_and_draft_cannot_promote_itself():
    matrix=np.array([[.02,.95],[-.91,-.03]]);samples=[]
    for i,travel in enumerate((4.867406234741338,4.8674062347408835)):
        samples.append(dict(slot=i+1,actualTravelUm=travel,fit=dict(referenceCenterOffsetXY_um=(matrix[:,i]*travel).tolist(),matchedZ_um=.1*travel)))
    result=build_axis_model(samples);np.testing.assert_allclose(result['imageShiftPerActuatorUm'],matrix)
    assert not result['validatedForActuation'] and not result['accuracyValidated'] and not result['pairedHeldOutValidated']


def test_singular_or_unknown_scale_cannot_become_an_axis_model():
    samples=[dict(slot=i,actualTravelUm=1,fit=dict(referenceCenterOffsetXY_um=[1,1],matchedZ_um=0)) for i in (1,2)]
    with pytest.raises(ValueError):build_axis_model(samples)
    samples[0]['actualTravelUm']=0
    with pytest.raises(ValueError):build_axis_model(samples)
