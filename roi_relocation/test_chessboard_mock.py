"""Offline footprint/profile safeguards for the configuration-only Chessboard test.
Mandatory: Do not modify ANY existing MES program, code, or installation file.
"""
import numpy as np
import pytest
from scipy.spatial.transform import Rotation
from roi_relocation.chessboard_mock import prepare

def inputs():
    p=dict(scanMode=3,keepSampleNumberPerCycle=False,centerPoints=[[5,-5],[4,-4],[-100,-102]],edgeSize=10,pixelSizeX=.5,pixelSizeY=.5,rotation=Rotation.from_euler('x',20,degrees=True).as_quat().tolist())
    s=dict(stopped=True,mode=dict(ao2pConfirmed=True),rotation=np.eye(3).tolist(),translation=[-50,-50,0],width=100,height=100,objectiveUm=-200,fastZUm=0)
    return p,s

def test_translation_preserves_spacing_orientation_and_sampling():
    p,s=inputs();r=prepare(p,s);a=np.asarray(p['centerPoints']);b=np.asarray(r['targetCenters'])
    np.testing.assert_allclose(b[:,0]-b[:,1],a[:,0]-a[:,1]);np.testing.assert_allclose(b.mean(axis=1),[0,0,-200])
    assert {k:v for k,v in r['pattern'].items() if k!='centerPoints'}=={k:v for k,v in p.items() if k!='centerPoints'}
    assert r['physicalMoveRequested'] is False and r['cellIdentityVerified'] is False

def test_rejects_footprint_not_just_centers_and_profile_changes():
    p,s=inputs();s['width']=12
    with pytest.raises(ValueError,match='footprint'):prepare(p,s)
    p,s=inputs();p['keepSampleNumberPerCycle']=True
    with pytest.raises(ValueError,match='profile'):prepare(p,s)
