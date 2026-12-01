# Mandatory: Do not modify ANY existing MES program, code, or installation file.
from __future__ import annotations

import json
import re
from pathlib import Path
from threading import Event
from typing import Callable, Iterator

import h5py
import numpy as np
from scipy.spatial.transform import Rotation

from .models import (CancelledError, ChannelInfo, LogicalDatasetLayout, MeasurementUnit,
                     RoiInfo, UnsupportedLayoutError, Viewport)

MODES = {0: "General data", 1: "Time Series", 2: "Z-stack", 3: "Volume",
         4: "Electrophysiology", 5: "Point", 6: "Line", 7: "Multiline",
         8: "Chessboard", 9: "Transverse Ribbon", 10: "Longitudinal Ribbon",
         11: "Multicube", 12: "Snake"}


def check_cancel(cancel: Event | None) -> None:
    if cancel is not None and cancel.is_set():
        raise CancelledError()


def native(value):
    if isinstance(value, h5py.Empty):
        return None  # HDF5 null-dataspace attributes are not NumPy scalars.
    if isinstance(value, bytes):
        return value.decode("utf-8", errors="replace").rstrip("\x00")
    if isinstance(value, np.ndarray):
        return [native(x) for x in value.tolist()] if value.ndim else native(value.item())
    if isinstance(value, np.generic):
        return native(value.item())
    return value


def attributes(group: h5py.Group) -> dict:
    return {key: native(value) for key, value in group.attrs.items()}


def decode(value, default=None):
    if value is None or (isinstance(value, str) and not value.strip()):
        return {} if default is None else default
    return json.loads(value) if isinstance(value, str) else value


def as_list(value):
    return value if isinstance(value, list) else [value]


def channel_info(group: h5py.Group) -> list[ChannelInfo]:
    result = []
    for key in sorted((k for k in group if re.fullmatch(r"Channel_\d+", k)), key=lambda k: int(k.split("_")[1])):
        ds = group[key]
        if not isinstance(ds, h5py.Dataset):
            continue
        name = str(native(group.attrs.get(f"{key}_Name", key)))
        conversion = int(group.attrs.get(f"{key}_Conversion_Type", 1))
        scale = float(group.attrs.get(f"{key}_Conversion_ConversionLinearScale", 1))
        offset = float(group.attrs.get(f"{key}_Conversion_ConversionLinearOffset", 0))
        result.append(ChannelInfo(key, name, scale, offset, ds.shape, str(ds.dtype),
                                  conversion in (0, 1) and np.isfinite(scale) and np.isfinite(offset)))
    return result


def index_file(path: str | Path, cancel: Event | None = None,
               progress: Callable[[int, str], None] | None = None) -> list[MeasurementUnit]:
    path = Path(path).resolve()
    units = []
    with h5py.File(path, "r") as file:
        keys = [(s, u) for s in file if re.fullmatch(r"MSession_\d+", s)
                for u in file[s] if re.fullmatch(r"MUnit_\d+", u)]
        keys.sort(key=lambda pair: tuple(int(x.split("_")[1]) for x in pair))
        for i, (s, u) in enumerate(keys):
            check_cancel(cancel)
            group = file[f"{s}/{u}"]
            # Index only small scalar attributes; large JSON is loaded on selection.
            attrs = {k: native(group.attrs[k]) for k in group.attrs if not k.endswith("JSON")}
            method = int(attrs.get("MethodType", -1))
            # MES assigns nonzero roles to reference and other auxiliary units.
            # Older files also use roles 3/4 (AIC amplitudes/factors), not just
            # the background/motion-correction roles 1/2.
            role = attrs.get("ImageRole")
            try:
                auxiliary = int(role) != 0 if role is not None else (
                    str(attrs.get("ImageRoleDebugString", "measurement")).casefold() != "measurement")
            except (TypeError, ValueError):
                auxiliary = str(attrs.get("ImageRoleDebugString", "measurement")).casefold() != "measurement"
            record = MeasurementUnit(path, f"/{s}/{u}", int(s.split("_")[1]), int(u.split("_")[1]),
                                     method, MODES.get(method, f"Unknown ({method})"),
                                     str(attrs.get("Comment", "")), auxiliary,
                                     channel_info(group), attrs)
            adapter = ADAPTERS.get(method)
            if adapter:
                try:
                    record.layout = adapter.layout(record)
                except (ValueError, IndexError) as exc:
                    record.error = str(exc)
            else:
                record.error = f"{record.mode} export is not supported in this version."
            units.append(record)
            if progress:
                progress(round((i + 1) * 100 / max(1, len(keys))), f"Reading {s}/{u}")
    if not units:
        raise ValueError("No MSession/MUnit recordings were found in this HDF5 file.")
    return units


