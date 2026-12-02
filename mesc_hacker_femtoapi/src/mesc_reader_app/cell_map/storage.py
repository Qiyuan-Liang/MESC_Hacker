"""Portable, data-only volume projects. No pickle or microscope access."""
from dataclasses import asdict
import json
import os
from pathlib import Path
import tempfile
import numpy as np
from .vendor.image_stack import ChannelInfo, StackMetadata
from .vendor.models import Project


def json_value(value):
    """Preserve NumPy metadata values as data, without pickle or string coercion."""
    if isinstance(value, np.generic):
        return value.item()
    if isinstance(value, np.ndarray):
        return value.tolist()
    if isinstance(value, Path):
        return str(value)
    raise TypeError(f'Unsupported Cell Map metadata type: {type(value).__name__}')


class Volume:
    def __init__(self, pixels, names, metadata=None):
        self.pixels = np.asarray(pixels)
        if self.pixels.ndim != 4 or min(self.pixels.shape) < 1 or self.pixels.dtype.kind not in 'uif':
            raise ValueError('Expected a numeric C/Z/Y/X volume')
        if not np.isfinite(self.pixels).all():
            raise ValueError('Volume contains nonfinite pixels')
        self.size_c, self.size_z, self.size_y, self.size_x = self.pixels.shape
        if len(names) != self.size_c:
            raise ValueError('Channel names do not match volume')
        self.dtype = self.pixels.dtype
        self.path = Path('MES-stack')
        self.metadata = StackMetadata(str(self.path), 'CZYX', self.pixels.shape, str(self.dtype),
                                      self.size_x, self.size_y, self.size_z, self.size_c)
        self.channels = [ChannelInfo(i, name, '#00ff00' if i == 0 else '#ff0000') for i, name in enumerate(names)]
        self.frame = metadata or {}

    def plane(self, channel, z_index):
        return self.pixels[channel, z_index]

    def close(self):
        pass


def synchronize(project):
    """Stored MES image frame maps local pixel/plane positions to absolute µm."""
    matrix = project.image_metadata.get('pixel_to_absolute_um')
    from .geometry import update_center,validate_anchors
    sizes=project.image_metadata
    for cell in project.cells:
        update_center(cell)
        if cell.roi_kind=='line':
            anchors=validate_anchors(cell.anchors,[sizes['size_x'],sizes['size_y'],sizes['size_z']])
            cell.anchors=anchors.tolist()
            cell.anchors_um=None if matrix is None else (np.c_[anchors,np.ones(2)]@np.asarray(matrix,float).T)[:,:3].tolist()
    if matrix is None:
        return
    matrix = np.asarray(matrix, dtype=float)
    if matrix.shape != (4, 4) or not np.isfinite(matrix).all():
        raise ValueError('Invalid absolute-coordinate transform')
    sizes = project.image_metadata
    for cell in project.cells:
        z_position = cell.z_index if cell.z_position is None else cell.z_position
        if not (0 <= cell.x_px < sizes['size_x'] and 0 <= cell.y_px < sizes['size_y'] and 0 <= cell.z_index < sizes['size_z']):
            raise ValueError('ROI lies outside its source volume')
        if not np.isfinite(z_position) or not 0 <= z_position <= sizes['size_z']-1:
            raise ValueError('ROI depth lies outside its source volume')
        point = matrix @ [cell.x_px, cell.y_px, z_position, 1.0]
        cell.physical_x, cell.physical_y, cell.physical_z = map(float, point[:3])


def save_bundle(path, stack, project):
    synchronize(project)
    path = Path(path)
    names = [c.name for c in stack.channels]
    payload = dict(format='mesc-cell-map', version=2 if any(c.roi_kind=='line' for c in project.cells) else 1, project=project.to_dict(), channels=names)
    manifest = json.dumps(payload, allow_nan=False, default=json_value)
    pixels = np.stack([np.stack([stack.plane(c, z) for z in range(stack.size_z)]) for c in range(stack.size_c)])
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, prefix=path.name+'.', suffix='.tmp', delete=False) as stream:
            temporary = Path(stream.name)
            np.savez_compressed(stream, pixels=pixels, manifest=np.array(manifest))
            stream.flush(); os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        if temporary is not None and temporary.exists():
            temporary.unlink()


def load_bundle(path):
    with np.load(path, allow_pickle=False) as archive:
        manifest = json.loads(str(archive['manifest'].item()))
        if manifest.get('format') != 'mesc-cell-map' or manifest.get('version') not in (1,2):
            raise ValueError('Unsupported Cell Map project')
        project = Project.from_dict(manifest['project'])
        stack = Volume(archive['pixels'].copy(), manifest['channels'], project.image_metadata)
    for key in ('size_x', 'size_y', 'size_z', 'size_c'):
        if project.image_metadata.get(key) != getattr(stack, key):
            raise ValueError('Project geometry differs from embedded image')
    synchronize(project)
    return stack, project
