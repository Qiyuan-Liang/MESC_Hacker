"""Offline bounded same-profile Chessboard translation plan; never a tissue match.
Mandatory: Do not modify ANY existing MES program, code, or installation file.
No controller or API imports. Native dispatch is a separate explicit test.
"""
from copy import deepcopy
import numpy as np
from scipy.spatial.transform import Rotation

def prepare(pattern,placement):
    if pattern.get('scanMode')!=3 or pattern.get('keepSampleNumberPerCycle') is not False:
        raise ValueError('Require the imported fixed-pixel Chessboard profile')
    centers=np.asarray(pattern['centerPoints'],float)
    if centers.shape!=(3,2) or not np.isfinite(centers).all():raise ValueError('This mock supports exactly two finite centers')
    if not placement.get('stopped') or not placement.get('mode',{}).get('ao2pConfirmed'):raise ValueError('Stopped AO2P placement required')
    r=np.asarray(placement['rotation'],float);tr=np.asarray(placement['translation'],float).reshape(3)
    target=tr+r@np.asarray([placement['width']/2,placement['height']/2,0]);target[2]=placement['objectiveUm']+placement['fastZUm']
    shifted=centers-centers.mean(axis=1,keepdims=True)+target[:,None]
    half=float(pattern['edgeSize'])/2;offsets=np.asarray([[-half,-half,0],[half,-half,0],[half,half,0],[-half,half,0]])
    corners=shifted.T[:,None,:]+Rotation.from_quat(pattern['rotation']).apply(offsets)[None,:,:]
    local=(corners.reshape(-1,3)-tr)@r;margin=2*max(pattern['pixelSizeX'],pattern['pixelSizeY'])
    if not np.isfinite(corners).all() or np.any(local[:,:2]<margin) or np.any(local[:,0]>placement['width']-margin) or np.any(local[:,1]>placement['height']-margin):
        raise ValueError('Whole tilted ROI footprint is outside the current viewport')
    if np.any(np.abs(corners[:,:,2]-placement['objectiveUm'])>1000-margin):raise ValueError('Outside objective-relative AO envelope')
    proposal=deepcopy(pattern);proposal['centerPoints']=shifted.tolist()
    return dict(kind='No-specimen configuration mock; source centroid placed at current focus, not Match FOV',
        nativeSlot=2,pattern=proposal,targetCenters=shifted.tolist(),cornersXYZ_um=corners.tolist(),
        translationUm=(target-centers.mean(axis=1)).tolist(),
        physicalMoveRequested=False,scanRequested=False,cellIdentityVerified=False)
