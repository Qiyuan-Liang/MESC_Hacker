"""Mandatory: Do not modify ANY existing MES program, code, or installation file.
Known synthetic translations/depths; no file/API/hardware access.
"""
import numpy as np
import pytest
from scipy import ndimage
from mesc_reader_app.registration import LinearZNCC, register_plane_pair, register_plane_volume
from mesc_reader_app.registration_source import resolve_reference


def test_broad_single_xy_peak_is_not_its_own_competing_match():
    from mesc_reader_app.registration import _spatial_peak_margin
    y,x=np.mgrid[-30:31,-30:31]
    scores=.75*np.exp(-(x*x+y*y)/(2*25.**2))
    # The old fixed-radius test reports <.01 against the same peak's shoulder.
    outside=x*x+y*y>9
    assert scores[30,30]-scores[outside].max()<.01
    assert _spatial_peak_margin(scores,(30,30)) is None


def test_distinct_near_equal_xy_peaks_and_wide_plateaus_still_reject():
    from mesc_reader_app.registration import _spatial_peak_margin
    y,x=np.mgrid[-30:31,-30:31]
    scores=np.maximum(.8*np.exp(-((x+12)**2+y*y)/8),.795*np.exp(-((x-12)**2+y*y)/8))
    assert _spatial_peak_margin(scores,(30,18))==pytest.approx(.005)
    plateau=np.zeros((21,21));plateau[5:16,5:16]=.8
    assert _spatial_peak_margin(plateau,(10,10))==0


def test_linear_zncc_matches_direct_overlap_and_has_correct_sign():
    rng=np.random.default_rng(33)
    moving=ndimage.gaussian_filter(rng.normal(size=(48,52)),1.)
    fixed=ndimage.shift(moving,(5,-3),order=1,mode='constant')*3+20
    e=LinearZNCC(moving,fixed.shape,10)
    score=e.scores(fixed)
    peak=np.unravel_index(np.argmax(score),score.shape)
    assert (e.ys[peak[0]],e.xs[peak[1]])==(5,-3)
    for dy,dx in [(5,-3),(-2,4),(0,0)]:
        y0,y1=max(0,dy),min(48,48+dy);x0,x1=max(0,dx),min(52,52+dx)
        a=fixed[y0:y1,x0:x1].ravel();b=moving[y0-dy:y1-dy,x0-dx:x1-dx].ravel()
        direct=np.corrcoef(a,b)[0,1]
        assert score[np.where(e.ys==dy)[0][0],np.where(e.xs==dx)[0][0]]==pytest.approx(direct,abs=1e-10)


@pytest.mark.parametrize('xy_method,z_metric', [('zncc','zncc'),('phase_zncc','zncc'),
    ('zncc','gradient_zncc'),('phase_zncc','gradient_zncc')])
def test_joint_xy_z_recovered_under_gain_offset_and_noise(xy_method,z_metric):
    rng=np.random.default_rng(22)
    v=ndimage.gaussian_filter(rng.normal(size=(2,15,88,96)),sigma=(0,1.4,1.4,1.4))
    target=8.3
    plane=.7*v[:,8]+.3*v[:,9]
    r=np.stack([ndimage.shift(a,(3.4,-4.2),order=3,mode='reflect') for a in plane])*2.5+100
    r+=rng.normal(scale=.002,size=r.shape)
    result=register_plane_volume(r,v,pixel_size_xy=(.5,.7),z_positions_um=np.arange(15)*8,max_shift_px=12,
        xy_method=xy_method,z_metric=z_metric)
    np.testing.assert_allclose(result["shiftReferenceToStackYX_px"],[-3.4,4.2],atol=.25)
    assert result["interpolatedPlaneIndex0"]==pytest.approx(target,abs=.35)
    assert result["zOffsetFromStackCenter_um"]==pytest.approx((target-7)*8,abs=2.8)
    assert result["jointZncc"]>(.8 if z_metric=='gradient_zncc' else .9) and result["hardwareCommandAllowed"] is False
    assert result['zMetric']==z_metric and result['xyMethod']==xy_method
    assert bool(result['phaseGuidedPlaneCount'])==(xy_method=='phase_zncc')