def metadata_tree(group: h5py.Group, cancel: Event | None) -> dict:
    check_cancel(cancel)
    attrs = attributes(group)
    for key in attrs:
        if key.endswith("JSON"):
            try:
                attrs[key] = decode(attrs[key])
            except (ValueError, TypeError):
                pass
    children = {}
    for key in group:
        obj = group[key]
        if isinstance(obj, h5py.Dataset):
            children[key] = {"path": obj.name, "shape": list(obj.shape), "dtype": str(obj.dtype),
                             "compression": obj.compression, "attributes": attributes(obj)}
        else:
            children[key] = metadata_tree(obj, cancel)
    return {"attributes": attrs, "children": children}


def read_viewport(group: h5py.Group) -> Viewport | None:
    data = decode(native(group.attrs.get("ReferenceViewportJSON", "")))
    views = as_list(data.get("viewports", []))
    if not views:
        return None
    if len(views) != 1:
        raise UnsupportedLayoutError("Multiple reference viewports require a dedicated geometry adapter.")
    v = views[0]
    viewport = Viewport(np.asarray(v["geomTransTransl"], float), np.asarray(v["geomTransRot"], float),
                       float(v["width"]), float(v["height"]), int(group.attrs["XDim"]), int(group.attrs["YDim"]),
                       bool(group.attrs.get("XAxisInvertedDisplay", 0)), bool(group.attrs.get("YAxisInvertedDisplay", 0)))
    if min(viewport.width_um, viewport.height_um, viewport.width_px, viewport.height_px) <= 0:
        raise UnsupportedLayoutError("Reference viewport dimensions must be positive.")
    Rotation.from_quat(viewport.rotation)
    return viewport


def project(viewport: Viewport, xyz: np.ndarray) -> np.ndarray:
    """Continuous, zero-based pixel coordinates in the reference's native XY plane."""
    local = Rotation.from_quat(viewport.rotation).inv().apply(np.asarray(xyz).reshape(-1, 3) - viewport.translation)
    return local[:, :2] * [viewport.width_px / viewport.width_um, viewport.height_px / viewport.height_um]


class ScanAdapter:
    sample_axis = 0
    axis = "T"
    experimental = False

    def layout(self, unit: MeasurementUnit) -> LogicalDatasetLayout:
        if not unit.channels:
            raise UnsupportedLayoutError("No image channels found.")
        shape = unit.channels[0].shape
        if len(shape) != 3 or any(c.shape != shape for c in unit.channels):
            raise UnsupportedLayoutError(f"Expected matching three-dimensional channels; found {shape}.")
        if any(n < 1 for n in shape):
            raise UnsupportedLayoutError(f"Empty channel dataset: {shape}.")
        normal = [shape[self.sample_axis]] + [n for i, n in enumerate(shape) if i != self.sample_axis]
        return LogicalDatasetLayout(self.sample_axis, *normal, self.axis)

    def geometry(self, unit: MeasurementUnit) -> list[RoiInfo]:
        return []


class FullFrameAdapter(ScanAdapter):
    pass


