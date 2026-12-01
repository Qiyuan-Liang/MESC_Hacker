"""Offline optical direction/scale calibration from observed bead displacements.

Mandatory: Do not modify ANY existing MES program, code, or installation file.
JSON drafts are owned by this module. Fitting never authorizes hardware movement.
Inputs use actual controller-reported travel, not nominal/rounded request sizes.
"""
import numpy as np


def fit_calibration(actuator_deltas_um,image_deltas_um,axis_names,route_identity):
    a=np.asarray(actuator_deltas_um,float);b=np.asarray(image_deltas_um,float)
    n=len(axis_names)
    if n not in (1,2,3) or a.ndim!=2 or a.shape[1]!=n or b.shape!=a.shape or len(a)<2*n+2:
        raise ValueError('Require at least 2*N+2 before/after pairs with N actuator and image coordinates')
    if not np.isfinite(a).all() or not np.isfinite(b).all() or not route_identity.strip():
        raise ValueError('Finite measured travel and an explicit route/device identity are required')
    if len(set(axis_names))!=n:raise ValueError('Distinct axis names required')
    if any(not (np.any(a[:,i]>.05) and np.any(a[:,i]<-.05)) for i in range(n)):
        raise ValueError('Measure both positive and negative travel for every axis')
    design=np.column_stack([a,np.ones(len(a))]);coeff,_,rank,_=np.linalg.lstsq(design,b,rcond=None)
    matrix=coeff[:-1].T;bias=coeff[-1]
    if rank!=n+1 or np.linalg.matrix_rank(matrix)!=n or np.linalg.cond(matrix)>20 or np.linalg.cond(design)>1000:
        raise ValueError('Calibration is singular, poorly conditioned or lacks independent axis observations')
    errors=b-design@coeff
    return dict(axisNames=list(axis_names),routeIdentity=route_identity,
        imageShiftPerActuatorUm=matrix.tolist(),imageBias_um=bias.tolist(),
        actuatorUmPerImageShift=np.linalg.inv(matrix).tolist(),
        rmsErrorXYZ_um=np.sqrt(np.mean(errors**2,axis=0)).tolist(),
        maxResidual_um=float(np.max(np.abs(errors))),conditionNumber=float(np.linalg.cond(matrix)),
        sampleCount=len(a),predictedImageShifts_um=(design@coeff).tolist(),
        observedImageShifts_um=b.tolist(),actualActuatorDeltas_um=a.tolist(),
        validatedForActuation=False,hardwareCommandAllowed=False,
        convention='Matrix maps actual actuator travel to observed feature displacement in image axes. A correction needs the inverse with the separately verified match sign.',
        limitations='Offline least-squares draft; validate repeatability, backlash, held-out pairs, settling, optical conditions and operating envelope before use.')


def predict_actuator_delta(calibration,desired_image_displacement_um):
    """Numerical preview only; deliberately has no actuator or dispatch argument."""
    matrix=np.asarray(calibration['actuatorUmPerImageShift'],float)
    target=np.asarray(desired_image_displacement_um,float)
    if target.shape!=(len(matrix),) or not np.isfinite(target).all():raise ValueError('Invalid displacement')
    return (matrix@target).tolist()