def test_phase_assist_uses_overlap_zncc_on_unequal_grids():
    rng=np.random.default_rng(71)
    image=ndimage.gaussian_filter(rng.normal(size=(80,84)),1.2)
    crop=image[5:75,9:79]
    default=register_plane_pair(image,crop,max_shift_px=10)
    phase=register_plane_pair(image,crop,max_shift_px=10,xy_method='phase_zncc')
    assert not phase['phaseProposalUsed']
    assert phase['referenceCenterOffsetYX_px']==default['referenceCenterOffsetYX_px']


def test_gradient_features_keep_different_channels_and_depths_independent():
    from mesc_reader_app.registration import _gradient_magnitude
    a=np.random.default_rng(19).normal(size=(2,4,17,19))
    single=np.hypot(ndimage.sobel(a[1,2],axis=0),ndimage.sobel(a[1,2],axis=1))
    np.testing.assert_allclose(_gradient_magnitude(a)[1,2],single)


def test_even_stack_center_is_between_middle_planes():
    rng=np.random.default_rng(9)
    a=ndimage.gaussian_filter(rng.normal(size=(64,72)),1)
    b=ndimage.gaussian_filter(rng.normal(size=(64,72)),1)
    g=np.exp(-((np.arange(14)-6.5)/2)**2)
    volume=np.stack([weight*a+(1-weight)*b for weight in g])
    result=register_plane_volume(a,volume,z_positions_um=np.arange(14)*8,max_shift_px=6)
    assert result["stackCenterZ_um"]==52
    assert result["zOffsetFromStackCenter_um"]==pytest.approx(0,abs=.2)


def test_flat_and_nonfinite_images_are_rejected():
    with pytest.raises(ValueError,match="informative"):
        register_plane_volume(np.ones((32,32)),np.ones((5,32,32)))
    a=np.ones((32,32));a[4,4]=np.nan
    with pytest.raises(ValueError,match="Nonfinite"):
        register_plane_volume(a,np.ones((5,32,32)))


def test_special_scan_resolves_linked_reference_without_loading_line_data():
    base=dict(methodType='multiROILineScan',backgroundImagePath='/MSession_1/MUnit_2',backgroundImageIdx=[1,2])
    assert resolve_reference('12,0,3',base)=='12,1,2'
    with pytest.raises(ValueError,match='mismatch'):
        resolve_reference('12,0,3',dict(base,backgroundImageIdx=[1,3]))
    with pytest.raises(ValueError,match='linked'):
        resolve_reference('12,0,3',dict(methodType='multiROILineScan'))


@pytest.mark.parametrize('pin',[dict(unitUuid='old-unit'),dict(fileUuid='old-file')])
def test_stale_api_input_identity_rejected_before_pixel_read(monkeypatch,tmp_path,pin):
    from mesc_reader_app import registration_source as source
    monkeypatch.setattr(source,'PROJECT_ROOT',tmp_path)
    def forbidden(*_):raise AssertionError('Pixels must not be read for stale identities')
    monkeypatch.setattr(source,'download_recording',forbidden)
    class API:
        audit=[]
        def connect(self):return self
        def close(self):pass
        def query(self,*_):return dict(uuid='new-file')
        def unit_metadata(self,*_):return dict(uuid='new-unit',isBeingRecorded=False)
    with pytest.raises(ValueError,match='identity changed'):
        source.fetch_pair('12,0,3','12,0,0',factory=API,expected={'12,0,3':pin})


def test_preview_has_no_hardware_controls(qtbot):
    from mesc_reader_app import matching_window as matching
    dialog=matching.FovMatchDialog(); qtbot.addWidget(dialog)
    assert not hasattr(dialog,'xy_button') and not hasattr(dialog,'control_button')
    assert dialog.iterations.value()==5 and dialog.tolerance.value()==1
    assert dialog.job is None and not dialog.run_button.isEnabled()