class ZStackAdapter(FullFrameAdapter):
    axis = "Z"


def active_scan_pattern(mapping, protocol, scanner):
    """Resolve the recorded main map and its pattern, including legacy files."""
    version = int(mapping.get("coordinateMapFormatVersion", 1))
    if version not in (1, 2):
        raise UnsupportedLayoutError(f"Unsupported coordinate-map version {version}.")
    base = 1 if version == 1 else 0
    maps = as_list(mapping.get("maps", []))
    idx = int(mapping.get("mainPatternMapIdx", base)) - base
    if not 0 <= idx < len(maps):
        raise UnsupportedLayoutError("Missing or invalid main coordinate map.")
    map_indices = list(np.asarray(mapping.get("mapIdxs", [idx + base])).reshape(-1))
    for section in as_list(mapping.get("sections", [])):
        map_indices.extend(np.asarray(section.get("mapIdxs", [idx + base])).reshape(-1))
    if any(value != idx + base for value in map_indices):
        raise UnsupportedLayoutError("Time-varying coordinate maps are not yet supported.")
    data = maps[idx]
    if version == 2:
        pattern_idx = int(data["patternIdx"])
    else:
        scanner_protocol = protocol["protocol"]
        scanners = scanner_protocol.get("scanners", scanner_protocol)
        if isinstance(scanners, list):
            matching = [item for item in scanners if item.get("name") == scanner]
            if len(matching) != 1:
                raise UnsupportedLayoutError("Cannot identify the recording's scanner protocol.")
            scanners = matching[0]
        pattern_idx = int(scanners["mainPatternIndex"]) - 1
    patterns = as_list(protocol["scanPatterns"]["patterns"])
    if not 0 <= pattern_idx < len(patterns):
        raise UnsupportedLayoutError("Invalid scan-pattern index in coordinate metadata.")
    return version, data, pattern_idx, patterns[pattern_idx]


class SpecialAdapter(ScanAdapter):
    geometry_key = "contours"

    def geometry(self, unit: MeasurementUnit) -> list[RoiInfo]:
        mapping = decode(unit.attributes.get("CoordinateMapJSON"))
        protocol = decode(unit.attributes.get("MultiROIProtocolJSON"))
        version, data, _, pattern = active_scan_pattern(mapping, protocol, unit.attributes.get("Scanner"))
        base = 1 if version == 1 else 0
        bounds = as_list(data.get("measurementROIs", []))
        raw_coords = data.get(self.geometry_key, [])
        if not bounds or not raw_coords:
            raise UnsupportedLayoutError(f"Missing measurement ROIs or {self.geometry_key}.")
        # One ROI can be represented as 3xN rather than 1x3xN.
        singleton = len(raw_coords) == 3 and isinstance(raw_coords[0][0], (int, float))
        coords = [raw_coords] if singleton else raw_coords
        if len(coords) != len(bounds):
            raise UnsupportedLayoutError("Coordinate and measurement ROI counts do not match.")
        size = (float(pattern.get("pixelSizeX", pattern.get("pixelSizeL", pattern.get("pixelSize", 0)))),
                float(pattern.get("pixelSizeY", pattern.get("pixelSizeT", pattern.get("pixelSize", 0)))))
        if min(size) <= 0:
            raise UnsupportedLayoutError("Missing spatial pixel size in active scan pattern.")
        rois = []
        for i, (rect, coord) in enumerate(zip(bounds, coords), 1):
            # Both versions store inclusive endpoints; only the index base changed.
            lo = np.asarray(rect["lowerLeftFramePix"], dtype=int) - base
            hi = np.asarray(rect["upperRightFramePix"], dtype=int) - base + 1
            x0, y0 = lo
            x1, y1 = hi
            layout = unit.layout
            if not (0 <= x0 < x1 <= layout.width and 0 <= y0 < y1 <= layout.height):
                raise UnsupportedLayoutError(f"ROI {i} falls outside the logical frame.")
            xyz = np.asarray(coord, float).T
            if xyz.ndim != 2 or xyz.shape[1] != 3 or not np.isfinite(xyz).all():
                raise UnsupportedLayoutError(f"Invalid absolute coordinates for ROI {i}.")
            locations = self.locations_for_version(xyz, y1-y0, x1-x0, version)
            rois.append(RoiInfo(i, str(i), "line" if unit.method == 6 else "polygonXY",
                                (y0, y1, x0, x1), locations, xyz, pixel_size=size))
        return rois

    def locations_for_version(self, xyz, height, width, version):
        return self.locations(xyz, height, width)

    def locations(self, xyz, height, width):
        if len(xyz) != 4:
            raise UnsupportedLayoutError("Chessboard contour must contain four corners.")
        # MES contour order: bottom-right, top-right, top-left, bottom-left.
        x = np.linspace(0, 1, width)[None, :, None]
        y = np.linspace(0, 1, height)[:, None, None]
        return (1-y)*((1-x)*xyz[3]+x*xyz[0]) + y*((1-x)*xyz[2]+x*xyz[1])


