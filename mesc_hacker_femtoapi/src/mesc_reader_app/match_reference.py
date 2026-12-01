"""Read-only 2D reference loading for live Match FOV, without a target stack.

Mandatory: Do not modify ANY existing MES program, code, or installation file.
Completed units only, linked-reference identity checks and private owner-API
snapshots. Never open the native recording with an external HDF5 handle.
"""
import json
import uuid
from pathlib import Path

import h5py
import numpy as np
from scipy.spatial.transform import Rotation

from .registration_source import resolve_reference
from .femtoapi_transport import ReadOnlyFemtoAPI,download_recording,normalize_handle,PROJECT_ROOT
from .reader import attributes, channel_info, read_viewport


def disk_signature(path):
    st = Path(path).stat()
    return st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns


def disk_source_frame(attrs, source, signature):
    return dict(diskSource=str(Path(source).resolve()), diskRevision=list(signature),
                spaceName=attrs.get('SpaceName'), scanner=attrs.get('Scanner'))


def fetch_disk_reference(unit, signature, plane_index0=None):
    """Read only the selected plane from the normal disk reader's file or snapshot."""
    if unit.source_read_only or disk_signature(unit.file) != signature:
        raise ValueError('Disk reference changed. Reopen the saved recording.')
    with h5py.File(unit.file, 'r') as file:
        group = file[unit.path]
        attrs = attributes(group)
        method = int(attrs['MethodType'])
        if method != unit.method or bool(attrs.get('IsBeingRecorded', False)):
            raise ValueError('Disk reference changed or is still recording')
        image = group
        if method in range(5, 13):
            link = attrs.get('BackgroundImagePath')
            if not link or link not in file:
                raise ValueError('The special scan has no linked reference image')
            image = file[link]
        image_attrs = attributes(image)
        image_method = int(image_attrs['MethodType'])
        if bool(image_attrs.get('IsBeingRecorded', False)):
            raise ValueError('The reference image is still recording')
        geometry = read_viewport(image)
        if geometry is None:
            raise ValueError('The reference image has no calibrated viewport')
        x, y = geometry.width_px, geometry.height_px
        z = int(image_attrs.get('ZDim', 1))
        viewport = dict(width=geometry.width_um, height=geometry.height_um,
                        geomTransTransl=geometry.translation.tolist(),
                        geomTransRot=geometry.rotation.tolist())
        frame = 0
        selection = None
        if method == image_method == 2:
            if type(plane_index0) is not int or not 0 <= plane_index0 < z or z < 2:
                raise ValueError('Select a valid plane from the recorded Z stack')
            step = (float(image_attrs['MaxZ']) - float(image_attrs['MinZ'])) / (z - 1)
            if not np.isfinite(step) or step <= 0:
                raise ValueError('The recorded Z spacing is invalid')
            frame = plane_index0
            rotation = Rotation.from_quat(geometry.rotation)
            origin = geometry.translation + rotation.apply([0, 0, frame * step])
            viewport['geomTransTransl'] = origin.tolist()
            center = origin + rotation.apply([geometry.width_um / 2, geometry.height_um / 2, 0])
            selection = dict(kind='z_stack_slice', planeIndex0=frame, planeNumber1=frame + 1,
                             stepUm=step, planeCenterXYZ_um=center.tolist())
        elif image_method != 1 or plane_index0 is not None:
            raise ValueError('Select a full-frame snapshot, a linked special scan, or a Z-stack slice')
        expected_shape = (z if image_method == 2 else 1, y, x)
        channels = channel_info(image)
        if not channels or len({channel.name for channel in channels}) != len(channels):
            raise ValueError('Reference channels are missing or ambiguous')
        arrays = []
        for channel in channels:
            dataset = image[channel.key]
            if dataset.shape != expected_shape or dataset.dtype.kind not in 'iuf':
                raise ValueError('Reference must contain full-frame pixels on the calibrated grid')
            arrays.append(dataset[frame])
        pixels = np.stack(arrays)
        if not np.isfinite(pixels).all():
            raise ValueError('Reference pixels must be finite')
        pitch = [geometry.width_um / x, geometry.height_um / y]
        record = dict(referenceMeasurementPath=unit.path, referenceImagePath=image.name,
                      sourceFrame=disk_source_frame(attrs, unit.source_file or unit.file, signature),
                      viewport=viewport, selection=selection, readOnly=True)
    if disk_signature(unit.file) != signature:
        raise ValueError('Disk reference changed during reading. Reopen the saved recording.')
    directory = PROJECT_ROOT / 'runtime'
    directory.mkdir(exist_ok=True)
    path = directory / ('match_reference_' + uuid.uuid4().hex + '.json')
    record.update(pixelSizeXY_um=pitch, channels=[channel.name for channel in channels],
                  pixelCache=str(path.with_suffix('.npz')))
    np.savez(path.with_suffix('.npz'), pixels=pixels)
    path.write_text(json.dumps(record, indent=2, allow_nan=False), encoding='utf-8')
    return dict(pixels=pixels, channels=record['channels'], pixel_size_xy_um=pitch,
                inputManifest=str(path), rotation_xyzw=viewport['geomTransRot'], identity=record)


