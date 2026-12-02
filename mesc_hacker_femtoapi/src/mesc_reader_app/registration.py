"""Read-only image registration building blocks; no microscope-control imports.

Mandatory: Do not modify ANY existing MES program, code, or installation file.
Shifts describe image coordinates, never an authorized actuator correction.
Linear overlap ZNCC avoids circular wrap and uses overlap-local means/variances.
"""
from __future__ import annotations

import numpy as np
from scipy import fft, ndimage, optimize


def preprocess(image, smooth=0.8, background=16., *, options=None):
    a = np.asarray(image, dtype=np.float64)
    if a.ndim != 2 or not np.isfinite(a).all() or min(a.shape) < 16:
        raise ValueError("Require finite 2D images at least 16×16")
    opts=dict(mode='bandpass', smoothSigmaPx=smooth, backgroundSigmaPx=background,
              clipPercentiles=[.2,99.8], localNormalize=False)
    opts.update(options or {})
    smooth=float(opts['smoothSigmaPx']);background=float(opts['backgroundSigmaPx'])
    percentiles=np.asarray(opts['clipPercentiles'],float)
    if (not np.isfinite([smooth,background]).all() or not 0<=smooth<=10 or
        not 1<=background<=200 or percentiles.shape!=(2,) or
        not np.isfinite(percentiles).all() or not 0<=percentiles[0]<percentiles[1]<=100 or
        opts['mode'] not in ('bandpass','intensity','gradient')):
        raise ValueError('Invalid image preprocessing settings')
    low, high = np.percentile(a, percentiles)
    a = np.clip(a, low, high)
    a = ndimage.gaussian_filter(a, smooth)
    if opts['mode']!='intensity':
        a -= ndimage.gaussian_filter(a, background)
    if opts['localNormalize']:
        local=ndimage.gaussian_filter(a,background)
        variance=np.maximum(ndimage.gaussian_filter((a-local)**2,background),0)
        a=(a-local)/np.sqrt(variance+max(float(np.mean(variance))*.05,1e-12))
    if opts['mode']=='gradient':
        a=_gradient_magnitude(a)
    a -= a.mean()
    return a.astype(np.float32)


def _gradient_magnitude(a):
    # Sobel along spatial axes only. A leading channel or depth axis must
    # never be smoothed by the edge detector.
    dy=ndimage.correlate1d(ndimage.correlate1d(a,[-1,0,1],axis=-2),[1,2,1],axis=-1)
    dx=ndimage.correlate1d(ndimage.correlate1d(a,[-1,0,1],axis=-1),[1,2,1],axis=-2)
    return np.hypot(dy,dx)


def _integral(a):
    return np.pad(a.cumsum(0, dtype=np.float64).cumsum(1), ((1,0),(1,0)))


def _rect(integral, y0, y1, x0, x1):
    return (integral[np.ix_(y1,x1)]-integral[np.ix_(y0,x1)]
            -integral[np.ix_(y1,x0)]+integral[np.ix_(y0,x0)])


class LinearZNCC:
    def __init__(self, reference, fixed_shape, max_shift, minimum_overlap=.5):
        self.reference = np.asarray(reference, dtype=np.float64)
        hr, wr = self.reference.shape
        hs, ws = fixed_shape
        self.fixed_shape = fixed_shape
        by,bx=np.broadcast_to(np.asarray(max_shift,float),(2,))
        self.ys = np.arange(max(1-hr,int(np.floor((hs-hr)/2-by))),
                            min(hs-1,int(np.ceil((hs-hr)/2+by)))+1)
        self.xs = np.arange(max(1-wr,int(np.floor((ws-wr)/2-bx))),
                            min(ws-1,int(np.ceil((ws-wr)/2+bx)))+1)
        self.y0 = np.maximum(0,self.ys); self.y1 = np.minimum(hs,hr+self.ys)
        self.x0 = np.maximum(0,self.xs); self.x1 = np.minimum(ws,wr+self.xs)
        self.n = np.multiply.outer(self.y1-self.y0,self.x1-self.x0).astype(float)
        ry0, ry1 = self.y0-self.ys, self.y1-self.ys
        rx0, rx1 = self.x0-self.xs, self.x1-self.xs
        self.ref_sum = _rect(_integral(self.reference),ry0,ry1,rx0,rx1)
        self.ref_sq = _rect(_integral(self.reference**2),ry0,ry1,rx0,rx1)
        self.valid = self.n >= minimum_overlap*min(hr*wr,hs*ws)
        self.shape = tuple(fft.next_fast_len(n) for n in (hs+hr-1,ws+wr-1))
        self.ref_fft = fft.rfftn(self.reference[::-1,::-1],s=self.shape)

    def scores(self, fixed):
        a = np.asarray(fixed,dtype=np.float64)
        cross = fft.irfftn(fft.rfftn(a,s=self.shape)*self.ref_fft,s=self.shape)
        hr, wr = self.reference.shape
        cross = cross[np.ix_(self.ys+hr-1,self.xs+wr-1)]
        total = _rect(_integral(a),self.y0,self.y1,self.x0,self.x1)
        sq = _rect(_integral(a*a),self.y0,self.y1,self.x0,self.x1)
        numerator = cross-total*self.ref_sum/self.n
        variance = np.maximum(sq-total*total/self.n,0)*np.maximum(self.ref_sq-self.ref_sum**2/self.n,0)
        score = np.full_like(numerator,-np.inf)
        good = self.valid & (variance > 1e-16)
        score[good] = np.clip(numerator[good]/np.sqrt(variance[good]),-1,1)
        return score