class LineAdapter(SpecialAdapter):
    sample_axis = 1
    geometry_key = "driftEndPoints"

    def locations(self, xyz, height, width):
        if len(xyz) < 2:
            raise UnsupportedLayoutError("Line geometry requires at least two drift endpoints.")
        # Each stored drift is sampled equally; endpoint order is acquisition order.
        values = np.stack([np.interp(np.linspace(0, 1, width), np.linspace(0, 1, len(xyz)), xyz[:, i]) for i in range(3)], axis=-1)
        return np.broadcast_to(values, (height, width, 3)).copy()


class ChessboardAdapter(SpecialAdapter):
    experimental = True

    def locations_for_version(self, xyz, height, width, version):
        if version == 1:
            return self.locations(xyz, height, width)
        if len(xyz) != 4:
            raise UnsupportedLayoutError("Chessboard contour must contain four corners.")
        # v2 absolute contour edges: LL, LR, UR, UL (already rotated into XYZ).
        # Place pixels at cell centers, not on the outer contour edges.
        x = ((np.arange(width)+.5)/width)[None,:,None]
        y = ((np.arange(height)+.5)/height)[:,None,None]
        return (1-y)*((1-x)*xyz[0]+x*xyz[1]) + y*((1-x)*xyz[3]+x*xyz[2])


class RibbonAdapter(SpecialAdapter):
    experimental = True

    def locations(self, xyz, height, width):
        if len(xyz) < 4 or len(xyz) % 2:
            raise UnsupportedLayoutError("Ribbon contour must contain two ordered boundaries.")
        half = len(xyz) // 2
        x = np.linspace(0, 1, width)
        lower = np.stack([np.interp(x, np.linspace(0, 1, half), xyz[:half, i]) for i in range(3)], axis=-1)
        upper = np.stack([np.interp(x, np.linspace(0, 1, half), xyz[half:][::-1, i]) for i in range(3)], axis=-1)
        y = np.linspace(0, 1, height)[:, None, None]
        return (1-y)*lower[None] + y*upper[None]


ADAPTERS = {1: FullFrameAdapter(), 2: ZStackAdapter(), 6: LineAdapter(),
            8: ChessboardAdapter(), 9: RibbonAdapter(), 10: RibbonAdapter()}


def polygon_mask(x, y, vertices):
    inside = np.zeros(x.shape, dtype=bool)
    boundary = np.zeros(x.shape, dtype=bool)
    for a, b in zip(vertices, np.roll(vertices, -1, axis=0)):
        dx, dy = b-a
        cross = (x-a[0])*dy-(y-a[1])*dx
        boundary |= (np.abs(cross) < 1e-8) & (x >= min(a[0], b[0])-1e-8) & (x <= max(a[0], b[0])+1e-8) & (y >= min(a[1], b[1])-1e-8) & (y <= max(a[1], b[1])+1e-8)
        if dy != 0:
            inside ^= ((a[1] > y) != (b[1] > y)) & (x < dx*(y-a[1])/dy+a[0])
    return inside | boundary


