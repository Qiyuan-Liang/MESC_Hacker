"""Translate an old anchor into an existing recorded stack; no hardware control.
Mandatory: Do not modify ANY existing MES program, code, or installation file.
"""
import numpy as np
from mesc_reader_app.registration import register_plane_volume
from fov_motion.native_rig import resample_reference
from .core import from_registration


def match_anchor(reference,current,channels=None,max_shift_um=60.,preprocessing=None):
    names=channels or [n for n in reference['channels'] if n in current['channels']]
    if not names:raise ValueError('No shared alignment channel')
    if not np.isfinite(max_shift_um) or max_shift_um<=0:raise ValueError('Positive finite search bound required')
    ref=np.stack([reference['pixels'][reference['channels'].index(n)] for n in names])
    vol=np.stack([current['pixels'][current['channels'].index(n)] for n in names])
    ref=resample_reference(ref,reference['pixel_size_xy_um'],vol.shape[-2:],current['pitch'])
    old_v=reference['identity']['viewport'];new_v=current['viewport']
    # Check physical frame orientation before computing any candidate transform.
    from scipy.spatial.transform import Rotation
    if (Rotation.from_quat(old_v['geomTransRot']).inv()*Rotation.from_quat(new_v['geomTransRot'])).magnitude()>1e-6:
        raise ValueError('Anchor/target scan planes have different orientation; use paired 3D landmarks')
    result=register_plane_volume(ref,vol,current['pitch'],current['z_um'],max_shift_px=[max_shift_um/current['pitch'][1],max_shift_um/current['pitch'][0]],preprocessing=preprocessing)
    t=from_registration(old_v,new_v,result,float(current['z_um'][0]))
    index=result['interpolatedPlaneIndex0'];i=int(np.floor(index));f=index-i
    plane=vol[:,i]*(1-f)+vol[:,min(i+1,vol.shape[1]-1)]*f
    quality=dict(acceptedForCoordinateProposal=not result['qualityFlags'],flags=result['qualityFlags'],registration=result,
        targetIdentity=current['identity'],channelNames=names,rotationEstimated=False,
        limitation='Single anchor estimates translation only; cell identity and 3D rigidity require local validation')
    return t,quality,dict(reference=ref,current=plane,channels=names,oldViewport=old_v,currentViewport=new_v,pitch=current['pitch'])
