from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import xml.etree.ElementTree as ET

import numpy as np
import tifffile


@dataclass(frozen=True)
class ChannelInfo:
    index: int
    name: str
    color: str


@dataclass(frozen=True)
class StackMetadata:
    path: str
    axes: str
    shape: tuple[int, ...]
    dtype: str
    size_x: int
    size_y: int
    size_z: int
    size_c: int
    physical_size_x: float | None = None
    physical_size_y: float | None = None
    physical_size_z: float | None = None


class ImageStackSource:
    """Lazy TIFF-backed image source with a stable C/Z/Y/X access API."""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self._tif = tifffile.TiffFile(self.path)
        if not self._tif.series:
            raise ValueError(f"No image series found in {self.path}")
        self._series = self._tif.series[0]
        self.axes = self._series.axes
        self.shape = tuple(int(v) for v in self._series.shape)
        self.dtype = np.dtype(self._series.dtype)
        self._axis_sizes = dict(zip(self.axes, self.shape, strict=False))
        if "Y" not in self._axis_sizes or "X" not in self._axis_sizes:
            raise ValueError(f"Expected image axes with X and Y, got {self.axes!r}")
        self.size_x = int(self._axis_sizes["X"])
        self.size_y = int(self._axis_sizes["Y"])
        self.size_z = int(self._axis_sizes.get("Z", 1))
        self.size_c = int(self._axis_sizes.get("C", 1))
        self.channels = self._read_channels()
        self.metadata = self._read_metadata()

    def close(self) -> None:
        self._tif.close()

    def __enter__(self) -> ImageStackSource:
        return self

    def __exit__(self, *_exc: object) -> None:
        self.close()

    def plane(self, channel: int, z_index: int) -> np.ndarray:
        if not 0 <= channel < self.size_c:
            raise IndexError(f"Channel {channel} outside 0..{self.size_c - 1}")
        if not 0 <= z_index < self.size_z:
            raise IndexError(f"Z index {z_index} outside 0..{self.size_z - 1}")

        page_index = self._page_index(channel, z_index)
        if page_index is not None and page_index < len(self._tif.pages):
            return self._tif.pages[page_index].asarray()

        data = self._series.asarray()
        selectors: list[int | slice] = []
        for axis in self.axes:
            if axis == "C":
                selectors.append(channel)
            elif axis == "Z":
                selectors.append(z_index)
            elif axis in {"Y", "X"}:
                selectors.append(slice(None))
            else:
                selectors.append(0)
        return np.asarray(data[tuple(selectors)])

    def _page_index(self, channel: int, z_index: int) -> int | None:
        non_spatial_axes = [axis for axis in self.axes if axis not in {"Y", "X"}]
        if not non_spatial_axes:
            return 0
        page_count = 1
        for axis in non_spatial_axes:
            page_count *= int(self._axis_sizes.get(axis, 1))
        if page_count != len(self._tif.pages):
            return None

        coords: list[int] = []
        sizes: list[int] = []
        for axis in non_spatial_axes:
            sizes.append(int(self._axis_sizes.get(axis, 1)))
            if axis == "C":
                coords.append(channel)
            elif axis == "Z":
                coords.append(z_index)
            else:
                coords.append(0)

        index = 0
        for coord, size in zip(coords, sizes, strict=False):
            index = index * size + coord
        return index

    def _read_metadata(self) -> StackMetadata:
        physical = self._read_physical_sizes()
        return StackMetadata(
            path=str(self.path),
            axes=self.axes,
            shape=self.shape,
            dtype=str(self.dtype),
            size_x=self.size_x,
            size_y=self.size_y,
            size_z=self.size_z,
            size_c=self.size_c,
            physical_size_x=physical.get("PhysicalSizeX"),
            physical_size_y=physical.get("PhysicalSizeY"),
            physical_size_z=physical.get("PhysicalSizeZ"),
        )

    def _read_channels(self) -> list[ChannelInfo]:
        parsed = self._parse_ome_channels()
        channels: list[ChannelInfo] = []
        for index in range(self.size_c):
            attrs = parsed[index] if index < len(parsed) else {}
            channels.append(
                ChannelInfo(
                    index=index,
                    name=attrs.get("Name") or f"Channel {index + 1}",
                    color=_ome_int_color_to_hex(attrs.get("Color")) or _default_channel_color(index),
                )
            )
        return channels

    def _parse_ome_channels(self) -> list[dict[str, str]]:
        ome = self._tif.ome_metadata
        if not ome:
            return []
        try:
            root = ET.fromstring(ome)
        except ET.ParseError:
            return []
        ns = {"ome": root.tag.split("}")[0].strip("{")} if root.tag.startswith("{") else {}
        pixels = root.find(".//ome:Pixels", ns) if ns else root.find(".//Pixels")
        if pixels is None:
            return []
        nodes = pixels.findall("ome:Channel", ns) if ns else pixels.findall("Channel")
        return [dict(node.attrib) for node in nodes]

    def _read_physical_sizes(self) -> dict[str, float]:
        ome = self._tif.ome_metadata
        if not ome:
            return {}
        try:
            root = ET.fromstring(ome)
        except ET.ParseError:
            return {}
        ns = {"ome": root.tag.split("}")[0].strip("{")} if root.tag.startswith("{") else {}
        pixels = root.find(".//ome:Pixels", ns) if ns else root.find(".//Pixels")
        if pixels is None:
            return {}
        values: dict[str, float] = {}
        for key in ("PhysicalSizeX", "PhysicalSizeY", "PhysicalSizeZ"):
            try:
                values[key] = float(pixels.attrib[key])
            except (KeyError, ValueError):
                pass
        return values


def _default_channel_color(index: int) -> str:
    colors = ["#00ff00", "#ff0000", "#0080ff", "#ffff00", "#ff00ff", "#00ffff"]
    return colors[index % len(colors)]


def _ome_int_color_to_hex(value: str | None) -> str | None:
    if value is None:
        return None
    try:
        raw = int(value)
    except ValueError:
        return None
    raw &= 0x00FFFFFF
    return f"#{raw:06x}"
