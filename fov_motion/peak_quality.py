"""Legacy 1.1.34 assessment, retained for evidence and regression tests.

Current live matching uses z_search.select_best_plane per the operator's
discrete maximum-score rule. Do not reintroduce this channel/tile veto there.

Mandatory: Do not modify ANY existing MES program, code, or installation file.
Repeated fine stacks can corroborate broad peaks and broad channel maxima
only with explicit score support. Other rejection flags are preserved.
"""
import numpy as np

BROAD='Broad or competing axial peak'
EDGE='Axial optimum is at the stack boundary'
CHANNEL='Channels disagree about axial position'


def edge_recenter_z(result, profile, flags, best):
    """Propose a measured edge plane for a search, independent of peak acceptance."""
    if flags != [EDGE] or best not in (0, len(profile)-1):
        return None
    ordered = profile[::-1] if best == 0 else profile
    rises = np.diff(ordered)
    if ordered[-1] < .5 or ordered[-1]-ordered[0] < .02 or rises[-1] < .005 or np.any(rises < 0):
        return None

    offset = result['zOffsetFromStackCenter_um']
    step = result['zSampling_um']
    channels = np.asarray(result.get('channelOffsetsZ_um', []), float)
    tiles = np.asarray(result.get('tileOffsetsZ_um', []), float)
    tiles = tiles[np.isfinite(tiles)]
    if not len(channels) or not np.all(abs(channels-offset) <= step+1e-8):
        return None
    if len(tiles) < 3 or np.mean(abs(tiles-offset) <= step+1e-8) < .75:
        return None
    return float(result['zPositions_um'][best])


def _tile_score_support(result, offset, tolerance_um):
    """Count tiles whose image score at the candidate is close to their best."""
    profiles=np.asarray(result.get('tileProfiles',[]),float)
    z=np.asarray(result.get('zPositions_um',[]),float)
    offsets=np.asarray(result.get('tileOffsetsZ_um',[]),float)
    if profiles.ndim!=2 or z.ndim!=1 or len(z)<3 or profiles.shape!=(len(offsets),len(z)):
        return 0,0.,False
    informative=np.isfinite(profiles).all(axis=1)&(np.max(profiles,axis=1)>=.5)&(np.ptp(profiles,axis=1)>=.005)
    profiles=profiles[informative];offsets=offsets[informative]
    if not len(profiles):return 0,0.,False
    at_candidate=np.asarray([np.interp(result['matchedZ_um'],z,p) for p in profiles])
    support=np.max(profiles,axis=1)-at_candidate<=.02
    interior=(np.argmax(profiles,axis=1)>0)&(np.argmax(profiles,axis=1)<len(z)-1)
    localized=bool(np.any(support&interior&(abs(offsets-offset)<=tolerance_um)))
    return len(profiles),float(np.mean(support)),localized


def _within_xy_tolerance(result,tolerance_um):
    xy=np.asarray(result.get('referenceCenterOffsetXY_um',[]),float)
    return bool(xy.shape==(2,) and np.all(abs(xy)<=tolerance_um))


def _previous_xy_within_tolerance(result,tolerance_um):
    # A small deliberate XY correction need not discard prior axial evidence
    # if a NEW completed frame subsequently verified the lateral residual.
    fresh=result.get('freshVerification',{})
    xy=np.asarray(fresh.get('residual_xyz_um',[]),float)
    return _within_xy_tolerance(result,tolerance_um) or bool(
        fresh.get('xy_valid') is True and xy.shape==(3,) and np.isfinite(xy).all() and
        np.all(abs(xy[:2])<=tolerance_um))


def _channel_score_support(result):
    """Broad channels can support one depth despite different fitted maxima.

    Require every channel to be informative, unimodal and near its own best.
    Relative contrast caps the allowance, so a sharp conflicting peak cannot
    pass merely because its absolute correlation is high.
    """
    profiles=np.asarray(result.get('channelProfiles',[]),float)
    z=np.asarray(result.get('zPositions_um',[]),float)
    if profiles.ndim!=2 or z.ndim!=1 or len(z)<3 or profiles.shape[1]!=len(z) or not np.isfinite(profiles).all():
        return False,[],[]
    losses=[];allowances=[];valid=[]
    for p in profiles:
        k=int(np.argmax(p));contrast=float(np.ptp(p))
        loss=float(p[k]-np.interp(result['matchedZ_um'],z,p))
        allowance=min(.01,max(.002,.2*contrast))
        shape=np.all(np.diff(p[:k+1])>=-1e-4) and np.all(np.diff(p[k:])<=1e-4)
        valid.append(p[k]>=.5 and contrast>=.005 and shape and loss<=allowance)
        losses.append(loss);allowances.append(allowance)
    return bool(len(valid)>=2 and all(valid)),losses,allowances


