"""Pure saved-profile/synthetic confidence tests; no controller or acquisition.
Mandatory: Do not modify ANY existing MES program, code, or installation file.
"""
import numpy as np
import pytest
import json
from pathlib import Path
from fov_motion.peak_quality import assess_peak,BROAD,EDGE


def saved_channel_plateau():
    # Owning test for this numeric JSON fixture; no hardware/native files touched.
    path=Path(__file__).parent/'fixtures/channel_plateau_20261120.json'
    if not path.is_file():pytest.skip('Optional private captured-depth fixture is not distributed')
    return json.loads(path.read_text(encoding='utf-8-sig'))


def test_real_broad_channel_maxima_use_score_support_and_repeated_depth():
    saved=saved_channel_plateau();previous=assess_peak(saved['previous'],1)
    raw=saved['current'];out=assess_peak(raw,1,previous['matchedZ_um'],previous_stack=previous)
    assert raw['qualityFlags']==['Channels disagree about axial position']
    assert not out['qualityFlags'] and out['axialLocalizationSupported']
    assert out['axialPeakAssessment']['channelPlateauConfirmed']
    assert abs(out['zOffsetFromStackCenter_um'])<=1
    assert not assess_peak(raw,1)['axialLocalizationSupported']


@pytest.mark.parametrize('verified',[True,False])
def test_prior_xy_correction_needs_fresh_measured_residual_for_plateau_evidence(verified):
    saved=saved_channel_plateau();previous=assess_peak(saved['previous'],1)
    previous['referenceCenterOffsetXY_um']=[1.14,.37]
    previous['freshVerification']=dict(xy_valid=verified,residual_xyz_um=[.1,.1,0])
    out=assess_peak(saved['current'],1,previous['matchedZ_um'],previous_stack=previous)
    assert out['axialPeakAssessment']['channelPlateauConfirmed'] is verified


@pytest.mark.parametrize('change',[
    {'channelProfiles':[[.55,.55,.99,.55,.55,.55,.55],[.55,.55,.55,.55,.99,.55,.55]]},
    {'qualityFlags':['Channels disagree about axial position','Competing XY matches']},
    {'referenceCenterOffsetXY_um':[1.01,0]},
    {'matchedZ_um':-17255.5},
])
def test_plateau_confirmation_does_not_hide_sharp_conflicts_or_other_flags(change):
    saved=saved_channel_plateau();previous=assess_peak(saved['previous'],1)
    out=assess_peak(dict(saved['current'],**change),1,previous['matchedZ_um'],previous_stack=previous)
    assert not out['axialPeakAssessment']['channelPlateauConfirmed']


def fine_profile():
    return dict(qualityFlags=[BROAD],znccProfile=[.96582184,.96969362,.97232208,.97436353,.97324080,.97055042,.96534715],
        zOffsetFromStackCenter_um=.0725876,matchedZ_um=-16976.6274124,zSampling_um=.5,jointZncc=.97436353,
        tileOffsetsZ_um=[-.089991,.085671,.210666,.143479],channelOffsetsZ_um=[.202289,-.158420])


def test_observed_refined_peak_is_not_confused_with_competing_peaks():
    source=fine_profile();r=assess_peak(source,1,previous_peak_z=-16976.747944)
    assert not r['qualityFlags'] and r['axialLocalizationSupported']
    assert r['axialPeakAssessment']['classification']=='broad_single_peak_spatially_supported'
    assert source['qualityFlags']==[BROAD] # audit evidence is unchanged


def test_true_ambiguity_flatness_boundary_or_disagreement_never_rescued():
    for updates in [dict(znccProfile=[.95,.974,.96,.975,.96,.974,.95]),
        dict(znccProfile=[.974]*7),dict(znccProfile=np.linspace(.95,.98,7).tolist()),
        dict(tileOffsetsZ_um=[-2,-1.5,1.5,2]),dict(channelOffsetsZ_um=[-2,2]),dict(jointZncc=.3)]:
        r=assess_peak(dict(fine_profile(),**updates),1,-16976.7)
        assert BROAD in r['qualityFlags'] and not r['axialPeakAssessment']['refinedBroadPeakAccepted']
    for previous in (None,-16960):
        assert BROAD in assess_peak(fine_profile(),1,previous)['qualityFlags']


def test_other_rejection_flags_are_preserved_even_with_a_supported_broad_peak():
    source=fine_profile();source['qualityFlags'].append('XY optimum is at the search boundary')
    r=assess_peak(source,1,-16976.7)
    assert r['qualityFlags']==['XY optimum is at the search boundary']


