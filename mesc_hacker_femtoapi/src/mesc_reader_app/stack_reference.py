"""Read one explicitly selected stack plane through the read-only owner API.
Mandatory: Do not modify ANY existing MES program, code, or installation file.
No native recording handles, acquisition, motion or metadata writes.
"""
import hashlib
import numpy as np
from scipy.spatial.transform import Rotation
from .femtoapi_binary.pixels import RawPixels


def channel_identity(channels):
    return [{k:c.get(k) for k in ('channelIdx','name','dataType','conversion')} for c in channels]


def read_stack_plane(api,handle,base,plane_index0,progress=None):
    if type(plane_index0) is not int or base.get('methodType')!='zStack':
        raise ValueError('Select an explicit Z-stack plane')
    if base.get('isBeingRecorded') is not False:raise ValueError('Reference stack must be explicitly inactive')
    dims=base['logicalDimSizes']
    if len(dims)!=3 or any(type(n) is not int or n<1 for n in dims):raise ValueError('Unsupported stack dimensions')
    x,y,z=dims
    if not 0<=plane_index0<z:raise ValueError('Reference plane is outside the stack')
    dz=float(base['pixelSizeZ'][0])
    if not np.isfinite(dz) or dz<=0 or not np.isclose(base['maxZ']-base['minZ'],(z-1)*dz):raise ValueError('Inconsistent Z-stack spacing')
    views=api.unit_metadata(handle,'ReferenceViewport')['viewports']
    if len(views)!=1:raise ValueError('Reference needs one calibrated viewport')
    original=dict(views[0]);viewport=dict(original)
    shift=Rotation.from_quat(viewport['geomTransRot']).apply([0,0,plane_index0*dz])
    viewport['geomTransTransl']=(np.asarray(viewport['geomTransTransl'],float)+shift).tolist()
    channels=api.unit_metadata(handle,'ChannelInfo')['channels']
    if not 1<=len(channels)<=16 or len({c['channelIdx'] for c in channels})!=len(channels):raise ValueError('Invalid reference channels')
    arrays=[];names=[];hashes=[]
    with RawPixels(api,handle,base) as pixels:
        for i,c in enumerate(channels):
            idx=c['channelIdx'];kind=c['dataType']
            if type(idx) is not int or idx<0 or kind not in ('uint16','double'):raise ValueError('Unsupported reference channel')
            values=np.asarray(pixels.read(handle+','+str(idx),f'0,0,{plane_index0}',f'{x},{y},1',kind))
            if values.ndim!=1 or values.size!=x*y or values.dtype.kind not in 'iuf' or not np.isfinite(values).all():raise ValueError('Invalid reference pixels')
            if kind=='uint16' and (values.min()<0 or values.max()>65535 or np.any(values!=np.floor(values))):raise ValueError('Reference values do not fit raw type')
            image=values.reshape(y,x).astype(kind,copy=False)
            # Verify array order on this exact plane, rather than borrowing plane 0.
            for origin,counts,expected in ((f'0,{min(1,y-1)},{plane_index0}',f'{min(11,x)},1,1',image[min(1,y-1),:min(11,x)]),
                (f'{min(1,x-1)},0,{plane_index0}',f'1,{min(13,y)},1',image[:min(13,y),min(1,x-1)])):
                if not np.array_equal(np.asarray(pixels.read(handle+','+str(idx),origin,counts,kind)),expected):raise ValueError('Selected-plane array order check failed')
            arrays.append(image);names.append(c['name']);hashes.append(hashlib.sha256(image.tobytes()).hexdigest())
            if progress:progress(i+1,len(channels))
        pixels.verify()
    if len(set(names))!=len(names):raise ValueError('Ambiguous channel names')
    pitch=[float(base['pixelSizeX'][0]),float(base['pixelSizeY'][0])]
    if not np.isfinite(pitch).all() or min(pitch)<=0 or not np.allclose(np.array(pitch)*[x,y],[viewport['width'],viewport['height']]):raise ValueError('Inconsistent reference physical grid')
    center=np.asarray(viewport['geomTransTransl'])+Rotation.from_quat(viewport['geomTransRot']).apply([viewport['width']/2,viewport['height']/2,0])
    selection=dict(kind='z_stack_slice',planeIndex0=plane_index0,planeNumber1=plane_index0+1,
        stackDimensionsXYZ=dims,stepUm=dz,planeCenterXYZ_um=center.tolist(),sourceFirstViewport=original,sourceChannels=channel_identity(channels),channelPixelSHA256=hashes)
    return np.stack(arrays),names,pitch,viewport,selection
