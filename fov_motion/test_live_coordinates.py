"""Regressions from the real rounded-display/native-plane discrepancy.
Mandatory: Do not modify ANY existing MES program, code, or installation file.
No hardware, COM connection or acquisition is used.
"""
import pytest
from fov_motion.native_rig import validate_precise_live_coordinates


def proof():
    return dict(coordinateProof='native_raster_viewport_and_precise_focus_model',
        imageZUm=-17249.76,rasterViewportZUm=-17249.76,focusModelSumUm=-17249.64)


def test_real_display_rounding_case_passes_without_increasing_physical_tolerance():
    assert abs(-17249.76-(-17249.6))>.151
    assert validate_precise_live_coordinates(-17249.76,proof(),dict(modelSumUm=-17249.64,sumUm=-17249.6))


@pytest.mark.parametrize('change',[
    dict(rasterViewportZUm=-17250.76),dict(imageZUm=-17248.76),
    dict(focusModelSumUm=-17249.),dict(focusModelSumUm=float('nan'))])
def test_stale_or_incoherent_coordinates_still_reject(change):
    with pytest.raises(RuntimeError):validate_precise_live_coordinates(-17249.76,dict(proof(),**change),dict(modelSumUm=-17249.64))


def test_legacy_adapter_cannot_claim_precise_proof_or_bypass_its_offset_rule():
    assert not validate_precise_live_coordinates(-17249.76,{},dict(sumUm=-17249.6))


def tolerant_proof(delta=-.25):
    return dict(coordinateProof='native_raster_viewport_and_precise_focus_model_v1217',
        imageZUm=-29401.47+delta,rasterViewportZUm=-29401.47+delta,focusModelSumUm=-29401.47,
        coordinateLabelToleranceUm=.501,focusStableDuringTransfer=True,averagingWaitSeconds=.6)


def test_reported_quarter_micron_label_offset_is_bounded_and_explicit():
    r=tolerant_proof()
    assert validate_precise_live_coordinates(r['imageZUm'],r,dict(modelSumUm=-29401.47,sumUm=-29401.5))
    for delta in (-.502,.6):
        r=tolerant_proof(delta)
        with pytest.raises(RuntimeError):validate_precise_live_coordinates(r['imageZUm'],r,dict(modelSumUm=-29401.47))


@pytest.mark.parametrize('change',[dict(focusStableDuringTransfer=False),dict(coordinateLabelToleranceUm=1),
                                  dict(averagingWaitSeconds=0),dict(rasterViewportZUm=-29402)])
def test_tolerance_does_not_bypass_frame_owner_raster_or_averaging_proofs(change):
    r=dict(tolerant_proof(),**change)
    with pytest.raises(RuntimeError):validate_precise_live_coordinates(r['imageZUm'],r,dict(modelSumUm=-29401.47))
