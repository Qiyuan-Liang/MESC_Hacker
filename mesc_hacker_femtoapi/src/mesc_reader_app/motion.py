# Mandatory: Do not modify ANY existing MES program, code, or installation file.
"""Read recorded RTMC total corrections at their native time base.

MES 8.6 manual, p. 249 identifies these three curves. The observed MESC files
store equidistant X values and Y runs with exclusive next-sample indices.
Only layouts with explicit timing, conversion and micrometre units are used.
"""
from __future__ import annotations

import math
import re

import h5py
import numpy as np

from .models import MotionCurveInfo, UnsupportedLayoutError
from .reader import check_cancel, native


def _conversion(attrs, axis):
    prefix = f"CurveData{axis}Conversion"
    kind = int(attrs.get(prefix + "Type", 0))
    if kind not in (0, 1):
        raise UnsupportedLayoutError(f"unsupported {axis} conversion {kind}")
    scale = float(attrs.get(prefix + "ConversionLinearScale", 1)) if kind == 1 else 1.0
    offset = float(attrs.get(prefix + "ConversionLinearOffset", 0)) if kind == 1 else 0.0
    if not math.isfinite(scale) or not math.isfinite(offset):
        raise UnsupportedLayoutError("nonfinite curve conversion")
    return scale, offset


def find_motion_curves(group, warnings, cancel=None):
    curves = []
    axes = set()
    for child in group.values():
        check_cancel(cancel)
        if not isinstance(child, h5py.Group):
            continue
        name = str(native(child.attrs.get("Name", "")))
        match = re.fullmatch(r"RTMC\s+([XYZ])\s+correction\s+\(total\)", name, re.IGNORECASE)
        if not match:
            continue
        axis = match.group(1).upper()
        try:
            a = child.attrs
            if axis in axes:
                raise UnsupportedLayoutError("duplicate correction axis")
            if int(a.get("CurveDataXType", -1)) != 1:
                raise UnsupportedLayoutError("non-equidistant timestamps")
            time_unit = str(native(a.get("CurveDataXConversionUnitName", "")))
            factor = {"ms": .001, "s": 1., "us": 1e-6, "µs": 1e-6, "μs": 1e-6}.get(time_unit)
            if factor is None:
                raise UnsupportedLayoutError(f"unknown time unit {time_unit!r}")
            y_unit = str(native(a.get("CurveDataYConversionUnitName", "")))
            if y_unit not in ("µm", "μm", "um"):
                raise UnsupportedLayoutError(f"unknown correction unit {y_unit!r}")
            x_scale, x_offset = _conversion(a, "X")
            y_scale, y_offset = _conversion(a, "Y")
            count = int(a["CurveDataXSize"])
            start = (float(a["CurveDataXRawX0"])*x_scale+x_offset)*factor
            interval = float(a["CurveDataXRawDelta"])*x_scale*factor
            if count < 1 or not math.isfinite(start) or not math.isfinite(interval) or interval <= 0:
                raise UnsupportedLayoutError("invalid sample count or timing")
            raw = child["CurveDataYRawData"]
            if raw.ndim != 1 or raw.dtype.kind not in "ifu":
                raise UnsupportedLayoutError("unsupported correction dataset")
            if "CurveDataYIdxNextSample" in child:
                if int(a.get("CurveDataYType", -1)) != 2:
                    raise UnsupportedLayoutError("unsupported run encoding")
                ends = child["CurveDataYIdxNextSample"]
                if ends.ndim != 1 or ends.dtype.kind not in "iu" or len(ends) != len(raw) or not len(ends):
                    raise UnsupportedLayoutError("invalid run datasets")
                previous = 0
                for first in range(0, len(ends), 8192):
                    check_cancel(cancel)
                    values = ends[first:first+8192]
                    if np.any(values <= previous) or np.any(values[1:] <= values[:-1]) or np.any(values > count):
                        raise UnsupportedLayoutError("nonmonotonic or out-of-range run endpoints")
                    previous = int(values[-1])
                if previous != count:
                    raise UnsupportedLayoutError("runs do not cover the recorded sample count")
                encoding = "rle"
            elif int(a.get("CurveDataYType", -1)) == 1 and len(raw) == count:
                encoding = "dense"
            else:
                raise UnsupportedLayoutError("correction sample count mismatch")
            curves.append(MotionCurveInfo(child.name, axis, count, start, interval, y_scale, y_offset, encoding))
            axes.add(axis)
        except (KeyError, ValueError, TypeError, OverflowError) as exc:
            warnings.append(f"{name} unavailable: {exc}")
    return sorted(curves, key=lambda c: c.axis)


def _run_at(ends, sample):
    """Binary search the first exclusive endpoint beyond a sample, on disk."""
    lo, hi = 0, len(ends)
    while lo < hi:
        mid = (lo+hi)//2
        if int(ends[mid]) <= sample:
            lo = mid+1
        else:
            hi = mid
    return lo


def iter_motion_chunks(unit, curve, first, stop, cancel=None, chunk_size=4096):
    with h5py.File(unit.file, "r") as file:
        group = file[curve.path]
        raw = group["CurveDataYRawData"]
        for base in range(first, stop, chunk_size):
            check_cancel(cancel)
            end = min(stop, base+chunk_size)
            if curve.encoding == "dense":
                values = raw[base:end].astype(float)
            else:
                endpoints = group["CurveDataYIdxNextSample"]
                lo, hi = _run_at(endpoints, base), _run_at(endpoints, end-1)+1
                ends = endpoints[lo:hi]
                runs = raw[lo:hi]
                values = runs[np.searchsorted(ends, np.arange(base, end), side="right")].astype(float)
            yield base, values*curve.scale+curve.offset


def motion_envelope(unit, start_s, stop_s, cancel=None, max_bins=3000):
    """Bounded min/max decimation, without resampling to the ROI time base."""
    result = {}
    for curve in unit.motion_curves:
        check_cancel(cancel)
        first = max(0, math.floor((start_s-curve.start_s)/curve.interval_s))
        stop = min(curve.samples, math.ceil((stop_s-curve.start_s)/curve.interval_s))
        if stop <= first:
            result[curve.axis] = (np.array([]), np.array([]))
            continue
        step = max(1, math.ceil((stop-first)/max_bins))
        bins = math.ceil((stop-first)/step)
        low, high = np.full(bins, np.inf), np.full(bins, -np.inf)
        for base, data in iter_motion_chunks(unit, curve, first, stop, cancel):
            positions = np.arange(base-first, base-first+len(data))//step
            np.minimum.at(low, positions, data)
            np.maximum.at(high, positions, data)
        times = curve.start_s+(first+np.arange(bins)*step)*curve.interval_s
        result[curve.axis] = (np.repeat(times, 2), np.column_stack((low, high)).reshape(-1))
    return result