def test_edge_slopes_point_to_measured_plane_without_accepting_a_peak():
    low = dict(fine_profile(), qualityFlags=[EDGE], zPositions_um=[-12,-8,-4,0,4,8,12],
        znccProfile=[.790,.735,.639,.556,.480,.413,.356], zSampling_um=4,
        zOffsetFromStackCenter_um=-12, matchedZ_um=-12, jointZncc=.790,
        tileOffsetsZ_um=[-12]*4, channelOffsetsZ_um=[-12,-9.93])
    high = dict(low, znccProfile=low['znccProfile'][::-1], zOffsetFromStackCenter_um=12,
        matchedZ_um=12, tileOffsetsZ_um=[12]*4, channelOffsetsZ_um=[12,9.93])
    for profile in (low, high):
        out = assess_peak(profile, 1)
        assert out['axialPeakAssessment']['edgeRecenterZ_um'] == profile['matchedZ_um']
        assert out['qualityFlags'] == [EDGE] and not out['axialLocalizationSupported']

    for updates in (
        dict(znccProfile=[.79,.789,.78,.77,.76,.75,.74]),
        dict(znccProfile=[.79,.72,.74,.55,.48,.43,.35]),
        dict(channelOffsetsZ_um=[-12,12]),
        dict(tileOffsetsZ_um=[-12,-12,0,12]),
        dict(qualityFlags=[EDGE,'Competing XY matches']),
    ):
        out = assess_peak(dict(low, **updates), 1)
        assert out['axialPeakAssessment']['edgeRecenterZ_um'] is None


def consecutive_fine_stacks():
    previous=dict(qualityFlags=[],znccProfile=[.880,.889,.897,.881,.827],
        zOffsetFromStackCenter_um=-.36,matchedZ_um=-.36,zSampling_um=2,jointZncc=.897,
        zPositions_um=[-4,-2,0,2,4],referenceCenterOffsetXY_um=[-.36,.44],channelIndicesUsed=[0,1],
        channelOffsetsZ_um=[-.32,-.42],tileOffsetsZ_um=[2,1.14,-.78,-1.21],
        tileProfiles=[[.801,.821,.842,.862,.842],[.928,.943,.957,.960,.923],
                      [.887,.889,.891,.876,.828],[.902,.909,.908,.871,.800]])
    current=dict(qualityFlags=[BROAD],znccProfile=[.884,.886,.891,.8934,.886],
        zOffsetFromStackCenter_um=.77,matchedZ_um=.37,zSampling_um=1,jointZncc=.8934,
        zPositions_um=[-2.4,-1.4,-.4,.6,1.6],referenceCenterOffsetXY_um=[-.27,.42],channelIndicesUsed=[0,1],
        channelOffsetsZ_um=[1.09,.13],tileOffsetsZ_um=[2,2,.73,-2],
        tileProfiles=[[.81555,.82562,.83736,.85611,.86889],[.94487,.94969,.95728,.96250,.96281],
                      [.88630,.88607,.88838,.89027,.88384],[.89839,.89725,.89732,.89136,.87064]])
    return assess_peak(previous,1),current


def test_consistent_consecutive_stacks_can_confirm_a_broad_peak_with_weak_tile_maxima():
    previous,current=consecutive_fine_stacks()
    assert BROAD in assess_peak(current,1,previous['matchedZ_um'])['qualityFlags']
    result=assess_peak(current,1,previous['matchedZ_um'],previous_stack=previous)
    quality=result['axialPeakAssessment']
    assert quality['repeatedStackPeakAccepted'] and quality['tileSupportFraction']==.25
    assert quality['nearBestTileFraction']==1 and quality['requiresFreshFrameVerification']
    assert result['axialLocalizationSupported'] and not result['qualityFlags']
    assert result['rawQualityFlags']==[BROAD]


@pytest.mark.parametrize('change',[
    {'channelOffsetsZ_um':[.7,-.8]},
    {'channelOffsetsZ_um':[.7],'channelIndicesUsed':[0]},
    {'referenceCenterOffsetXY_um':[1.01,.4]},
    {'zPositions_um':[-1.4,-.4,.6,1.6,2.6],'matchedZ_um':1.37},
    {'tileProfiles':[[.99,.75,.6,.5,.45]]*3+[[.89,.887,.888,.893,.885]]},
    {'qualityFlags':[BROAD,'Competing XY matches']},
])
def test_repeat_agreement_does_not_override_conflicts(change):
    previous,current=consecutive_fine_stacks()
    result=assess_peak(dict(current,**change),1,previous['matchedZ_um'],previous_stack=previous)
    assert BROAD in result['qualityFlags'] and not result['axialPeakAssessment']['repeatedStackPeakAccepted']
