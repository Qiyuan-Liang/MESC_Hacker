"""Pure reference geometry gates; no controllers, files or hardware operations.
Mandatory: Do not modify ANY existing MES program, code, or installation file.
"""
import numpy as np
from scipy.spatial.transform import Rotation

class ReferenceGeometryRequired(ValueError):
    """A repeatable rejection before any controller connection or action."""

def require_supported_reference(reference):
    try:
        q=np.asarray(reference['rotation_xyzw'],float)
        if q.shape!=(4,) or not np.isfinite(q).all() or not np.isclose(np.linalg.norm(q),1,atol=1e-6,rtol=0):
            raise ValueError('Missing or invalid recorded reference orientation')
        angle=float(np.degrees(Rotation.from_quat(q).magnitude()))
    except (KeyError,TypeError,ValueError) as exc:
        raise ReferenceGeometryRequired('A verified recorded reference orientation is required before Match FOV.') from exc
    if angle>np.degrees(1e-6):
        raise ReferenceGeometryRequired(f'Reference is tilted/rotated by {angle:.3f}°. The current calibrated matcher supports axis-aligned references. Choose a compatible reference; no microscope mode or viewport was changed.')
    return angle