def assess_peak(result,tolerance_um,previous_peak_z=None,*,previous_stack=None):
    out=dict(result);flags=list(result['qualityFlags']);p=np.asarray(result['znccProfile'],float)
    finite=p.ndim==1 and len(p)>=3 and np.isfinite(p).all()
    k=int(np.argmax(p)) if finite else 0
    interior=finite and 0<k<len(p)-1
    unique=finite and np.count_nonzero(np.isclose(p,p[k],atol=1e-7,rtol=0))==1
    unimodal=bool(interior and np.all(np.diff(p[:k+1])>=0) and np.all(np.diff(p[k:])<=0))
    contrast=float(min(p[k]-p[0],p[k]-p[-1])) if interior else 0.
    offset=float(result['zOffsetFromStackCenter_um']);tiles=np.asarray(result.get('tileOffsetsZ_um',[]),float)
    tiles=tiles[np.isfinite(tiles)];channels=np.asarray(result.get('channelOffsetsZ_um',[]),float)
    channel_ok=bool(len(channels)>0 and np.isfinite(channels).all() and np.all(abs(channels-offset)<=tolerance_um))
    tile_fraction=float(np.mean(abs(tiles-offset)<=tolerance_um)) if len(tiles) else 0.
    spatial_ok=bool(len(tiles)>=3 and tile_fraction>=.75 and channel_ok)
    fine=bool(result['zSampling_um']<=2*tolerance_um+1e-8)
    prior_ok=bool(previous_peak_z is not None and np.isfinite(previous_peak_z) and
        abs(result['matchedZ_um']-previous_peak_z)<=max(2*tolerance_um,2*result['zSampling_um']))
    resolved=bool(interior and unique and unimodal and contrast>=.001 and result['jointZncc']>=.5 and channel_ok and fine)
    supported=resolved and spatial_ok
    rescued=bool(BROAD in flags and supported and prior_ok)
    score_tiles,score_fraction,localized=_tile_score_support(result,offset,tolerance_um)
    previous=previous_stack or {}
    prior_assessment=previous.get('axialPeakAssessment',{})
    depth_delta=abs(result['matchedZ_um']-previous['matchedZ_um']) if previous else None
    repeated=bool(flags==[BROAD] and resolved and not supported and previous and
        not previous.get('rawQualityFlags',previous['qualityFlags']) and depth_delta<=tolerance_um and
        previous['zSampling_um']<=2*tolerance_um+1e-8 and prior_assessment.get('uniqueInteriorMaximum') and
        prior_assessment.get('monotonicShoulders') and prior_assessment.get('minimumShoulderContrast',0)>=.01 and
        prior_assessment.get('channelsWithinTolerance') and previous['jointZncc']>=.5 and
        len(channels)>=2 and result.get('channelIndicesUsed')==previous.get('channelIndicesUsed') and
        abs(offset)<=tolerance_um and _within_xy_tolerance(result,tolerance_um) and _previous_xy_within_tolerance(previous,tolerance_um) and
        score_tiles>=3 and score_fraction>=.75 and localized and
        prior_assessment.get('nearBestInformativeTiles',0)>=3 and prior_assessment.get('nearBestTileFraction',0)>=.75 and
        prior_assessment.get('localizedTileWithinTolerance'))
    channels_near_best,channel_losses,channel_allowances=_channel_score_support(result)
    soft_flags={BROAD,CHANNEL}
    plateau_confirmed=bool(previous and set(flags).issubset(soft_flags) and
        set(previous.get('rawQualityFlags',previous['qualityFlags'])).issubset(soft_flags) and
        interior and unique and unimodal and contrast>=.001 and result['jointZncc']>=.5 and fine and
        depth_delta<=tolerance_um and previous['zSampling_um']<=2*tolerance_um+1e-8 and
        prior_assessment.get('uniqueInteriorMaximum') and prior_assessment.get('monotonicShoulders') and
        prior_assessment.get('minimumShoulderContrast',0)>=.01 and previous['jointZncc']>=.5 and
        channels_near_best and prior_assessment.get('channelsNearBest') and
        result.get('channelIndicesUsed')==previous.get('channelIndicesUsed') and
        abs(offset)<=tolerance_um and _within_xy_tolerance(result,tolerance_um) and _previous_xy_within_tolerance(previous,tolerance_um) and
        score_tiles>=3 and score_fraction>=.75 and localized and
        prior_assessment.get('nearBestInformativeTiles',0)>=3 and prior_assessment.get('nearBestTileFraction',0)>=.75 and
        prior_assessment.get('localizedTileWithinTolerance'))
    if rescued or repeated:flags.remove(BROAD)
    if plateau_confirmed:flags=[flag for flag in flags if flag not in soft_flags]
    if 'Competing XY matches' in flags:classification='ambiguous_xy_correspondence'
    elif not finite:classification='flat_or_insufficient_axial_information'
    elif not interior:classification='peak_at_search_edge'
    elif contrast<.001:classification='flat_or_insufficient_axial_information'
    elif not unique or not unimodal:classification='competing_or_irregular_peaks'
    elif plateau_confirmed:classification='channel_plateau_confirmed_across_stacks'
    elif repeated:classification='broad_peak_confirmed_across_stacks'
    elif not spatial_ok:classification='tile_or_channel_depth_disagreement'
    elif rescued:classification='broad_single_peak_spatially_supported'
    elif flags:classification='unresolved_peak_quality'
    else:classification='accepted_interior_peak'
    out.update(qualityFlags=flags,rawQualityFlags=list(result['qualityFlags']),quality='review_required' if flags else 'consistent_match',
        axialLocalizationSupported=supported or repeated or plateau_confirmed,
        axialPeakAssessment=dict(classification=classification,refinedBroadPeakAccepted=rescued,
            channelPlateauConfirmed=plateau_confirmed,channelsNearBest=channels_near_best,
            channelScoreLosses=channel_losses,channelScoreAllowances=channel_allowances,
            repeatedStackPeakAccepted=repeated,consecutiveDepthDifference_um=depth_delta,
            nearBestInformativeTiles=score_tiles,nearBestTileFraction=score_fraction,localizedTileWithinTolerance=localized,
            edgeRecenterZ_um=edge_recenter_z(result,p,flags,k) if finite and not interior else None,
            tileSupportFraction=tile_fraction,informativeTiles=len(tiles),channelsWithinTolerance=channel_ok,
            uniqueInteriorMaximum=bool(interior and unique),monotonicShoulders=unimodal,
            minimumShoulderContrast=contrast,previousDepthConsistent=prior_ok,
            independentPhysicalUncertaintyValidated=False,requiresFreshFrameVerification=True))
    return out
