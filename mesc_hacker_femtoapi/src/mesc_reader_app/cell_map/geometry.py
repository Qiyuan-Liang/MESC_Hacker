"""Point/Line geometry in the immutable image volume. No microscope access."""
import numpy as np


def line_anchors(cell):
    points=np.asarray(cell.anchors,float)
    if points.shape!=(2,3) or not np.isfinite(points).all() or np.linalg.norm(points[1]-points[0])<1e-9:
        raise ValueError('A Line ROI needs two distinct finite XYZ anchors.')
    return points


def validate_anchors(points,shape):
    points=np.asarray(points,float)
    if points.shape!=(2,3) or not np.isfinite(points).all() or np.linalg.norm(points[1]-points[0])<1e-9:
        raise ValueError('Choose two distinct finite anchors.')
    nx,ny,nz=shape
    if np.any(points<0) or np.any(points[:,0]>=nx) or np.any(points[:,1]>=ny) or np.any(points[:,2]>nz-1):
        raise ValueError('Both Line anchors must remain inside the Cell Map volume.')
    return points


def update_center(cell):
    if cell.roi_kind not in ('point','line'):raise ValueError('Unknown Cell Map ROI type.')
    if cell.roi_kind=='line':
        center=line_anchors(cell).mean(axis=0)
        cell.x_px,cell.y_px,cell.z_position=map(float,center)
        cell.z_index=int(round(cell.z_position))


def anchor_symbol(depth,current):
    return 's' if abs(depth-current)<.5 else 't1' if depth<current else 't'
