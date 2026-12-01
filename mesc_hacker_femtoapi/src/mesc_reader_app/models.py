# Mandatory: Do not modify ANY existing MES program, code, or installation file.
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from datetime import datetime, timezone
from math import isfinite

import numpy as np


class UnsupportedLayoutError(ValueError):
    """A recording can be inspected but cannot safely be interpreted."""


class CancelledError(Exception):
    pass


@dataclass
class ChannelInfo:
    key: str
    name: str
    scale: float
    offset: float
    shape: tuple[int, ...]
    dtype: str
    conversion_supported: bool = True


@dataclass
class LogicalDatasetLayout:
    sample_axis: int
    samples: int
    height: int
    width: int
    axis: str  # T or Z


@dataclass
class Viewport:
    translation: np.ndarray
    rotation: np.ndarray  # scipy xyzw quaternion
    width_um: float
    height_um: float
    width_px: int
    height_px: int
    invert_x: bool = False
    invert_y: bool = False


@dataclass(frozen=True)
class MotionCurveInfo:
    path: str
    axis: str
    samples: int
    start_s: float
    interval_s: float
    scale: float
    offset: float
    encoding: str  # rle or dense


def recording_start_time(attributes: dict[str, Any]) -> str:
    """Format the measurement's POSIX time without rounding its nanoseconds.

    POSIX is absolute; display the computer's local offset explicitly. Never
    substitute file creation/modification time for acquisition time.
    """
    try:
        seconds = int(attributes["MeasurementDatePosix"])
        nanos = int(attributes.get("MeasurementDateNanoSecs", 0))
        if seconds < 0 or not 0 <= nanos < 1_000_000_000:
            return "Not recorded"
        value = datetime.fromtimestamp(seconds, timezone.utc).astimezone()
        zone = value.strftime("%z")
        zone = zone[:3] + ":" + zone[3:]
        fraction = f".{nanos:09d}" if "MeasurementDateNanoSecs" in attributes else ""
        return value.strftime("%Y-%m-%d %H:%M:%S") + fraction + " " + zone
    except (KeyError, TypeError, ValueError, OverflowError, OSError):
        return "Not recorded"


@dataclass
class RoiInfo:
    number: int
    label: str
    kind: str
    bounds: tuple[int, int, int, int]  # y0, y1, x0, x1, exclusive upper bounds
    coordinates: np.ndarray  # local ROI y, x, xyz in absolute objective micrometres
    outline: np.ndarray
    mask: np.ndarray | None = None
    source: str = "measurement"
    pixel_size: tuple[float, float] = (float("nan"), float("nan"))

    @property
    def center(self) -> np.ndarray:
        points = self.coordinates[self.mask] if self.mask is not None else self.coordinates.reshape(-1, 3)
        return points.mean(axis=0)

    @property
    def pixel_count(self) -> int:
        return int(self.mask.sum()) if self.mask is not None else int(np.prod(self.coordinates.shape[:2]))


@dataclass
class MeasurementUnit:
    file: Path
    path: str
    session: int
    unit: int
    method: int
    mode: str
    comment: str
    background: bool
    channels: list[ChannelInfo]
    attributes: dict[str, Any]
    layout: LogicalDatasetLayout | None = None
    rois: list[RoiInfo] = field(default_factory=list)
    measurement_rois: list[RoiInfo] = field(default_factory=list)
    viewport: Viewport | None = None
    reference_path: str | None = None
    warnings: list[str] = field(default_factory=list)
    error: str | None = None
    experimental: bool = False
    metadata: dict[str, Any] = field(default_factory=dict)
    source_file: Path | None = None
    motion_curves: list[MotionCurveInfo] = field(default_factory=list)
    api_handle: str | None = None
    api_unit_uuid: str | None = None
    source_read_only: bool = False

    @property
    def title(self) -> str:
        comment = " ".join(self.comment.split())
        return f"MUnit_{self.unit}" + (f" — {comment}" if comment else "")

    @property
    def interval_s(self) -> float | None:
        step = self.attributes.get("TStepInMs")
        return float(step) / 1000 if step is not None and float(step) > 0 else None

    @property
    def duration_s(self) -> float | None:
        """Temporal duration, including API catalog entries without trial pixels."""
        interval = self.interval_s
        if interval is None or not isfinite(interval):
            return None
        if self.layout:
            return self.layout.samples * interval if self.layout.axis == "T" else None
        dims = self.attributes.get("LogicalDimSizes")
        if self.method == 6 and isinstance(dims,list) and len(dims)==2 and all(type(n) is int and n>0 for n in dims):
            return dims[1] * interval
        if self.method in (1, 5, 6, 7, 8, 9, 10, 11, 12) and isinstance(dims, list) and len(dims) == 3:
            if all(type(n) is int and n > 0 for n in dims):
                return dims[2] * interval
        return None

    @property
    def origin(self) -> np.ndarray:
        return np.asarray(self.attributes.get("LabelingOriginTransl", [0, 0, 0]), dtype=float)

    @property
    def trace_capable(self) -> bool:
        return bool(self.layout and self.layout.axis == "T" and self.rois and not self.error and self.interval_s)

    @property
    def viewer_capable(self) -> bool:
        return self.trace_capable or bool(self.motion_curves)


@dataclass
class ExportRequest:
    units: list[MeasurementUnit]
    directory: Path
    traces: tuple[str, ...] = ("UG", "UR")
    spatial: tuple[str, ...] = ("UG", "UR")
    raw: tuple[str, ...] = ()
    coordinates: bool = True
    reference_formats: tuple[str, ...] = ("png",)
    roi_overlay: bool = False
    metadata: bool = True


@dataclass
class ExportResult:
    files: list[Path] = field(default_factory=list)
    messages: list[str] = field(default_factory=list)
    cancelled: bool = False


@dataclass
class TrialDeletionOutcome:
    source: Path
    units: list[MeasurementUnit] | None = None
    deleted: tuple[str, ...] = ()
    error: str | None = None


@dataclass
class TrialDeletionResult:
    outcomes: list[TrialDeletionOutcome] = field(default_factory=list)
    cancelled: bool = False
