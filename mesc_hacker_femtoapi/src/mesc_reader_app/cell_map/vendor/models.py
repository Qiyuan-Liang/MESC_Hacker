from __future__ import annotations

from dataclasses import asdict, dataclass, field
from pathlib import Path
from uuid import uuid4
import json


def new_id(prefix: str) -> str:
    return f"{prefix}_{uuid4().hex[:8]}"


@dataclass
class CellRegistration:
    cell_id: str
    x_px: float
    y_px: float
    z_index: int
    group_id: str
    label: str = ""
    channel_context: int | None = None
    notes: str = ""
    mask_id: str | None = None
    confidence: float | None = None
    source: str = "manual"
    physical_x: float | None = None
    physical_y: float | None = None
    physical_z: float | None = None
    z_position: float | None = None
    source_geometry: dict | None = None
    roi_kind: str = "point"
    anchors: list[list[float]] | None = None
    anchors_um: list[list[float]] | None = None


@dataclass
class CellGroup:
    group_id: str
    name: str
    color: str = "#ffd400"
    marker_size: int = 11
    line_width: float = 5.0
    opacity: float = 1.0
    visible: bool = True
    export_enabled: bool = True


@dataclass
class Project:
    image_path: str = ""
    image_metadata: dict = field(default_factory=dict)
    groups: list[CellGroup] = field(default_factory=list)
    cells: list[CellRegistration] = field(default_factory=list)
    mes_export: dict = field(default_factory=dict)

    @classmethod
    def new(cls, image_path: str = "", image_metadata: dict | None = None) -> Project:
        return cls(
            image_path=image_path,
            image_metadata=image_metadata or {},
            groups=[
                CellGroup(group_id="group_good", name="Good", color="#ffd400"),
                CellGroup(group_id="group_bad", name="Bad", color="#2f80ed"),
                CellGroup(group_id="group_best", name="Best", color="#ff0000"),
            ],
        )

    @property
    def visible_groups(self) -> set[str]:
        return {group.group_id for group in self.groups if group.visible}

    def group_by_id(self, group_id: str) -> CellGroup | None:
        return next((group for group in self.groups if group.group_id == group_id), None)

    def add_group(self, name: str = "New group", color: str = "#2f80ed") -> CellGroup:
        group = CellGroup(group_id=new_id("group"), name=name, color=color)
        self.groups.append(group)
        return group

    def remove_group(self, group_id: str) -> None:
        fallback = next((group.group_id for group in self.groups if group.group_id != group_id), None)
        self.groups = [group for group in self.groups if group.group_id != group_id]
        for cell in self.cells:
            if cell.group_id == group_id and fallback is not None:
                cell.group_id = fallback

    def add_cell(self, x_px: float, y_px: float, z_index: int, group_id: str, channel_context: int | None) -> CellRegistration:
        cell = CellRegistration(
            cell_id=new_id("cell"),
            x_px=float(x_px),
            y_px=float(y_px),
            z_index=int(z_index),
            group_id=group_id,
            channel_context=channel_context,
        )
        self.cells.append(cell)
        return cell

    def remove_cells(self, cell_ids: set[str]) -> None:
        self.cells = [cell for cell in self.cells if cell.cell_id not in cell_ids]

    def to_dict(self) -> dict:
        return {
            "version": 1,
            "image_path": self.image_path,
            "image_metadata": self.image_metadata,
            "groups": [asdict(group) for group in self.groups],
            "cells": [cell_dict(cell) for cell in self.cells],
            "mes_export": self.mes_export,
        }

    @classmethod
    def from_dict(cls, data: dict) -> Project:
        groups_data = data.get("groups")
        return cls(
            image_path=data.get("image_path", ""),
            image_metadata=data.get("image_metadata", {}),
            groups=cls.new().groups if groups_data is None else [CellGroup(**group) for group in groups_data],
            cells=[CellRegistration(**cell) for cell in data.get("cells", [])],
            mes_export=data.get("mes_export", {}),
        )

    def save(self, path: str | Path) -> None:
        Path(path).write_text(json.dumps(self.to_dict(), indent=2), encoding="utf-8")

    @classmethod
    def load(cls, path: str | Path) -> Project:
        return cls.from_dict(json.loads(Path(path).read_text(encoding="utf-8")))


def cell_dict(cell):
    data=asdict(cell)
    if cell.roi_kind=='point':
        for name in ('roi_kind','anchors','anchors_um'):data.pop(name)
    return data