def analysis_rois(unit: MeasurementUnit) -> list[RoiInfo]:
    """Interpret saved polygonXY in scan-plane micrometres, as used by MES."""
    roi_data = decode(unit.attributes.get("ROIJSON"), {})
    saved = roi_data.get("rois", [])
    if not saved:
        return unit.measurement_rois
    saved = as_list(saved)
    result = []
    owners = []
    try:
        sizes = {r.pixel_size for r in unit.measurement_rois}
        if len(sizes) != 1:
            raise ValueError("inconsistent scan-plane pixel sizes")
        sx, sy = next(iter(sizes))
        for entry in saved:
            if entry.get("role", "standard") != "standard":
                continue
            if entry.get("type") != "polygonXY" or entry.get("firstZPlane", 1) != 1 or entry.get("lastZPlane", 1) != 1:
                raise ValueError("unsupported analysis ROI type or depth")
            vertices = np.asarray(entry["vertices"], float)
            if vertices.ndim != 2 or vertices.shape[1] != 2 or len(vertices) < 2:
                raise ValueError("invalid analysis polygon")
            if unit.method == 6 and int(roi_data.get("roiFormatVersion", 1)) >= 2 and len(vertices) == 2:
                # MES 8.6 native curve exports use [floor(left)-1, floor(right))
                # in the packed line. This can include the boundary sample just
                # before the corresponding measurement ROI, so map globally.
                lo = max(0, int(np.floor(vertices[:, 0].min()/sx))-1)
                hi = min(unit.layout.width, int(np.floor(vertices[:, 0].max()/sx)))
                if hi <= lo:
                    raise ValueError("analysis line ROI is empty")
                canvas = np.full((unit.layout.height, unit.layout.width, 3), np.nan)
                for measured in unit.measurement_rois:
                    my0, my1, mx0, mx1 = measured.bounds
                    canvas[my0:my1, mx0:mx1] = measured.coordinates
                coordinates = canvas[:, lo:hi]
                if not np.isfinite(coordinates).all():
                    raise ValueError("analysis line ROI includes unmapped pixels")
                overlaps = [(max(0, min(hi, r.bounds[3])-max(lo, r.bounds[2])), r)
                            for r in unit.measurement_rois]
                measured = max(overlaps, key=lambda pair: pair[0])[1]
                result.append(RoiInfo(len(result)+1, str(entry.get("label", len(result)+1)), entry["type"],
                                      (0, unit.layout.height, lo, hi), coordinates, measured.outline,
                                      np.ones(coordinates.shape[:2], dtype=bool), "analysis", measured.pixel_size))
                owners.append(measured.bounds)
                continue
            matches = []
            for roi in unit.measurement_rois:
                y0, y1, x0, x1 = roi.bounds
                xx, yy = np.meshgrid(np.arange(x0, x1)*sx, np.arange(y0, y1)*sy)
                if unit.method == 6 and len(vertices) == 2:
                    mask = (xx >= vertices[:, 0].min()) & (xx <= vertices[:, 0].max())
                elif len(vertices) >= 3:
                    mask = polygon_mask(xx, yy, vertices)
                else:
                    raise ValueError("area ROI needs at least three vertices")
                if mask.any():
                    matches.append((roi, mask))
            if len(matches) != 1:
                raise ValueError("analysis ROI is empty or crosses measurement ROI boundaries")
            roi, mask = matches[0]
            result.append(RoiInfo(len(result)+1, str(entry.get("label", len(result)+1)), entry["type"],
                                  roi.bounds, roi.coordinates, roi.outline, mask, "analysis", roi.pixel_size))
            owners.append(roi.bounds)
        if not result:
            raise ValueError("no standard analysis ROIs")
        if unit.method in (6,8):
            # Measurement tiles/lines are independent sampled targets.
            # MESc may expose only a partial saved-analysis polygon list; it
            # must not silently remove the remaining acquired tiles from traces,
            # overlays, QC or export. Preserve valid saved masks for covered
            # tiles and use full measurement masks only for uncovered tiles.
            # Line-v2 analysis bounds can include one preceding boundary sample
            # and differ from their acquired line's rectangle. Associate using
            # the measured target selected above, never exact result bounds.
            covered = set(owners)
            missing = [r for r in unit.measurement_rois if r.bounds not in covered]
            if missing:
                from dataclasses import replace
                ordered = []
                for measured in unit.measurement_rois:
                    ordered.extend([r for r,owner in zip(result,owners) if owner == measured.bounds] or [measured])
                unit.warnings.append(
                    f"Partial saved {'Line' if unit.method==6 else 'Chessboard'} analysis ROIs: {len(missing)} sampled target(s) "
                    "had no analysis polygon; retaining their full measurement ROIs.")
                return [replace(r, number=i) for i, r in enumerate(ordered, 1)]
        return result
    except (ValueError, KeyError, TypeError) as exc:
        unit.warnings.append(f"Saved analysis ROIs could not be mapped ({exc}); using measurement ROIs.")
        return unit.measurement_rois


