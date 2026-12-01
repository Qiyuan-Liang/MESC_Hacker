"""Read a completed selected MES stack using the existing disk/API adapter."""
from dataclasses import asdict
import json
import numpy as np
from scipy.spatial.transform import Rotation
from ..reader import iter_chunks
from .storage import Volume


def read_volume(unit, repository, cancel, progress):
    if unit.method != 2:
        raise ValueError('Select a completed Z-stack recording, then click Cell Map')
    original = unit
    def api_identity():
        with repository.lock:
            if not repository.connected or repository.api is None:
                raise ValueError('Connect FemtoAPI before opening this stack')
            api = repository.api
            info = api.query('getFileMetadata', original.api_handle.split(',')[0])
            holder = repository.sources.get(original.source_file)
            if holder is None or info.get('uuid') != holder.file_info.get('uuid'):
                raise ValueError('Source file changed; reconnect and select the stack again')
            base = api.unit_metadata(original.api_handle, 'BaseUnitMetadata')
            if base.get('uuid') != original.api_unit_uuid or base.get('isBeingRecorded') is not False:
                raise ValueError('Select the completed, unchanged Z stack')
            return dict(file=info, base=base,
                viewport=api.unit_metadata(original.api_handle, 'ReferenceViewport'),
                channels=api.unit_metadata(original.api_handle, 'ChannelInfo'))
    before = None
    if unit.source_read_only:
        before = api_identity()
        unit = repository.materialize(unit, cancel, progress)
        for key, attribute in [('base','BaseUnitMetadataJSON'), ('viewport','ReferenceViewportJSON'), ('channels','ChannelInfoJSON')]:
            if json.loads(unit.attributes.get(attribute, 'null')) != before[key]:
                raise ValueError('Cached stack metadata changed; reconnect FemtoAPI and select the stack again')
    elif unit.attributes.get('IsBeingRecorded', False):
        raise ValueError('Wait for the Z-stack recording to finish')
    if unit.error or not unit.layout or unit.layout.axis != 'Z' or unit.layout.samples < 2:
        raise ValueError(unit.error or 'The selected recording is not a calibrated volume')
    viewport = unit.viewport
    if viewport is None:
        raise ValueError('The MES stack has no recorded absolute viewport')
    # Use this unit's own viewport, never a linked background image.
    from ..reader import read_viewport
    import h5py
    with h5py.File(unit.file, 'r') as file:
        viewport = read_viewport(file[unit.path])
    if viewport is None:
        raise ValueError('Stack needs a calibrated viewport')
    count = unit.layout.samples
    dz = (float(unit.attributes['MaxZ']) - float(unit.attributes['MinZ'])) / (count - 1)
    if not np.isfinite(dz) or dz <= 0:
        raise ValueError('Invalid recorded Z spacing')
    if (viewport.width_px, viewport.height_px) != (unit.layout.width, unit.layout.height):
        raise ValueError('Viewport and stack pixel dimensions disagree')
    channels = []
    for index, channel in enumerate(unit.channels):
        volume = np.empty((count, unit.layout.height, unit.layout.width), dtype=channel.dtype)
        for first, chunk in iter_chunks(unit, channel, cancel, converted=False):
            volume[first:first+len(chunk)] = chunk
        channels.append(volume)
        progress(int(100*(index+1)/len(unit.channels)), 'Reading Cell Map volume')
    stack = Volume(np.stack(channels), [c.name for c in unit.channels])
    transform = np.eye(4)
    transform[:3, :3] = Rotation.from_quat(viewport.rotation).as_matrix() @ np.diag([viewport.width_um/viewport.width_px, viewport.height_um/viewport.height_px, dz])
    transform[:3, 3] = viewport.translation
    metadata = asdict(stack.metadata)
    metadata.update(pixel_to_absolute_um=transform.tolist(), coordinate_frame='MES recorded absolute µm',
                    display_invert_x=bool(viewport.invert_x), display_invert_y=bool(viewport.invert_y),
                    recording_name=unit.title, recording_comment=unit.comment,
                    source_unit=unit.path, source_file=str(unit.source_file or unit.file),
                    source_uuid=unit.api_unit_uuid, channel_calibration=[asdict(c) for c in unit.channels])
    if before is not None:
        from ..roi_transfer import frame_key
        metadata['source_frame']=frame_key(before['base'],before['file']['uuid'])
    else:
        from ..match_reference import disk_source_frame,disk_signature
        metadata['source_frame']=disk_source_frame(unit.attributes,unit.source_file or unit.file,disk_signature(unit.file))
    if not all(metadata['source_frame'].get(k) for k in ('spaceName','scanner')):
        metadata.pop('source_frame')  # Older files can still match their embedded calibrated image grid.
    if before is not None and api_identity() != before:
        raise ValueError('Stack identity, state or calibration changed during Cell Map loading')
    return stack, metadata, unit.title
