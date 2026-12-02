"""Adaptive recorded-stack replay. No hardware imports, acquisition or movement.

Mandatory: Do not modify ANY existing MES program, code, or installation file.
Private JSON reports are owned by this module. Replay residuals are predictions,
not independently acquired convergence measurements or actuator commands.
"""
from dataclasses import asdict, dataclass

import numpy as np
from scipy.spatial.transform import Rotation

from .models import CancelledError
from .registration import register_plane_volume


@dataclass(frozen=True)
class PreviewSettings:
    max_iterations: int = 5
    tolerance_um: float = 1.
    x_limit_um: float = 100.
    y_limit_um: float = 100.
    z_limit_um: float = 100.
    minimum_overlap: float = .5
    initial_z_step_um: float = 4.
    initial_z_plane_count: int = 7

    @property
    def initial_z_half_range_um(self):
        return (self.initial_z_plane_count-1)*self.initial_z_step_um/2

    def validate(self):
        if isinstance(self.initial_z_plane_count,bool) or not isinstance(self.initial_z_plane_count,(int,np.integer)) or not 3<=self.initial_z_plane_count<=101:
            raise ValueError('Use an integer number of Z planes from 3 to 101')
        values=[self.initial_z_half_range_um,self.tolerance_um,self.x_limit_um,
                self.y_limit_um,self.z_limit_um,self.minimum_overlap,self.initial_z_step_um]
        if not np.isfinite(values).all() or min(values)<=0:
            raise ValueError('Ranges, tolerance and limits must be finite and positive')
        if self.initial_z_step_um>10:
            raise ValueError('Starting Z step must be at most 10 µm')
        if isinstance(self.max_iterations,bool) or int(self.max_iterations)!=self.max_iterations or not 1<=self.max_iterations<=20:
            raise ValueError('Use 1–20 iterations')
        if not .25<=self.minimum_overlap<=1:
            raise ValueError('Minimum overlap must be 25–100%')
        if self.initial_z_half_range_um>self.z_limit_um:
            raise ValueError('Starting Z half-range exceeds the Z displacement limit')
        if self.initial_z_step_um>self.initial_z_half_range_um:
            raise ValueError('Z step must allow at least three planes in the search window')


def absolute_match_xyz(inputs, offset_xyz_um):
    """Recorded MES world coordinates, not stage encoder coordinates."""
    center=inputs.get('stackCenterXYZ_um')
    try:
        view=inputs['stackMetadata']['ReferenceViewport']['viewports'][0]
        rotation=Rotation.from_quat(view['geomTransRot'])
        center=np.asarray(center,dtype=float)
        offset=np.asarray(offset_xyz_um,dtype=float)
        if center.shape!=(3,) or offset.shape!=(3,) or not np.isfinite([center,offset]).all():
            return None
        return (center+rotation.apply(offset)).tolist()
    except (KeyError,IndexError,TypeError,ValueError):
        return None


