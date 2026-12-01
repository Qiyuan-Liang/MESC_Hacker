# Mandatory: Do not modify ANY existing MES program, code, or installation file.
from __future__ import annotations

import csv
import json
import re
import shutil
import tempfile
import struct
import zlib
from pathlib import Path
from threading import Event
from typing import Callable

import numpy as np
import tifffile

from .models import CancelledError, ExportRequest, ExportResult, MeasurementUnit, UnsupportedLayoutError, recording_start_time
from .reader import check_cancel, iter_chunks, load_unit, mean_traces, project, read_image


def safe_name(name: str) -> str:
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name.strip())
    name = re.sub(r"\s+", " ", name).rstrip(". ")[:120].rstrip(". ")
    if not name:
        name = "recording"
    if name.split(".")[0].upper() in {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)), *(f"LPT{i}" for i in range(1, 10))}:
        name = "_" + name
    return name


def available_name(unit: MeasurementUnit, directory: Path, used: set[str]) -> str:
    base = safe_name(unit.comment or f"MSession_{unit.session}_MUnit_{unit.unit}")
    existing = {p.name.casefold() for p in directory.iterdir()}
    if (directory/'references').is_dir():
        existing.update(p.name.casefold() for p in (directory/'references').iterdir())
    suffixes = [".csv", "_time_offsets.csv", "_coordinates.csv", "_reference.ome.tiff",
                "_reference.png", "_reference_ROI_overlay.png", "_raw.ome.tiff", "_metadata.json"]
    candidate = base
    number = 1
    while candidate.casefold() in used or any((candidate+s).casefold() in existing for s in suffixes):
        tag = f"_S{unit.session}_U{unit.unit}"
        candidate = base + tag + (f"_{number}" if number > 1 else "")
        number += 1
    used.add(candidate.casefold())
    return candidate


def export_traces(unit: MeasurementUnit, names: tuple[str, ...], path: Path,
                  cancel: Event | None = None) -> None:
    if not unit.trace_capable:
        raise UnsupportedLayoutError("ROI traces require a supported temporal scan, ROIs, and sampling interval.")
    channels = [c for c in unit.channels if c.name in names]
    if not channels:
        raise UnsupportedLayoutError("None of the selected channels are recorded.")
    generators = [iter_chunks(unit, c, cancel) for c in channels]
    try:
        with path.open("w", newline="", encoding="utf-8") as stream:
            stream.write(",".join(["t(ms)"] + [f"ROI{r.number}_{c.name}" for c in channels for r in unit.rois])+"\n")
            for pieces in zip(*generators, strict=True):
                check_cancel(cancel)
                first, pixels = pieces[0]
                times = float(unit.attributes.get("T0InMs", 0)) + np.arange(first, first+len(pixels))*(unit.interval_s*1000)
                values = np.column_stack([times]+[mean_traces(chunk, unit.rois) for _, chunk in pieces])
                np.savetxt(stream, values, delimiter=",", fmt=["%.6f"] + ["%.4f"]*(values.shape[1]-1))
    finally:
        for gen in generators:
            gen.close()


def export_line_time_offsets(unit: MeasurementUnit, path: Path) -> None:
    """Write constant within-cycle ROI timing offsets without reshaping traces.

    MES stores one time value for each completed packed line. The individual ROIs
    are acquired sequentially inside that interval. Coordinate metadata contains
    their packed order but not every AO dead/transition interval, so the offset is
    the ROI's acquisition-center fraction of TStepInMs.
    """
    if unit.method != 6 or not unit.layout or not unit.interval_s or not unit.rois:
        return
    step_ms = unit.interval_s * 1000
    width = unit.layout.width
    with path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream)
        writer.writerow(["ROI", "Packed_pixel_start", "Packed_pixel_stop_exclusive",
                         "Packed_center_fraction", "Offset_ms"])
        for roi in unit.rois:
            _, _, x0, x1 = roi.bounds
            if roi.mask is not None:
                positions = np.nonzero(roi.mask)[1] + x0
            else:
                positions = np.arange(x0, x1)
            center = float(np.mean(positions + .5))
            fraction = center / width
            offset = fraction * step_ms
            writer.writerow([roi.number, int(positions.min()), int(positions.max()+1),
                             f"{fraction:.9f}", f"{offset:.9f}"])


