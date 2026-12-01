"""Discrete best-plane Z search, independent of vendor/hardware access.

Mandatory: Do not modify ANY existing MES program, code, or installation file.
The highest acquired score selects focus; profile shape controls refinement,
not candidate selection. Geometry/XY checks and finite motion budgets remain.
"""
import numpy as np


def select_best_plane(result, tolerance_um):
    out=dict(result)
    p=np.asarray(result['znccProfile'],float)
    z=np.asarray(result['zPositions_um'],float)
    if p.ndim!=1 or len(p)<3 or z.shape!=p.shape or not np.isfinite([p,z]).all() or np.any(np.diff(z)<=0):
        raise ValueError('Require finite scores and increasing physical Z samples')
    center=float((z[0]+z[-1])/2)
    epsilon=64*np.finfo(float).eps*max(1.,float(np.max(abs(p))))
    winners=np.flatnonzero(p.max()-p<=epsilon)
    # Exact/roundoff ties prefer the center, avoiding arbitrary focus drift.
    best=int(winners[np.argmin(abs(z[winners]-center))])
    groups=[];start=0
    for i in range(1,len(p)+1):
        if i<len(p) and abs(p[i]-p[start])<=epsilon:continue
        stop=i-1
        left=start==0 or p[start]>p[start-1]+epsilon
        right=stop==len(p)-1 or p[stop]>p[stop+1]+epsilon
        if left and right and not (start==0 and stop==len(p)-1):
            groups.append((start,stop))
        start=i
    interior=[g for g in groups if g[0]>0 and g[1]<len(p)-1]
    # Endpoints lack two observed shoulders, so they are search boundaries,
    # not extra interior peaks. A smaller tail uptick must not defeat a
    # single observed interior maximum; a boundary winner still keeps step.
    single=len(interior)==1 and interior[0][0]<=best<=interior[0][1]
    classification=('single_interior_peak' if single else 'multiple_peaks' if len(interior)>1
                    else 'flat_profile' if not groups else 'slope_or_boundary_maximum')
    step=float(np.median(np.diff(z)))
    plateau_width=float(z[interior[0][1]]-z[interior[0][0]]) if single else float('inf')
    # No minimum peak height/prominence: even a tiny distinct interior peak wins.
    localized=bool(single and step<=2*tolerance_um+1e-8 and plateau_width<=2*tolerance_um+1e-8)
    raw=list(result.get('rawQualityFlags',result.get('qualityFlags',[])))
    axial={'Broad or competing axial peak','Axial optimum is at the stack boundary',
           'Channels disagree about axial position'}
    flags=[flag for flag in raw if flag not in axial]
    out.update(rawQualityFlags=raw,diagnosticAxialQualityFlags=[flag for flag in raw if flag in axial],
        qualityFlags=flags,quality='review_required' if flags else 'best_sampled_plane',
        interpolatedCandidateZ_um=result.get('matchedZ_um'),
        bestPlaneIndex0=best,bestPlaneNumber1=best+1,interpolatedPlaneIndex0=float(best),
        matchedZ_um=float(z[best]),stackCenterZ_um=center,zOffsetFromStackCenter_um=float(z[best]-center),
        jointZncc=float(p[best]),zSampling_um=step,nextZStepScale=.5 if single else 1.,
        axialLocalizationSupported=localized,
        axialPeakAssessment=dict(classification=classification,sampledPeakCount=len(interior),
            peakPlateauIndices0=[list(g) for g in interior],singleInteriorPeak=single,
            selectedAcquiredPlane=True,tiedBestPlaneIndices0=winners.tolist(),
            minimumPeakProminenceRequired=0.,requiresFreshFrameVerification=True,
            independentPhysicalUncertaintyValidated=False))
    return out
