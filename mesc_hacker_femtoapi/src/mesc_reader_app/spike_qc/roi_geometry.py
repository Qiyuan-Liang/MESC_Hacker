"""Carry the geometry already validated for QC; never query the microscope."""
import numpy as np


def recorded_roi(roi, channel):
    center=np.asarray(roi.center,dtype=float)
    outline=np.asarray(roi.outline,dtype=float)
    if center.shape!=(3,) or not np.isfinite(center).all() or outline.ndim!=2 or outline.shape[1]!=3 or not np.isfinite(outline).all():
        raise ValueError('QC ROI has no finite recorded absolute XYZ geometry')
    return dict(number=roi.number,label=roi.label,kind=roi.kind,channel=channel,
                center_um=center.tolist(),outline_um=outline.tolist(),source=roi.source,
                bounds=list(roi.bounds),mask=None if roi.mask is None else roi.mask.tolist())