def run_preview(reference, volume, pixel_size_xy, z_positions_um, settings=None,
                preprocessing=None, channel_indices=None, progress=None,
                on_iteration=None, cancel=None, *, registration=None):
    settings=settings or PreviewSettings(); settings.validate()
    reference=np.asarray(reference);volume=np.asarray(volume)
    if reference.ndim==2:reference=reference[None]
    if volume.ndim==3:volume=volume[None]
    if volume.ndim!=4 or reference.ndim!=3 or len(volume)!=len(reference):
        raise ValueError('Require reference CYX and stack CZYX with matching channels')
    channels=list(range(len(reference))) if channel_indices is None else list(channel_indices)
    if not channels or len(set(channels))!=len(channels) or any(
        isinstance(i,bool) or not isinstance(i,(int,np.integer)) or i<0 or i>=len(reference) for i in channels):
        raise ValueError('Select at least one valid, distinct alignment channel')
    pitch=np.asarray(pixel_size_xy,float);z=np.asarray(z_positions_um,float)
    if pitch.shape!=(2,) or not np.isfinite(pitch).all() or np.any(pitch<=0):
        raise ValueError('Require physical X/Y pixel calibration')
    if z.shape!=(volume.shape[1],) or len(z)<3 or not np.isfinite(z).all() or not np.all(np.diff(z)>0):
        raise ValueError('Require at least three increasing, calibrated Z planes')
    dz=float(np.median(np.diff(z)))
    if not np.allclose(np.diff(z),dz,rtol=1e-6,atol=1e-8):
        raise ValueError('Nonuniform Z sampling is unsupported')
    center=float((z[0]+z[-1])/2);virtual=np.zeros(3)
    limits=np.array([settings.x_limit_um,settings.y_limit_um,settings.z_limit_um])
    half=settings.initial_z_half_range_um;step=settings.initial_z_step_um
    history=[];last=None;stop='maximum_iterations'
    search_bounds=np.maximum([limits[1]/pitch[1],limits[0]/pitch[0]],1.)
    def check_cancel():
        if cancel is not None and cancel.is_set():raise CancelledError()
    for iteration in range(1,settings.max_iterations+1):
        check_cancel()
        lo=max(float(z[0]),center+virtual[2]-half,center-limits[2])
        hi=min(float(z[-1]),center+virtual[2]+half,center+limits[2])
        indices=np.flatnonzero((z>=lo-1e-9)&(z<=hi+1e-9))
        stride=max(1,int(np.floor(step/dz+1e-8)))
        indices=indices[::stride]
        if len(indices)<3:
            if last is None:raise ValueError('Starting Z window contains fewer than three recorded planes; increase it or select a finer stack')
            stop='finer_stack_required';break
        def plane_progress(n,total):
            check_cancel()
            if progress:progress(int(100*((iteration-1)+n/total)/settings.max_iterations),
                f'Preview iteration {iteration}/{settings.max_iterations} · depth {n}/{total}')
        result=register_plane_volume(reference[channels],volume[channels][:,indices],pitch,z[indices],
            max_shift_px=search_bounds,minimum_overlap=settings.minimum_overlap,
            preprocessing=preprocessing,progress=plane_progress,**(registration or {}))
        last=dict(result)
        # Convert cropped-stack indices/depths back to the original recorded stack.
        last['bestPlaneIndex0']=int(indices[result['bestPlaneIndex0']]);last['bestPlaneNumber1']=last['bestPlaneIndex0']+1
        last['interpolatedPlaneIndex0']=float(np.interp(result['interpolatedPlaneIndex0'],np.arange(len(indices)),indices))
        last['stackCenterZ_um']=center
        last['zOffsetFromStackCenter_um']=float(result['matchedZ_um']-center)
        last['channelIndicesUsed']=[channels[i] for i in result['channelIndicesUsed']]
        target=np.array([*result['referenceCenterOffsetXY_um'],result['matchedZ_um']-center])
        residual=target-virtual
        flags=list(result['qualityFlags'])
        if np.any(np.abs(target)>limits+1e-8):flags.append('Matched location exceeds a cumulative XYZ displacement limit')
        accepted=not flags
        next_half=half*.5;next_step=step*.5
        # Do not let a planned acquisition window exceed the fixed origin envelope.
        available=limits[2]-abs(target[2])
        if accepted and available<next_half:
            flags.append('Insufficient Z travel margin for the next search window');accepted=False
        next_half=min(next_half,max(available,0))
        row=dict(iteration=iteration,searchMinZFromOrigin_um=lo-center,
            searchMaxZFromOrigin_um=hi-center,searchCenterZFromOrigin_um=float(virtual[2]),sourcePlaneCount=len(indices),
            virtualCenterBeforeXYZ_um=virtual.tolist(),matchedOffsetXYZ_um=target.tolist(),
            residualXYZ_um=residual.tolist(),proposedRecenterXYZ_um=residual.tolist() if accepted else [0.,0.,0.],
            jointZncc=result['jointZncc'],qualityFlags=flags,accepted=accepted,
            requestedStep_um=step,actualStep_um=dz*stride,
            nextZHalfRange_um=next_half,suggestedNextZStep_um=next_step,
            freshAcquisition=False,status='planned recenter' if accepted else 'review required')
        history.append(row)
        if not accepted:
            stop='no_peak' if any('peak' in f.lower() or 'boundary' in f.lower() or 'correlation' in f.lower() for f in flags) else 'review_required'
            row['status']='no valid peak — stopped' if stop=='no_peak' else 'review required'
        elif dz>step+1e-8:
            stop='finer_stack_required';row['status']='recorded stack is coarser than requested Z step'
        elif np.all(np.abs(residual)<=settings.tolerance_um):
            stop='preview_within_tolerance' if dz<=settings.tolerance_um else 'finer_stack_required'
            row['status']='predicted residual within tolerance' if stop=='preview_within_tolerance' else 'finer Z sampling required'
        elif iteration==settings.max_iterations:
            row['status']='iteration limit'
        if on_iteration:on_iteration(dict(row))
        if not accepted or stop!='maximum_iterations':break
        virtual=target;half=next_half;step=next_step
    check_cancel()
    if last is None:raise ValueError('No preview iteration could be evaluated')
    return dict(last,preview=True,mode='recorded_stack_replay',settings=dict(asdict(settings),initial_z_half_range_um=settings.initial_z_half_range_um,initial_z_span_um=2*settings.initial_z_half_range_um),
        selectedChannelIndices=channels,iterations=history,stopReason=stop,
        sourceZSampling_um=dz,sourceZPositions_um=z.tolist(),
        absoluteDisplacementLimitsXYZ_um=limits.tolist(),
        qualityFlags=list(dict.fromkeys(last['qualityFlags']+history[-1]['qualityFlags'])),
        hardwareCommandAllowed=False,hardwareCommandsSent=False,physicalConvergenceVerified=False,
        note='Virtual recentering reuses the same recorded data. Fresh acquisitions and optical calibration are required to verify alignment.')