def fetch_reference(handle,expected=None,progress=None,factory=ReadOnlyFemtoAPI,plane_index0=None):
    handle=normalize_handle(handle,3);api=factory().connect()
    try:
        file=api.query('getFileMetadata',handle.split(',')[0]);base=api.unit_metadata(handle,'BaseUnitMetadata')
        pin=(expected or {}).get(handle,{})
        if pin.get('unitUuid') and pin['unitUuid']!=base.get('uuid'):raise ValueError('Reference identity changed; refresh/reselect')
        if pin.get('fileUuid') and pin['fileUuid']!=file.get('uuid'):raise ValueError('Reference file identity changed')
        if base.get('isBeingRecorded') is not False:raise ValueError('Reference must be inactive')
        if base.get('methodType')=='zStack':
            from .stack_reference import read_stack_plane,channel_identity
            pixels,channels,pitch,v,selection=read_stack_plane(api,handle,base,plane_index0,progress)
            after=api.unit_metadata(handle,'BaseUnitMetadata')
            if after!=base or after.get('isBeingRecorded') is not False:raise ValueError('Reference stack metadata changed during plane read')
            if api.unit_metadata(handle,'ReferenceViewport')['viewports']!=[selection['sourceFirstViewport']]:raise ValueError('Reference stack viewport changed')
            if channel_identity(api.unit_metadata(handle,'ChannelInfo')['channels'])!=selection['sourceChannels']:raise ValueError('Reference channel identities changed')
            if api.query('getFileMetadata',handle.split(',')[0]).get('uuid')!=file.get('uuid'):raise ValueError('Reference file changed')
            record=dict(referenceMeasurementHandle=handle,referenceImageHandle=handle,referenceUnitUuid=base['uuid'],fileUuid=file['uuid'],
                pixelSizeXY_um=pitch,channels=channels,viewport=v,readOnly=True,selection=selection)
            path=PROJECT_ROOT/'runtime'/('match_reference_'+uuid.uuid4().hex+'.json');path.parent.mkdir(exist_ok=True)
            np.savez(path.with_suffix('.npz'),pixels=pixels)
            record['sourceFrame']=dict(fileUuid=file['uuid'],spaceName=base.get('spaceName'),scanner=base.get('scanner'))
            record['pixelCache']=str(path.with_suffix('.npz'))
            path.write_text(json.dumps(record,indent=2),encoding='utf-8')
            return dict(pixels=pixels,channels=channels,pixel_size_xy_um=pitch,inputManifest=str(path),rotation_xyzw=v['geomTransRot'],identity=record)
        if plane_index0 is not None:raise ValueError('Selected Z plane belongs to a different recording type')
        image=resolve_reference(handle,base)
        directory,manifest=download_recording(api,image,progress)
        metadata=manifest['metadata'];b=metadata['BaseUnitMetadata']
        if b.get('methodType')!='timeSeries' or b['logicalDimSizes'][2]!=1:raise ValueError('Reference must be one full-frame image')
        views=metadata['ReferenceViewport']['viewports']
        if len(views)!=1:raise ValueError('Multiple reference viewports are unsupported')
        pitch=[float(b['pixelSizeX'][0]),float(b['pixelSizeY'][0])];v=views[0]
        if not np.isfinite(pitch).all() or min(pitch)<=0 or not np.allclose(np.array(pitch)*np.array(b['logicalDimSizes'][:2]),[v['width'],v['height']]):
            raise ValueError('Reference physical grid is inconsistent')
        channels=[c['name'] for c in manifest['channels']]
        pixels=np.stack([np.load(directory/c['file'],allow_pickle=False)[0] for c in manifest['channels']])
        after=api.unit_metadata(handle,'BaseUnitMetadata')
        if after.get('uuid')!=base.get('uuid') or resolve_reference(handle,after)!=image:raise ValueError('Reference link changed during reading')
        if api.query('getFileMetadata',handle.split(',')[0]).get('uuid')!=file.get('uuid'):raise ValueError('Reference file changed during reading')
        record=dict(referenceMeasurementHandle=handle,referenceImageHandle=image,referenceUnitUuid=base['uuid'],fileUuid=file['uuid'],
            pixelSizeXY_um=pitch,channels=channels,exportDirectory=str(directory),viewport=v,readOnly=True)
        record['sourceFrame']=dict(fileUuid=file['uuid'],spaceName=base.get('spaceName'),scanner=base.get('scanner'))
        path=PROJECT_ROOT/'runtime'/('match_reference_'+uuid.uuid4().hex+'.json');path.parent.mkdir(exist_ok=True)
        path.write_text(json.dumps(record,indent=2),encoding='utf-8')
        return dict(pixels=pixels,channels=channels,pixel_size_xy_um=pitch,inputManifest=str(path),
            rotation_xyzw=v['geomTransRot'],identity=record)
    finally:api.close()
