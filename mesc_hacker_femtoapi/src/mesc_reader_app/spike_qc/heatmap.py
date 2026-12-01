"""Per-column standardized heatmap values; no detector/QC threshold changes."""
import numpy as np


def column_zscores(values):
    values=np.asarray(values,float);result=np.full(values.shape,np.nan)
    finite=np.isfinite(values)
    if finite.any():
        data=values[finite];spread=float(np.std(data))
        result[finite]=(data-float(np.mean(data)))/spread if spread>0 else 0.
    return result


def heatmap_rgb(z):
    """Light blue = low, white = mean, light orange = high; saturate at +/-2 SD."""
    if not np.isfinite(z):return None
    neutral=np.array([248,250,252]);end=np.array([139,185,223] if z<0 else [238,156,112])
    weight=min(1.,abs(float(z))/2)
    return tuple(np.rint(neutral+(end-neutral)*weight).astype(int).tolist())