def load_unit(unit: MeasurementUnit, cancel: Event | None = None) -> MeasurementUnit:
    from dataclasses import replace
    from .motion import find_motion_curves
    unit = replace(unit, warnings=[], rois=[], measurement_rois=[], metadata={}, motion_curves=[])
    with h5py.File(unit.file, "r") as file:
        group = file[unit.path]
        unit.attributes = attributes(group)
        unit.warnings.extend(decode(unit.attributes.get("FemtoAPICacheWarningsJSON"), []))
        unit.metadata = {"file": attributes(file), "session": attributes(group.parent), "recording": metadata_tree(group, cancel)}
        # In-app comment edits override the immutable snapshot's original text.
        unit.attributes["Comment"] = unit.comment
        unit.metadata["recording"]["attributes"]["Comment"] = unit.comment
        if unit.source_read_only and "BaseUnitMetadataJSON" in unit.attributes:
            api_base = decode(unit.attributes["BaseUnitMetadataJSON"])
            if isinstance(api_base, dict):
                api_base["comment"] = unit.comment
                unit.attributes["BaseUnitMetadataJSON"] = json.dumps(api_base)
                unit.metadata["recording"]["attributes"]["BaseUnitMetadataJSON"] = api_base
        unit.channels = channel_info(group)
        unit.motion_curves = find_motion_curves(group, unit.warnings, cancel)
        reference = unit.attributes.get("BackgroundImagePath")
        if reference and reference in file:
            unit.reference_path = reference
        elif reference:
            unit.warnings.append(f"Linked reference image is missing: {reference}")
        try:
            unit.viewport = read_viewport(file[unit.reference_path] if unit.reference_path else group)
        except (ValueError, KeyError, TypeError) as exc:
            unit.warnings.append(f"Reference geometry unavailable: {exc}")
        adapter = ADAPTERS.get(unit.method)
        if adapter:
            try:
                unit.layout = adapter.layout(unit)
                unit.experimental = adapter.experimental
                unit.measurement_rois = adapter.geometry(unit)
                if unit.method == 8 and decode(unit.attributes.get("CoordinateMapJSON")).get("coordinateMapFormatVersion") == 2:
                    unit.experimental = False
                unit.rois = analysis_rois(unit) if unit.measurement_rois else []
                unit.error = None
                if unit.experimental:
                    unit.warnings.append("Experimental scan adapter for this coordinate-map version; representative validation is still required.")
                if unit.layout.axis == "T" and not unit.interval_s:
                    unit.warnings.append("No valid TStepInMs: timed trace export is unavailable.")
            except (ValueError, KeyError, IndexError, TypeError) as exc:
                unit.error = f"{unit.path} ({unit.mode}, {unit.channels[0].shape if unit.channels else 'no data'}): {exc}"
        if any(not c.conversion_supported for c in unit.channels):
            unit.warnings.append("An unsupported channel conversion was found; converted export for that channel is disabled.")
    check_cancel(cancel)
    return unit


