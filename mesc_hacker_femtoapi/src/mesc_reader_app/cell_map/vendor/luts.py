from __future__ import annotations

import numpy as np


LUTS: dict[str, tuple[int, int, int]] = {
    "Green": (0, 255, 0),
    "Red": (255, 0, 0),
    "Blue": (0, 128, 255),
    "Gray": (255, 255, 255),
    "Magenta": (255, 0, 255),
    "Cyan": (0, 255, 255),
    "Yellow": (255, 255, 0),
}


def hex_to_rgb(color: str) -> tuple[int, int, int]:
    value = color.strip().lstrip("#")
    if len(value) != 6:
        return (255, 255, 255)
    try:
        return tuple(int(value[i : i + 2], 16) for i in (0, 2, 4))  # type: ignore[return-value]
    except ValueError:
        return (255, 255, 255)


def rgb_to_hex(rgb: tuple[int, int, int]) -> str:
    return f"#{rgb[0]:02x}{rgb[1]:02x}{rgb[2]:02x}"


def normalize_plane(plane: np.ndarray, low: float, high: float) -> np.ndarray:
    if high <= low:
        high = low + 1.0
    scaled = (plane.astype(np.float32) - float(low)) / (float(high) - float(low))
    return np.clip(scaled, 0.0, 1.0)


def composite_rgb(
    planes: list[np.ndarray],
    channel_colors: list[tuple[int, int, int]],
    levels: list[tuple[float, float]],
    opacities: list[float],
    visible: list[bool],
) -> np.ndarray:
    if not planes:
        return np.zeros((1, 1, 3), dtype=np.uint8)
    height, width = planes[0].shape
    rgb = np.zeros((height, width, 3), dtype=np.float32)
    for plane, color, level, opacity, is_visible in zip(planes, channel_colors, levels, opacities, visible, strict=False):
        if not is_visible:
            continue
        norm = normalize_plane(plane, level[0], level[1])
        color_arr = np.array(color, dtype=np.float32) / 255.0
        rgb += norm[..., None] * color_arr[None, None, :] * float(opacity)
    return (np.clip(rgb, 0.0, 1.0) * 255).astype(np.uint8)
