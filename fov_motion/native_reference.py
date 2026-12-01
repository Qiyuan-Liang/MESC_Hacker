"""Read an exact completed project-owned capture as an immutable FOV reference.

Mandatory: Do not modify ANY existing MES program, code, or installation file.
No connection, hardware command, native recording handle or metadata write.
"""
from pathlib import Path
import json
import numpy as np
from scipy.io import loadmat

ROOT=Path(__file__).resolve().parents[1]


def read_reference(record_file,expected_id):
    record_file=Path(record_file).resolve()
    if not record_file.is_relative_to(ROOT/'fov_motion/runtime'):raise ValueError('Reference receipt must be private project evidence')
    record=json.loads(record_file.read_text());result=record['result'];path=Path(record['imageFile']).resolve()
    if not path.is_relative_to(ROOT/'control_v5/runtime') or path.parent.name!='operation_'+expected_id:
        raise ValueError('Reference path differs from the exact native request identity')
    if result.get('finished') is not True or result.get('error') or result.get('id')!=expected_id or Path(result['imageFile']).resolve()!=path:
        raise ValueError('Reference must be an identified completed native capture')
    mat=loadmat(path,simplify_cells=True,mat_dtype=True);vp=mat['viewport'];raw=np.asarray(mat['pixels'])
    if raw.ndim==2:raw=raw[:,:,None]
    if raw.ndim!=3 or not np.isfinite(raw).all():raise ValueError('Unsupported reference layout')
    pixels=raw.transpose(2,1,0)
    if pixels.shape[-2:]!=(vp['pixelNumberY'],vp['pixelNumberX']):raise ValueError('Reference grid disagrees with verified native XY layout')
    q=np.asarray(vp['rotationQuaternion']).reshape(4)
    return dict(pixels=pixels,channels=np.asarray(mat['channelNames']).reshape(-1).tolist(),
        pixel_size_xy_um=[vp['widthUm']/vp['pixelNumberX'],vp['heightUm']/vp['pixelNumberY']],
        rotation_xyzw=q[[1,2,3,0]].tolist(),inputManifest=str(record_file),identity=dict(nativeCaptureRequest=expected_id))