def spatial_metadata(unit: MeasurementUnit) -> dict:
    meta = {"Channel": {"Name": []}}
    if unit.viewport:
        meta.update(PhysicalSizeX=unit.viewport.width_um/unit.viewport.width_px,
                    PhysicalSizeXUnit="µm", PhysicalSizeY=unit.viewport.height_um/unit.viewport.height_px,
                    PhysicalSizeYUnit="µm")
    return meta


def recording_summary(unit):
    result = dict(recording=unit.path, recording_start=recording_start_time(unit.attributes), comment=unit.comment, scan_mode=unit.mode,
        channels=[c.name for c in unit.channels], measurement_rois=len(unit.measurement_rois),
        trace_rois=len(unit.rois), source=str(unit.source_file or unit.file),
        conversions={c.name:dict(scale=c.scale,offset=c.offset,stored_dtype=c.dtype) for c in unit.channels})
    if unit.layout:
        result.update(samples=unit.layout.samples,axis=unit.layout.axis,width_px=unit.layout.width,height_px=unit.layout.height)
        if unit.interval_s:
            result.update(sampling_interval_s=unit.interval_s,rate_hz=1/unit.interval_s,duration_s=unit.layout.samples*unit.interval_s)
    if unit.viewport:
        result.update(pixel_size_um=[unit.viewport.width_um/unit.viewport.width_px,unit.viewport.height_um/unit.viewport.height_px],
                      fov_um=[unit.viewport.width_um,unit.viewport.height_um])
    if unit.method==2 and unit.layout and unit.layout.samples>1:
        result['z_step_um']=abs(float(unit.attributes.get('MaxZ',0))-float(unit.attributes.get('MinZ',0)))/(unit.layout.samples-1)
    result['labeling_origin_um']=unit.origin.tolist()
    result['reference_path']=unit.reference_path
    result['motion_correction']=unit.metadata.get('recording',{}).get('attributes',{}).get('AOSettingsJSON',{}).get('isMotionCorrectionEnabled','Unknown') if isinstance(unit.metadata.get('recording',{}).get('attributes',{}).get('AOSettingsJSON',{}),dict) else 'Unknown'
    result['rois']=[dict(number=int(r.number),pixels=int(r.pixel_count),pixel_size_um=list(map(float,r.pixel_size)),bounds=list(map(int,r.bounds)),source=r.source,center_um=r.center.tolist(),center_relative_um=(r.center-unit.origin).tolist()) for r in unit.rois]
    result['intensities'] = 'Original stored values and dtype for full-frame TIFF; MES-converted values for traces and special-scan TIFF.'
    result['image_orientation'] = dict(origin='top-left',reference_and_full_frame='Matches preview display',
        flip_stored_x=bool(unit.viewport and unit.viewport.invert_x),
        flip_stored_y=not bool(unit.viewport and unit.viewport.invert_y),
        special_scan_raw='Unchanged packed pixel arrangement',fov_coordinates='Continuous pixel-edge coordinates; absolute XYZ unchanged')
    return result


def display_pixels(unit, pixels):
    """Bake the preview's view inversion into top-left-origin raster rows.

    Qt's default Y axis points up; TIFF/PNG row indices point down. This
    changes only spatial order, never sample/depth order or intensity.
    """
    view = unit.viewport
    if not (view and view.invert_y):
        pixels = np.flip(pixels, axis=-2)
    if view and view.invert_x:
        pixels = np.flip(pixels, axis=-1)
    return pixels


def _png_bytes(rgb: np.ndarray, description: str) -> bytes:
    def block(kind, data):
        return struct.pack(">I", len(data))+kind+data+struct.pack(">I", zlib.crc32(kind+data) & 0xffffffff)
    raw = b"".join(b"\0"+row.tobytes() for row in rgb)
    return (b"\x89PNG\r\n\x1a\n" + block(b"IHDR", struct.pack(">IIBBBBB", rgb.shape[1], rgb.shape[0], 8, 2, 0, 0, 0))
            + block(b"tEXt", b"Description\0"+description.encode("latin-1", "replace"))
            + block(b"IDAT", zlib.compress(raw)) + block(b"IEND", b""))


def _display_xy(unit: MeasurementUnit, xyz) -> np.ndarray:
    xy = project(unit.viewport, xyz)
    if unit.viewport.invert_x:
        xy[:, 0] = unit.viewport.width_px-xy[:, 0]
    if not unit.viewport.invert_y:
        xy[:, 1] = unit.viewport.height_px-xy[:, 1]
    return xy