def iter_chunks(unit: MeasurementUnit, channel: ChannelInfo, cancel: Event | None = None,
                start: int = 0, stop: int | None = None, budget: int = 16*1024*1024, converted: bool = True) -> Iterator[tuple[int, np.ndarray]]:
    if unit.error or not unit.layout:
        raise UnsupportedLayoutError(unit.error or "No logical layout")
    if converted and not channel.conversion_supported:
        raise UnsupportedLayoutError(f"Unknown conversion for {channel.name}")
    layout = unit.layout
    stop = layout.samples if stop is None else min(stop, layout.samples)
    chunk_size = max(1, min(4096, budget // (layout.height*layout.width*8)))
    with h5py.File(unit.file, "r") as file:
        ds = file[unit.path][channel.key]
        for first in range(start, stop, chunk_size):
            check_cancel(cancel)
            selection = [slice(None)]*3
            selection[layout.sample_axis] = slice(first, min(stop, first+chunk_size))
            raw = np.moveaxis(ds[tuple(selection)], layout.sample_axis, 0)
            if converted:
                raw = raw.astype(np.float64)
                raw *= channel.scale
                raw += channel.offset
            yield first, raw


def mean_traces(chunk: np.ndarray, rois: list[RoiInfo]) -> np.ndarray:
    result = []
    for roi in rois:
        y0, y1, x0, x1 = roi.bounds
        pixels = chunk[:, y0:y1, x0:x1]
        result.append(pixels[:, roi.mask].mean(axis=1) if roi.mask is not None else pixels.mean(axis=(1, 2)))
    return np.stack(result, axis=1)


def traces(unit: MeasurementUnit, channels: tuple[str, ...], cancel: Event | None = None,
           start: int = 0, stop: int | None = None) -> tuple[np.ndarray, dict[str, np.ndarray]]:
    if not unit.trace_capable:
        raise UnsupportedLayoutError(unit.error or "No temporal ROI data with a known sampling interval.")
    stop = unit.layout.samples if stop is None else min(stop, unit.layout.samples)
    output = {}
    for channel in unit.channels:
        if channel.name not in channels:
            continue
        values = np.empty((stop-start, len(unit.rois)), float)
        for first, chunk in iter_chunks(unit, channel, cancel, start, stop):
            values[first-start:first-start+len(chunk)] = mean_traces(chunk, unit.rois)
        output[channel.name] = values
    t = float(unit.attributes.get("T0InMs", 0))/1000 + np.arange(start, stop)*unit.interval_s
    return t, output


def read_image(unit: MeasurementUnit, names: tuple[str, ...], frame: int = 0,
               reference: bool = True, cancel: Event | None = None, converted: bool = True) -> dict[str, np.ndarray]:
    result = {}
    path = unit.reference_path if reference and unit.reference_path else unit.path
    with h5py.File(unit.file, "r") as file:
        group = file[path]
        for c in channel_info(group):
            check_cancel(cancel)
            if c.name not in names or (converted and not c.conversion_supported):
                continue
            ds = group[c.key]
            if ds.ndim != 3:
                continue
            axis = 1 if path == unit.path and unit.method == 6 else 0
            sl = [slice(None)]*3
            sl[axis] = max(0, min(frame, ds.shape[axis]-1))
            pixels = ds[tuple(sl)]
            result[c.name] = pixels.astype(float)*c.scale+c.offset if converted else pixels
    return result
