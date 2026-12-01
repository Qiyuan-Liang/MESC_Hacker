"""No live API/hardware: rigid frame reuse and sampling-preserving proposals.
Mandatory: Do not modify ANY existing MES program, code, or installation file.
"""
from copy import deepcopy
import numpy as np
import pytest
from scipy.spatial.transform import Rotation
from mesc_reader_app.roi_transfer import successful_match_record,transform_pattern,read_proposal


def test_load_guidance_names_expected_profile_and_does_not_offer_replay_after_unknown():
    from mesc_reader_app.roi_transfer import roi_load_guidance

    _, steps = roi_load_guidance('MatchedROI:Profile: incompatible mode', 3)
    assert 'recorded absolute coordinates' in steps and 'Chessboard' in steps
    _, steps = roi_load_guidance('No verified MES reply; no operation will be resent', 5)
    assert 'audit' in steps and 'read-only check' in steps
    _, steps = roi_load_guidance('MatchedROI:Bounds: outside the envelope', 5)
    assert 'displayed FOV' in steps and 'failing axis' in steps and 'Match FOV' not in steps


def test_roi_load_does_not_depend_on_xy_readback_or_motion_approval_expiry():
    import time
    from mesc_reader_app.roi_transfer import native_load_block

    pattern = dict(scanMode=3, keepSampleNumberPerCycle=False)
    match = dict(expiresAt=time.time()-60, finalFocus={'matlabPid':1})
    assert native_load_block(match, pattern) is None
    assert native_load_block(match, dict(pattern, keepSampleNumberPerCycle=True)) is None
    assert native_load_block(dict(match, finalFocus=None), pattern)


def matched():
    return dict(state='matched',hardwareConvergenceVerified=True,roiRelocationEvidence=dict(
        sourceFrame=dict(fileUuid='file',spaceName='space1',scanner='AO1'),
        oldViewport=dict(geomTransTransl=[-50,-50,-100],geomTransRot=[0,0,0,1],width=100,height=100),
        currentViewport=dict(translationUm=[-100,-100,-400],rotationQuaternion=[1,0,0,0],widthUm=200,heightUm=200),
        referenceOffsetXY_um=[2,-3]))


def test_transform_uses_native_frame_not_stage_displacement():
    r=matched();r['final_xyz_um']=[999,888,777];p=successful_match_record(r)
    np.testing.assert_allclose(np.array(p['matrix'])[:3,3],[2,-3,-300])
    for state in ('stopped_no_peak','iteration_limit'):
        with pytest.raises(ValueError):successful_match_record(dict(r,state=state))
    with pytest.raises(ValueError):successful_match_record(dict(r,requiresHardwareReconciliation=True))


def test_panned_zoomed_fov_anchor_does_not_add_a_false_roi_translation():
    r=matched();old=r['roiRelocationEvidence']['oldViewport'];old.update(width=500,height=500,geomTransTransl=[-250,-250,-100])
    # A different crop of the same fixed sample, with a measured center offset.
    new=r['roiRelocationEvidence']['currentViewport'];new.update(widthUm=200,heightUm=300,translationUm=[-60,-180,-100])
    r['roiRelocationEvidence']['referenceOffsetXY_um']=[-40,30]
    record=successful_match_record(r)
    np.testing.assert_allclose(record['matrix'],np.eye(4),atol=1e-12)
    original=dict(guideLine=[[[260,280],[0,10],[-100,-100]]],pixelSize=.5,driftLength=10)
    assert transform_pattern(original,record['matrix'])==original


def test_roi_translation_uses_absolute_anchors_and_preserves_recorded_rotation():
    result = matched()
    # The new image origin and XY offset are in a view rotated by 90°.
    view = result['roiRelocationEvidence']['currentViewport']
    view.update(translationUm=[100,-100,-400],
                rotationQuaternion=[2**-.5,0,0,2**-.5])
    record = successful_match_record(result)
    np.testing.assert_allclose(np.asarray(record['matrix'])[:3,3], [3,2,-300], atol=1e-12)
    original = dict(centerPoints=[[10],[20],[-50]], rotation=[.5,0,0,3**.5/2])
    relocated = transform_pattern(original, record['matrix'])
    assert relocated['rotation'] == original['rotation']
    np.testing.assert_allclose(relocated['centerPoints'], [[13],[22],[-350]])


@pytest.mark.parametrize('mode',range(1,9))
def test_all_pattern_proposals_preserve_sampling_and_sizes(mode):
    pattern=dict(scanMode=mode,centerPoints=[[1,2],[3,4],[5,6]],rotation=[0,0,0,1],
        pixelSize=.5,pixelSizeX=.625,pixelSizeY=.5,driftLength=8,displayAverage=3,edgeSize=10,
        xySize=10,zSize=20,voxelSizeZ=2,lineLength=10,scanAngle=0,keepSampleNumberPerCycle=True)
    original=deepcopy(pattern);m=np.eye(4);m[:3,:3]=Rotation.from_euler('z',15,degrees=True).as_matrix();m[:3,3]=[10,20,-30]
    out=transform_pattern(pattern,m);assert original==pattern
    for k in set(pattern)-{'centerPoints','rotation'}:assert out[k]==pattern[k]
    np.testing.assert_allclose(out['centerPoints'],m[:3,:3]@np.array(pattern['centerPoints'])+m[:3,3,None])
    m[0,0]*=2
    with pytest.raises(ValueError):transform_pattern(pattern,m)


