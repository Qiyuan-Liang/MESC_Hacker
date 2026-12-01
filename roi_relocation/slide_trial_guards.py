"""Pure guards for the approved finite slide displacement experiment.
Mandatory: Do not modify ANY existing MES program, code, or installation file.
No driver imports, connection, native file handles, acquisition or motion.
"""
import numpy as np

APPROVED_ORIGINS_UM=np.array([2781.1935972595215,7264.4979921722415])


def check_stage(states,origins=APPROVED_ORIGINS_UM):
    models={1:'PLS-283775',2:'PLS-283774'}
    for slot in (1,2):
        s=states[slot]
        if s['model']!=models[slot] or s['pnp']!=0 or s['enabled']!=1 or not s['status']&0x100 or s['status']&(0x2F0|0xF):
            raise ValueError('Stage identity/health/idle state differs')
        if not np.isfinite(s['position_um']) or abs(s['position_um']-origins[slot-1])>10:
            raise ValueError('Outside unchanged user-approved stage origin window')


def check_target(states,slot,delta,origins=APPROVED_ORIGINS_UM):
    check_stage(states,origins)
    if slot not in (1,2) or not np.isfinite(delta) or not 0<abs(delta)<=5.000001:
        raise ValueError('One stage request must be explicit and at most5um')
    resolution=states[slot]['nm_per_count']/1000
    target=states[slot]['position_um']+delta
    if abs(target-origins[slot-1])>10-resolution:
        raise ValueError('Request exceeds unchanged approved window/count margin')


def consume_planes(consumed,cost=7):
    if type(consumed) is not int or type(cost) is not int or cost!=7 or consumed<0 or consumed+cost>21:
        raise ValueError('Original21-plane budget exhausted or invalid')
    return consumed+cost


def image_correction(feature_matrix,xy_um):
    matrix=np.asarray(feature_matrix,float);xy=np.asarray(xy_um,float)
    if matrix.shape!=(2,2) or xy.shape!=(2,) or not np.isfinite(matrix).all() or not np.isfinite(xy).all() or np.linalg.cond(matrix)>10:
        raise ValueError('Unknown image-to-stage direction model')
    delta=-np.linalg.solve(matrix,xy)
    if np.max(np.abs(delta))>10:raise ValueError('Correction exceeds bounded slide test')
    return delta


def accept_match(result,require_center=False):
    if result['qualityFlags'] or result['jointZncc']<.7 or result['bestPlaneIndex0'] in (0,6):
        raise ValueError('No unique interior axial/XY match')
    if abs(result['matchedZ_um'])>1:
        raise ValueError('Unexpected axial displacement in an XY-only test')
    if require_center and (result['bestPlaneIndex0']!=3 or np.linalg.norm(result['referenceCenterOffsetXY_um'])>1):
        raise ValueError('Fresh final native stack does not verify reference-plane recovery')
