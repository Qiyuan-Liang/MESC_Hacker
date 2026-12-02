"""Discrete Z search rules from the operator's saved profiles; no hardware.
Mandatory: Do not modify ANY existing MES program, code, or installation file.
"""
import numpy as np
import pytest
from fov_motion.z_search import select_best_plane


def profile(scores,**kwargs):
    return dict(znccProfile=scores,zPositions_um=list(np.arange(len(scores),dtype=float)-len(scores)//2),
        qualityFlags=[],matchedZ_um=.123,**kwargs)


def test_even_tiny_interior_peak_uses_acquired_plane_not_parabolic_candidate():
    r=select_best_plane(profile([.8,.8+1e-10,.8+2e-10,.8+1e-10,.8]),1)
    assert r['matchedZ_um']==0 and r['zOffsetFromStackCenter_um']==0
    assert r['interpolatedCandidateZ_um']==.123
    assert r['nextZStepScale']==.5 and r['axialLocalizationSupported']


def test_one_ulp_higher_score_is_not_treated_as_a_tie():
    higher=np.nextafter(.8,1.)
    r=select_best_plane(profile([.8,higher,.8,.8,.8]),1)
    assert r['bestPlaneIndex0']==1 and r['jointZncc']==higher
    assert r['axialPeakAssessment']['tiedBestPlaneIndices0']==[1]
    assert r['nextZStepScale']==.5


@pytest.mark.parametrize('scores,best',[
    ([.7,.9,.8,.95,.85,.86,.7],3),([.7,.86,.85,.95,.8,.9,.7],3),
    ([.9,.8,.85,.8,.7],0),([.7,.8,.85,.8,.9],4)])
def test_multiple_peaks_still_select_global_max_and_keep_step(scores,best):
    r=select_best_plane(profile(scores),1)
    assert r['bestPlaneIndex0']==best and r['nextZStepScale']==1
    assert not r['axialLocalizationSupported']


@pytest.mark.parametrize('scores,best',[([.6,.65,.7,.75,.8],4),([.8,.75,.7,.65,.6],0)])
def test_slope_selects_highest_endpoint_and_keeps_step(scores,best):
    r=select_best_plane(profile(scores),1)
    assert r['bestPlaneIndex0']==best and r['nextZStepScale']==1
    assert r['zOffsetFromStackCenter_um']==(-2 if best==0 else 2)


def test_flat_or_tied_scores_prefer_center_without_false_convergence():
    r=select_best_plane(profile([.8]*7),1)
    assert r['matchedZ_um']==0 and r['nextZStepScale']==1 and not r['axialLocalizationSupported']
    tied=select_best_plane(profile([.7,.8,.9,.9,.8]),1)
    assert tied['matchedZ_um']==0


def test_smaller_boundary_uptick_is_not_a_second_observed_interior_peak():
    r=select_best_plane(profile([.7,.8,.95,.85,.7,.71,.72]),1)
    assert r['bestPlaneIndex0']==2 and r['nextZStepScale']==.5
    assert r['axialPeakAssessment']['sampledPeakCount']==1


def test_saved_boundary_and_channel_disagreement_does_not_veto_argmax():
    scores=[.7796603134,.779240641,.7763437644,.7651239029,.7432330232,.7181532349,.687893188]
    r=profile(scores);r['qualityFlags']=['Axial optimum is at the stack boundary','Channels disagree about axial position']
    selected=select_best_plane(r,1)
    assert not selected['qualityFlags'] and len(selected['diagnosticAxialQualityFlags'])==2
    assert selected['matchedZ_um']==-3 and selected['nextZStepScale']==1


def test_xy_or_invalid_data_checks_remain_separate():
    r=profile([.7,.8,.9,.8,.7]);r['qualityFlags']=['Competing XY matches']
    assert select_best_plane(r,1)['qualityFlags']==['Competing XY matches']
    for scores in ([.8,float('nan'),.9],[.8,float('inf'),.9]):
        with pytest.raises(ValueError):select_best_plane(profile(scores),1)