def test_ragged_guides_and_singleton_centers():
    m=np.eye(4);m[:3,3]=[1,2,3]
    p=dict(guideLine=[[[0,1],[0,1],[0,1]],[[1,2,3],[4,5,6],[7,8,9]]])
    np.testing.assert_allclose(transform_pattern(p,m)['guideLine'][1],np.array(p['guideLine'][1])+m[:3,3,None])
    assert transform_pattern(dict(centerPoints=[0,0,0]),m)['centerPoints']==[1,2,3]


def test_one_match_reusable_across_sessions_but_not_unrelated_frames():
    record=successful_match_record(matched())
    class Fake:
        def connect(self):return self
        def close(self):pass
        def query(self,*args):return dict(uuid='file')
        def unit_metadata(self,h,key):
            if key=='BaseUnitMetadata':return dict(uuid='unit',isBeingRecorded=False,methodType='multiROILineScan',spaceName='space1',scanner='AO1')
            if key=='CoordinateMap':return dict(coordinateMapFormatVersion=2,mainPatternMapIdx=0,maps=[dict(patternIdx=1)])
            return dict(scanPatterns=dict(patterns=[{},dict(scanMode=5,guideLine=[[[0,1],[0,0],[0,0]]],pixelSize=.5,driftLength=8)]))
    for session in (0,3,9):
        p=read_proposal(f'12,{session},3','unit',record,Fake)
        assert not p['nativeWriteAllowed'] and p['translatedPattern']['pixelSize']==.5
    bad=deepcopy(record);bad['sourceFrame']['fileUuid']='other'
    with pytest.raises(ValueError,match='different coordinate frame'):read_proposal('12,0,3','unit',bad,Fake)


def test_menu_requires_match_and_never_offers_background_destination(qtbot,monkeypatch,tmp_path):
    from types import SimpleNamespace
    from mesc_reader_app.femto_window import FemtoMainWindow
    w=FemtoMainWindow();qtbot.addWidget(w);w.connection_timer.stop()
    unit=SimpleNamespace(method=6,api_handle='12,0,3',background=False)
    monkeypatch.setattr(w,'selected_units',lambda:[unit])
    action=[a for a in w.create_source_menu(tmp_path/'source.mesc').actions() if a.text()=='load ROIs (translated)'][0]
    assert not action.isEnabled()
    w.roi_match_record=successful_match_record(matched())
    w.femto_connected=True
    action=[a for a in w.create_source_menu(tmp_path/'source.mesc').actions() if a.text()=='load ROIs (translated)'][0]
    assert action.isEnabled();w.invalidate_roi_match();assert w.roi_match_record is None
    w.close()


def test_disk_special_scan_recovers_source_pattern_and_translates_linked_anchor(fixture_file, tmp_path, monkeypatch):
    import h5py
    import json
    from mesc_reader_app import match_reference
    from mesc_reader_app.reader import index_file
    from mesc_reader_app.roi_transfer import read_disk_proposal

    monkeypatch.setattr(match_reference, 'PROJECT_ROOT', tmp_path)
    pattern = dict(guideLine=[[[1,2],[3,4],[5,6]]], pixelSize=.5, driftLength=8)
    with h5py.File(fixture_file, 'r+') as file:
        attrs = file['MSession_0/MUnit_2'].attrs
        attrs.update(SpaceName='Default', Scanner='AO1')
        protocol = json.loads(attrs['MultiROIProtocolJSON'])
        protocol['scanPatterns']['patterns'] = [pattern]
        attrs['MultiROIProtocolJSON'] = json.dumps(protocol)
    unit = index_file(fixture_file)[0]
    signature = match_reference.disk_signature(unit.file)
    reference = match_reference.fetch_disk_reference(unit, signature)
    assert reference['identity']['referenceImagePath'] == '/MSession_1/MUnit_0'
    assert reference['pixels'].shape == (2,20,20)
    r = matched()
    r['roiRelocationEvidence']['sourceFrame'] = reference['identity']['sourceFrame']
    record = successful_match_record(r)
    proposal = read_disk_proposal(unit, record)
    assert proposal['originalPattern'] == pattern
    np.testing.assert_allclose(np.array(proposal['translatedPattern']['guideLine'][0]),
                               np.array(pattern['guideLine'][0]) + np.array([2,-3,-300])[:,None])
    assert proposal['translatedPattern']['pixelSize'] == .5
    with h5py.File(fixture_file, 'r+') as file:
        file.attrs['changed'] = True
    with pytest.raises(ValueError, match='changed'):
        read_disk_proposal(unit, record)
