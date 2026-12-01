"""Geometry, sign, rotation and vector tests; no microscope/API connection.
Mandatory: Do not modify ANY existing MES program, code, or installation file.
"""
import numpy as np
import pytest
from scipy.spatial.transform import Rotation
from roi_relocation.core import anchor_transform,fit_landmarks,transform_geometry,roi_geometry,from_registration


def metadata():
    return dict(CoordinateMap=dict(coordinateMapFormatVersion=2,mainPatternMapIdx=0,maps=[dict(patternIdx=0,
        measurementROIs=dict(lowerLeftFramePix=[0,0],upperRightFramePix=[3,3]),
        contours=[[[0,2,2,0],[0,0,2,2],[-100,-100,-100,-100]]],layerOffsetVectors=[[0,0],[0,0],[-2,2]])],
        sections=[dict(mapIdxs=0)]))


def test_rigid_relocation_rotates_offsets_without_translating_them_twice():
    source=metadata();r=Rotation.from_euler('y',10,degrees=True).as_matrix();t=anchor_transform([1,1,-100],[20,-5,-200],r)
    out=transform_geometry(source,t);old=roi_geometry(source)[0];new=roi_geometry(out)[0]
    np.testing.assert_allclose(new['centerXYZ_um'],[20,-5,-200])
    offsets=np.array(new['layerOffsetsXYZ_um']);np.testing.assert_allclose(offsets,np.array(old['layerOffsetsXYZ_um'])@r.T)
    points=np.array(old['outlineXYZ_um']);np.testing.assert_allclose(t.inverse().points(t.points(points)),points,atol=1e-10)
    np.testing.assert_allclose(np.linalg.norm(t.points(points[1])-t.points(points[0])),np.linalg.norm(points[1]-points[0]))
    assert source['CoordinateMap']['maps'][0]['contours'][0][2][0]==-100


def test_three_dimensional_landmarks_recover_tilt_with_heldout_checks():
    a=np.array([[0,0,0],[100,0,0],[0,100,0],[0,0,50],[50,20,-10]],float)
    r=Rotation.from_euler('xyz',[1,2,3],degrees=True).as_matrix();b=a@r.T+[7,-4,20]
    t,q=fit_landmarks(a,b,.01)
    np.testing.assert_allclose(t.points(a),b,atol=1e-10);assert q['withinTolerance'] and len(q['heldOutResidualsUm'])==5
    with pytest.raises(ValueError,match='collinear'):fit_landmarks([[0,0,0],[1,0,0],[2,0,0]],[[0,0,0],[1,0,0],[2,0,0]])


def test_registration_transform_uses_actual_viewport_and_not_stage_encoder_shift():
    old=dict(geomTransTransl=[10,20,-100],geomTransRot=[0,0,0,1],width=100,height=80)
    current=dict(old,geomTransTransl=[-200,-100,-500])
    result=dict(referenceCenterOffsetXY_um=[3,-2],matchedZ_um=8)
    t=from_registration(old,current,result)
    np.testing.assert_allclose(t.points([60,60,-100]),[-147,-62,-492])
    np.testing.assert_allclose(t.points([61,62,-103]),[-146,-60,-495])


def test_time_varying_maps_and_reflection_not_accepted():
    source=metadata();source['CoordinateMap']['sections'][0]['mapIdxs']=[0,1]
    with pytest.raises(ValueError,match='Time-varying'):roi_geometry(source)
    with pytest.raises(ValueError,match='proper rigid'):anchor_transform([0,0,0],[0,0,0],np.diag([-1,1,1]))


def test_ragged_lines_preserve_pixel_rectangles_and_every_xyz_point():
    from copy import deepcopy
    from roi_relocation.core import transform_line_pattern
    m=metadata();active=m['CoordinateMap']['maps'][0];active.pop('contours');active.pop('layerOffsetVectors')
    active['driftEndPoints']=[[[0,2],[3,4],[-100,-100]],[[5,6,7],[8,9,10],[-101,-102,-103]]]
    active['measurementROIs']=[dict(lowerLeftFramePix=[0,0],upperRightFramePix=[2,0]),dict(lowerLeftFramePix=[3,0],upperRightFramePix=[7,0])]
    before=deepcopy(m);t=anchor_transform([0,0,-100],[10,-6,-96]);changed=transform_geometry(m,t)
    assert m==before and changed['CoordinateMap']['maps'][0]['measurementROIs']==active['measurementROIs']
    for a,b in zip(roi_geometry(m),roi_geometry(changed)):
        np.testing.assert_allclose(t.points(a['outlineXYZ_um']),b['outlineXYZ_um'])
    pattern=dict(scanMode=5,guideLine=active['driftEndPoints'],rotation=[0,0,0,1],pixelSize=.5)
    p=transform_line_pattern(pattern,t)
    np.testing.assert_allclose(np.array(p['guideLine'][1]).T,t.points(np.array(pattern['guideLine'][1]).T))
    assert p['pixelSize']==pattern['pixelSize']


def test_singleton_contour_shape_and_bad_landmark_fit():
    m=metadata();active=m['CoordinateMap']['maps'][0];active['contours']=active['contours'][0]
    changed=transform_geometry(m,anchor_transform([0,0,0],[1,2,3]))
    assert np.asarray(changed['CoordinateMap']['maps'][0]['contours']).shape==(3,4)
    a=np.array([[0,0,0],[10,0,0],[0,10,0],[0,0,10]])
    b=a.copy();b[3]+=[4,1,3]
    _,q=fit_landmarks(a,b,.1);assert not q['withinTolerance']