def _spatial_peak_margin(scores,peak):
    """Compare distinct local maxima, not a broad winner's descending shoulder."""
    yy,xx=np.indices(scores.shape);outside=(yy-peak[0])**2+(xx-peak[1])**2>9
    local_maxima=scores==ndimage.maximum_filter(scores,size=3,mode='constant',cval=-np.inf)
    candidates=scores[outside&local_maxima&np.isfinite(scores)]
    return float(scores[peak]-np.max(candidates)) if candidates.size else None


def phase_translation(fixed, moving):
    """Shift (row,column) applied to moving to align it with fixed."""
    if fixed.shape != moving.shape:
        return None
    window = np.multiply.outer(np.hanning(fixed.shape[0]),np.hanning(fixed.shape[1]))
    shape = tuple(fft.next_fast_len(2*n-1) for n in fixed.shape)
    spectrum = fft.rfftn(fixed*window,s=shape)*fft.rfftn(moving*window,s=shape).conj()
    magnitude = np.abs(spectrum)
    spectrum /= np.maximum(magnitude, magnitude.max()*1e-8 + 1e-20)
    corr = fft.irfftn(spectrum,s=shape)
    peak = np.unravel_index(np.argmax(corr),corr.shape)
    shift=[]
    for axis,index in enumerate(peak):
        before=list(peak);after=list(peak)
        before[axis]=(index-1)%shape[axis];after[axis]=(index+1)%shape[axis]
        left,mid,right=corr[tuple(before)],corr[peak],corr[tuple(after)]
        curvature=left-2*mid+right
        delta=.5*(left-right)/curvature if curvature<0 else 0.
        shift.append(float((index if index<=shape[axis]//2 else index-shape[axis])+np.clip(delta,-.5,.5)))
    return shift


def _xy_peak(scores, engine, reference, current, method):
    best=np.unravel_index(np.argmax(scores),scores.shape)
    if method!='phase_zncc' or reference.shape!=current.shape or not np.isfinite(scores[best]):
        return best, False
    phase=np.median([phase_translation(fixed,moving) for moving,fixed in zip(reference,current)],axis=0)
    if not np.isfinite(phase).all() or not (engine.ys[0]<=phase[0]<=engine.ys[-1] and engine.xs[0]<=phase[1]<=engine.xs[-1]):
        return best, False
    near=(abs(engine.ys[:,None]-phase[0])<=2) & (abs(engine.xs[None,:]-phase[1])<=2)
    local=np.where(near,scores,-np.inf)
    candidate=np.unravel_index(np.argmax(local),local.shape)
    if local[candidate]<scores[best]-.03:
        return best, False
    return candidate, True


def register_plane_pair(reference,current,max_shift_px=5,minimum_overlap=.5,preprocessing=None,*,xy_method='zncc'):
    """Linear overlap-only ZNCC for unequal FOVs on a common physical pixel grid."""
    if xy_method not in ('zncc','phase_zncc'):raise ValueError('Unknown XY matching method')
    ref=preprocess(reference,options=preprocessing);cur=preprocess(current,options=preprocessing)
    engine=LinearZNCC(ref,cur.shape,max_shift_px,minimum_overlap);scores=engine.scores(cur)
    if not np.isfinite(scores).any():raise ValueError('No valid physical image overlap/variance')
    peak, phase_used=_xy_peak(scores,engine,ref[None],cur[None],xy_method)
    initial=np.asarray([engine.ys[peak[0]],engine.xs[peak[1]]],float)
    hr,wr=ref.shape;hs,ws=cur.shape
    y0=max(0,int(np.ceil(initial[0]+2)));y1=min(hs,int(np.floor(initial[0]+hr-2)))
    x0=max(0,int(np.ceil(initial[1]+2)));x1=min(ws,int(np.floor(initial[1]+wr-2)))
    yy,xx=np.mgrid[y0:y1,x0:x1]
    if yy.size<minimum_overlap*min(hr*wr,hs*ws)*.9:raise ValueError('Insufficient overlap for subpixel verification')
    fixed=cur[y0:y1,x0:x1].ravel().astype(float);fixed-=fixed.mean()
    def score(shift):
        moving=ndimage.map_coordinates(ref,[yy-shift[0],xx-shift[1]],order=1,mode='constant',cval=np.nan).ravel().astype(float)
        if not np.isfinite(moving).all():return -1.
        moving-=moving.mean();denom=np.linalg.norm(moving)*np.linalg.norm(fixed)
        return float(moving@fixed/denom) if denom else -1.
    fit=optimize.minimize(lambda shift:-score(shift),initial,method='Powell',bounds=[(s-.9,s+.9) for s in initial],options=dict(xtol=.005))
    shift=fit.x if fit.success and score(fit.x)>=score(initial) else initial
    offset=shift+(np.asarray(ref.shape)-cur.shape)/2
    return dict(rawArrayShiftAxis0Axis1_px=shift.tolist(),referenceCenterOffsetYX_px=offset.tolist(),zncc=score(shift),
        overlapFraction=float(engine.n[peak]/min(hr*wr,hs*ws)),
        xyMethod=xy_method,phaseProposalUsed=phase_used,
        xyPeakMargin=_spatial_peak_margin(scores,peak),
        atSearchBoundary=bool(any(peak[i] in (0,scores.shape[i]-1) for i in (0,1))))


def _parabolic_index(profile):
    k=int(np.nanargmax(profile));offset=0.
    if 0<k<len(profile)-1:
        left,mid,right=profile[k-1:k+2]
        curvature=left-2*mid+right
        if np.isfinite(curvature) and curvature < -1e-9:
            offset=float(np.clip(.5*(left-right)/curvature,-1,1))
    return k,k+offset


def _correlations(stack, image):
    a=stack.reshape(len(stack),-1).astype(float)
    b=image.ravel().astype(float);b-=b.mean()
    a-=a.mean(axis=1,keepdims=True)
    denominator=np.sqrt(np.einsum('ij,ij->i',a,a)*np.einsum('i,i->',b,b))
    out=np.full(len(stack),np.nan)
    valid=denominator>1e-12
    out[valid]=np.einsum('ij,j->i',a[valid],b)/denominator[valid]
    return out


def register_plane_volume(reference, volume, pixel_size_xy=(1.,1.), z_positions_um=None,
                          max_shift_px=None, minimum_overlap=.5, progress=None, preprocessing=None,
                          *, xy_method='zncc', z_metric='zncc'):
    """Match a multichannel plane CYX to a stack CZYX on the same pixel grid.

    Returns an image transform, quality diagnostics and a depth score profile.
    XYZ actuator signs/illumination are outside this module. No circular shifts.
    """
    if xy_method not in ('zncc','phase_zncc'):raise ValueError('Unknown XY matching method')
    if z_metric not in ('zncc','gradient_zncc'):raise ValueError('Unknown Z similarity metric')
    reference=np.asarray(reference);volume=np.asarray(volume)
    if reference.ndim==2:reference=reference[None]
    if volume.ndim==3:volume=volume[None]
    if reference.ndim!=3 or volume.ndim!=4 or len(reference)!=len(volume) or volume.shape[1]<3:
        raise ValueError("Require matching channels: reference CYX and volume CZYX with >=3 planes")
    if not np.isfinite(reference).all() or not np.isfinite(volume).all():
        raise ValueError("Nonfinite image samples")
    if not 0<minimum_overlap<=1:
        raise ValueError("Overlap must be between zero and one")
    z=np.asarray(z_positions_um if z_positions_um is not None else np.arange(volume.shape[1]),dtype=float)
    if z.shape!=(volume.shape[1],) or not np.isfinite(z).all() or not np.all(np.diff(z)>0):
        raise ValueError("Require one finite increasing Z coordinate per plane")
    if not np.allclose(np.diff(z),np.diff(z)[0],rtol=1e-6,atol=1e-8):
        raise ValueError("Nonuniform Z sampling needs a separate interpolation adapter")
    pitch=np.asarray(pixel_size_xy,dtype=float)
    if pitch.shape!=(2,) or not np.isfinite(pitch).all() or np.any(pitch<=0):
        raise ValueError("Require positive X/Y pixel sizes")
    r=np.stack([preprocess(a,options=preprocessing) for a in reference])
    v=np.stack([[preprocess(a,options=preprocessing) for a in channel] for channel in volume])
    usable=[i for i in range(len(r)) if np.std(r[i])>1e-7 and np.std(v[i])>1e-7]
    if not usable:raise ValueError("No informative image channel; flat images cannot be registered")
    r=r[usable];v=v[usable]
    use_gradient=z_metric=='gradient_zncc' and (preprocessing or {}).get('mode')!='gradient'
    depth_r=_gradient_magnitude(r) if use_gradient else r
    depth_v=_gradient_magnitude(v) if use_gradient else v
    bound=np.broadcast_to(np.asarray(max_shift_px if max_shift_px is not None else
        min(*r.shape[-2:],*v.shape[-2:])*.3,float),(2,))
    if not np.isfinite(bound).all() or np.any(bound<1):raise ValueError("Search radius must be at least one pixel")
    engines=[LinearZNCC(a,v.shape[-2:],bound,minimum_overlap) for a in r]
    joint_peaks=[];integer_shifts=[];xy_margins=[];depth_seeds=[];phase_guided_planes=0
    grid=engines[0]
    for k in range(v.shape[1]):
        maps=np.stack([engine.scores(v[c,k]) for c,engine in enumerate(engines)])
        combined=maps.mean(axis=0)
        peak,phase_used=_xy_peak(combined,grid,r,v[:,k],xy_method)
        phase_guided_planes+=int(phase_used)
        joint_peaks.append(float(combined[peak]))
        xy_margins.append(_spatial_peak_margin(combined,peak))
        iy,ix=peak;dy,dx=grid.ys[iy],grid.xs[ix]
        integer_shifts.append([float(dy),float(dx)])
        depth_seed=joint_peaks[-1]
        if use_gradient and np.isfinite(depth_seed):
            y0,y1=grid.y0[iy],grid.y1[iy];x0,x1=grid.x0[ix],grid.x1[ix]
            local=[_correlations(depth_v[c,k:k+1,y0:y1,x0:x1],depth_r[c,y0-dy:y1-dy,x0-dx:x1-dx])[0]
                   for c in range(len(r))]
            depth_seed=float(np.mean(local)) if np.isfinite(local).all() else -np.inf
        depth_seeds.append(depth_seed)
        if progress:progress(k+1,v.shape[1])
    if not np.isfinite(depth_seeds).any():raise ValueError("No valid image overlap/variance for the selected metric")
    best=int(np.argmax(depth_seeds));initial=np.asarray(integer_shifts[best])
    hs,ws=v.shape[-2:];hr,wr=r.shape[-2:]
    y0=max(0,int(np.ceil(initial[0]+2)));y1=min(hs,int(np.floor(initial[0]+hr-2)))
    x0=max(0,int(np.ceil(initial[1]+2)));x1=min(ws,int(np.floor(initial[1]+wr-2)))
    yy,xx=np.mgrid[y0:y1,x0:x1]
    if yy.size < minimum_overlap*min(hr*wr,hs*ws)*.9:
        raise ValueError("Insufficient common interior for subpixel refinement")
    def profiles(shift, region=None):
        maps=[]
        for c in range(len(r)):
            warped=ndimage.map_coordinates(depth_r[c],[yy-shift[0],xx-shift[1]],order=1,mode='constant',cval=np.nan)
            if region is None:maps.append(_correlations(depth_v[c,:,y0:y1,x0:x1],warped))
            else:
                sy,sx=region;maps.append(_correlations(depth_v[c,:,y0:y1,x0:x1][:,sy,sx],warped[sy,sx]))
        return np.asarray(maps)
    def objective(shift):
        values=[]
        for c in range(len(r)):
            warped=ndimage.map_coordinates(r[c],[yy-shift[0],xx-shift[1]],order=1,mode='constant',cval=np.nan)
            values.append(_correlations(v[c,best:best+1,y0:y1,x0:x1],warped)[0])
        values=np.asarray(values)
        return -float(np.mean(values)) if np.isfinite(values).all() else 1.
    fit=optimize.minimize(objective,initial,method='Powell',bounds=[(t-.9,t+.9) for t in initial],
                          options=dict(xtol=.02,ftol=1e-6,maxiter=25))
    shift=fit.x if fit.success and fit.fun<=objective(initial) else initial
    channel_profiles=profiles(shift);profile=channel_profiles.mean(axis=0)
    nearest,index=_parabolic_index(profile)
    z_est=float(np.interp(index,np.arange(len(z)),z));center=float((z[0]+z[-1])/2)
    tiles=[];tile_profiles=[]
    for sy in (slice(0,yy.shape[0]//2),slice(yy.shape[0]//2,None)):
        for sx in (slice(0,yy.shape[1]//2),slice(yy.shape[1]//2,None)):
            p=profiles(shift,(sy,sx)).mean(axis=0)
            if np.isfinite(p).all() and np.max(p)>.1:
                _,idx=_parabolic_index(p);tiles.append(float(np.interp(idx,np.arange(len(z)),z)-center))
                tile_profiles.append(p.tolist())
    far=np.abs(np.arange(len(z))-nearest)>=3
    gap=float(profile[nearest]-np.nanmax(profile[far])) if far.any() else None
    flags=[]
    if xy_margins[best] is not None and xy_margins[best]<.01:flags.append('Competing XY matches')
    if not np.isfinite(profile).all():flags.append("Some planes have insufficient image variance")
    if nearest in (0,len(z)-1):flags.append("Axial optimum is at the stack boundary")
    if profile[nearest]<.2:flags.append("Low image correlation")
    if use_gradient and joint_peaks[best]<.2:flags.append("Low XY image correlation")
    if gap is not None and gap<.01:flags.append("Broad or competing axial peak")
    if any(abs(shift[i]-(v.shape[-2+i]-r.shape[-2+i])/2)>=bound[i]-1 for i in range(2)):
        flags.append("XY optimum is at the search boundary")
    channel_z=[]
    for p in channel_profiles:
        _,idx=_parabolic_index(p);channel_z.append(float(np.interp(idx,np.arange(len(z)),z)-center))
    if len(channel_z)>1 and np.ptp(channel_z)>2*np.median(np.diff(z)):
        flags.append("Channels disagree about axial position")
    return dict(shiftReferenceToStackYX_px=shift.tolist(),
        referenceCenterOffsetXY_um=[float((shift[1]+(wr-ws)/2)*pitch[0]),float((shift[0]+(hr-hs)/2)*pitch[1])],
        bestPlaneIndex0=nearest,bestPlaneNumber1=nearest+1,interpolatedPlaneIndex0=float(index),
        matchedZ_um=z_est,stackCenterZ_um=center,zOffsetFromStackCenter_um=z_est-center,
        zSampling_um=float(np.median(np.diff(z))),jointZncc=float(profile[nearest]),
        xyMethod=xy_method,zMetric=z_metric,phaseGuidedPlaneCount=phase_guided_planes,
        xyPeakMargin=xy_margins[best],xyPeakExclusionRadiusPx=3,
        zPositions_um=z.tolist(),znccProfile=[float(x) if np.isfinite(x) else None for x in profile],
        perPlaneOptimizedZncc=[x if np.isfinite(x) else None for x in joint_peaks],
        perPlaneShiftYX_px=integer_shifts,channelProfiles=[[float(x) if np.isfinite(x) else None for x in p] for p in channel_profiles],
        channelOffsetsZ_um=channel_z,channelIndicesUsed=usable,
        phaseCorrelationShiftYX_px=[phase_translation(v[c,nearest],r[c]) for c in range(len(r))],
        tileOffsetsZ_um=tiles,tileProfiles=tile_profiles,axialPeakMarginOutside2Planes=gap,qualityFlags=flags,
        quality="review_required" if flags else "consistent_match",qualityIsCalibratedProbability=False,
        convention="Shift the reference image by (row, column) to align with the stack. Positive Z points toward increasing recorded stack depth.",
        hardwareCommandAllowed=False,
        preprocessing=dict(dict(mode='bandpass',clipPercentiles=[.2,99.8],smoothSigmaPx=.8,
            backgroundSigmaPx=16,localNormalize=False),**(preprocessing or {})))