def _paint_points(rgb, xy, color, radius=1, alpha=1.0):
    h, w = rgb.shape[:2]
    for x, y in np.rint(xy).astype(int):
        for yy in range(max(0, y-radius), min(h, y+radius+1)):
            for xx in range(max(0, x-radius), min(w, x+radius+1)):
                rgb[yy, xx] = np.rint((1-alpha)*rgb[yy, xx]+alpha*np.asarray(color)).astype(np.uint8)


def _paint_line(rgb, xy, color, width=2):
    for a, b in zip(xy[:-1], xy[1:]):
        count = max(2, int(np.ceil(np.max(np.abs(b-a))))+1)
        _paint_points(rgb, np.linspace(a, b, count), color, max(0, width//2), 1.0)


_DIGITS = {c: rows for c, rows in {
    "0":("111","101","101","101","111"), "1":("010","110","010","010","111"),
    "2":("111","001","111","100","111"), "3":("111","001","111","001","111"),
    "4":("101","101","111","001","001"), "5":("111","100","111","001","111"),
    "6":("111","100","111","101","111"), "7":("111","001","010","010","010"),
    "8":("111","101","111","101","111"), "9":("111","101","111","001","111")}.items()}


def _paint_label(rgb, xy, text):
    x, y = np.rint(xy).astype(int); text = str(text)
    scale = 2; width = len(text)*8-2; height = 12
    left = x-width//2; top = y-height-3
    h, w = rgb.shape[:2]
    x0, x1, y0, y1 = max(0,left-2), min(w,left+width+2), max(0,top-2), min(h,top+height+2)
    rgb[y0:y1, x0:x1] = np.rint(rgb[y0:y1, x0:x1]*.35).astype(np.uint8)
    for ci, char in enumerate(text):
        for yy,row in enumerate(_DIGITS.get(char, ())):
            for xx,on in enumerate(row):
                if on == "1":
                    px, py = left+ci*8+xx*scale, top+yy*scale
                    rgb[max(0,py):min(h,py+scale),max(0,px):min(w,px+scale)] = 255


def _add_roi_overlay(unit: MeasurementUnit, rgb: np.ndarray) -> np.ndarray:
    rgb = rgb.copy()
    if not unit.viewport:
        return rgb
    for roi in unit.measurement_rois:
        xy = _display_xy(unit, roi.outline)
        if unit.method != 6:
            xy = np.vstack([xy, xy[0]])
        _paint_line(rgb, xy, (125, 200, 255), 2)
    for roi in unit.rois:
        if roi.mask is not None:
            xy = _display_xy(unit, roi.coordinates[roi.mask])
            _paint_points(rgb, xy[::max(1, len(xy)//500)], (255, 224, 114), 1,
                          .6 if unit.method != 6 else .9)
        _paint_label(rgb, _display_xy(unit, roi.center[None])[0], roi.number)
    return rgb


def export_reference(unit: MeasurementUnit, names: tuple[str, ...], path: Path, cancel=None, roi_overlay=False):
    if unit.method not in (1, 2) and not unit.reference_path:
        raise UnsupportedLayoutError("This special scan has no linked reference image.")
    preserve = unit.method in (1,2) and path.suffix != '.png'
    images = read_image(unit, names, cancel=cancel, converted=not preserve)
    if not images:
        raise UnsupportedLayoutError("Selected reference channels are unavailable.")
    images = {name: display_pixels(unit, data) for name, data in images.items()}
    if path.suffix == ".png":
        shape = next(iter(images.values())).shape
        rgb = np.zeros((*shape, 3), dtype=np.uint8)
        for name, data in images.items():
            lo, hi = np.nanpercentile(data, [1, 99.5])
            scaled = np.nan_to_num(np.clip((data-lo)/max(hi-lo, 1e-9), 0, 1))
            rgb[:, :, 1 if name == "UG" else 0] = (scaled*255).astype(np.uint8)
        description = "MES-converted intensities; 1-99.5 percentile display stretch per channel; UG green, UR red; preview orientation, top-left origin"
        path.write_bytes(_png_bytes(_add_roi_overlay(unit, rgb) if roi_overlay else rgb,
                                    description + ("; ROI overlay: measurement blue, analysis yellow, numbered trace ROIs" if roi_overlay else "")))
        return
    meta = spatial_metadata(unit)
    meta.update(axes="CYX", Channel={"Name": list(images)})
    meta.update(Name=unit.title,Description=json.dumps(recording_summary(unit),ensure_ascii=False))
    if preserve and len({im.dtype.str for im in images.values()}) != 1:
        raise UnsupportedLayoutError('Different channel bit depths; export channels separately.')
    pixels=np.stack(list(images.values()))
    if not preserve:
        pixels=pixels.astype(np.float32)
    resolution=(10000/meta['PhysicalSizeX'],10000/meta['PhysicalSizeY']) if 'PhysicalSizeX' in meta else None
    tifffile.imwrite(path, pixels, ome=True, photometric="minisblack", metadata=meta,
                     resolution=resolution,resolutionunit='CENTIMETER' if resolution else None)


def export_coordinates(unit: MeasurementUnit, path: Path):
    if not unit.rois or not unit.viewport:
        raise UnsupportedLayoutError("ROI coordinates require interpreted ROIs and a reference viewport.")
    with path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream)
        writer.writerow(["ROI", "Label", "Type", "Center_FOV_px_X", "Center_FOV_px_Y", "Center_um_X", "Center_um_Y", "Center_um_Z"])
        for r in unit.rois:
            xyz = r.center
            xy = project(unit.viewport, xyz)[0]
            # Continuous pixel-edge coordinates, matching the exported FOV.
            if unit.viewport.invert_x:
                xy[0] = unit.viewport.width_px-xy[0]
            if not unit.viewport.invert_y:
                xy[1] = unit.viewport.height_px-xy[1]
            writer.writerow([f"ROI{r.number}", r.label, r.kind, *[f"{x:.6f}" for x in xy], *[f"{x:.6f}" for x in xyz]])


def export_raw(unit: MeasurementUnit, names: tuple[str, ...], path: Path, cancel=None):
    channels = [c for c in unit.channels if c.name in names]
    if unit.error or not unit.layout or not channels:
        raise UnsupportedLayoutError(unit.error or "No supported image data for the selected channels.")
    layout = unit.layout
    shape = (len(channels), layout.samples, layout.height, layout.width)
    metadata = {"axes": f"C{layout.axis}YX", "Channel": {"Name": [c.name for c in channels]}}
    metadata.update(Name=unit.title,Description=json.dumps(recording_summary(unit),ensure_ascii=False))
    preserve = unit.method in (1, 2)
    dtype = np.dtype(channels[0].dtype) if preserve else np.dtype('float32')
    if preserve and any(np.dtype(c.dtype) != dtype for c in channels):
        raise UnsupportedLayoutError("Selected channels have different stored dtypes; export them separately to preserve bit depth.")
    if unit.method in (1, 2):
        metadata.update({k: v for k, v in spatial_metadata(unit).items() if k != "Channel"})
    elif unit.measurement_rois:
        x, y = unit.measurement_rois[0].pixel_size
        metadata.update(PhysicalSizeX=x, PhysicalSizeY=y, PhysicalSizeXUnit="µm", PhysicalSizeYUnit="µm")
    if layout.axis == "T" and unit.interval_s:
        metadata["TimeIncrement"] = unit.interval_s
        metadata["TimeIncrementUnit"] = "s"
    if unit.method == 2 and layout.samples > 1 and "MaxZ" in unit.attributes and "MinZ" in unit.attributes:
        step = abs(float(unit.attributes["MaxZ"])-float(unit.attributes["MinZ"]))/(layout.samples-1)
        if step:
            metadata.update(PhysicalSizeZ=step, PhysicalSizeZUnit="µm")

    def pages():
        for c in channels:
            for _, chunk in iter_chunks(unit, c, cancel, converted=not preserve):
                for plane in chunk:
                    check_cancel(cancel)
                    yield (display_pixels(unit, plane) if preserve else plane).astype(dtype,copy=False)

    resolution = None
    if 'PhysicalSizeX' in metadata:
        resolution = (10000/metadata['PhysicalSizeX'],10000/metadata['PhysicalSizeY'])
    with tifffile.TiffWriter(path, ome=True, bigtiff=np.prod(shape)*dtype.itemsize > 3_500_000_000) as writer:
        writer.write(pages(), shape=shape, dtype=dtype, photometric="minisblack", metadata=metadata,
                     resolution=resolution,resolutionunit='CENTIMETER' if resolution else None)


def export_batch(request: ExportRequest, cancel: Event | None = None,
                 progress: Callable[[int, str], None] | None = None) -> ExportResult:
    result = ExportResult()
    request.directory.mkdir(parents=True, exist_ok=True)
    used = set()
    try:
        for i, candidate in enumerate(request.units):
            check_cancel(cancel)
            if progress:
                progress(int(100*i/max(1, len(request.units))), f"Exporting {candidate.title}")
            try:
                unit = load_unit(candidate, cancel)
                name = available_name(unit, request.directory, used)
                with tempfile.TemporaryDirectory(prefix=".mesc-export-", dir=request.directory) as tmp:
                    stage = Path(tmp)
                    products = []
                    jobs = [("traces", request.traces), ("coordinates", ("shared",) if request.coordinates else ())]
                    jobs += [(fmt, request.spatial) for fmt in request.reference_formats]
                    if request.roi_overlay and "png" in request.reference_formats:
                        jobs += [("png_overlay", request.spatial)]
                    jobs += [("raw", request.raw)]
                    jobs += [("metadata", ("shared",) if request.metadata else ())]
                    for kind, names in jobs:
                        if not names:
                            continue
                        check_cancel(cancel)
                        try:
                            if kind == "traces":
                                export_traces(unit, names, stage/f"{name}.csv", cancel)
                                if unit.method == 6:
                                    export_line_time_offsets(unit, stage/f"{name}_time_offsets.csv")
                                products.append("traces")
                            elif kind == "coordinates":
                                export_coordinates(unit, stage/f"{name}_coordinates.csv")
                                products.append(kind)
                            elif kind in ("png", "png_overlay", "tiff"):
                                suffix = "_ROI_overlay.png" if kind == "png_overlay" else (".png" if kind == "png" else ".ome.tiff")
                                export_reference(unit, names, stage/f"{name}_reference{suffix}", cancel,
                                                 roi_overlay=kind == "png_overlay")
                                products.append(kind)
                            elif kind == "raw":
                                export_raw(unit, names, stage/f"{name}_raw.ome.tiff", cancel)
                                products.append("raw")
                            elif kind == "metadata":
                                report=dict(summary=recording_summary(unit),metadata=unit.metadata,warnings=unit.warnings,
                                    rois=[dict(number=r.number,label=r.label,source=r.source,pixels=r.pixel_count,center_um=r.center.tolist()) for r in unit.rois])
                                (stage/f"{name}_metadata.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
                                products.append(kind)
                            else:
                                raise UnsupportedLayoutError(f"Unknown reference format: {kind}")
                        except UnsupportedLayoutError as exc:
                            # Remove incomplete products of this category only.
                            suffixes = {"traces": [".csv", "_time_offsets.csv"], "coordinates": ["_coordinates.csv"],
                                        "png": ["_reference.png"], "png_overlay": ["_reference_ROI_overlay.png"],
                                        "tiff": ["_reference.ome.tiff"], "raw": ["_raw.ome.tiff"]}.get(kind, [])
                            for suffix in suffixes:
                                (stage/f"{name}{suffix}").unlink(missing_ok=True)
                            result.messages.append(f"{unit.title} / {kind}: skipped — {exc}")
                    if products:
                        check_cancel(cancel)
                        # Exclusive creation prevents overwrites even if another export races us.
                        published = []
                        try:
                            for file in stage.iterdir():
                                is_reference = file.name.endswith(('_reference.png','_reference_ROI_overlay.png','_reference.ome.tiff','_metadata.json'))
                                folder = request.directory/'references' if is_reference else request.directory
                                folder.mkdir(exist_ok=True)
                                target = folder/file.name
                                with target.open("xb") as dest:
                                    published.append(target)
                                    with file.open("rb") as source:
                                        shutil.copyfileobj(source, dest, 1024*1024)
                                check_cancel(cancel)
                        except BaseException:
                            for target in published:
                                target.unlink(missing_ok=True)
                            raise
                        result.files.extend(published)
                    result.messages.extend(f"{unit.title}: {w}" for w in unit.warnings)
            except CancelledError:
                raise
            except Exception as exc:
                result.messages.append(f"{candidate.title}: failed — {exc}")
    except CancelledError:
        result.cancelled = True
    if progress:
        progress(100, "Export cancelled" if result.cancelled else "Export complete")
    return result
