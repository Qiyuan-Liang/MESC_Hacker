from __future__ import annotations

from pathlib import Path
import csv
import io



from .models import Project


CSV_COLUMNS = [
    "cell_id",
    "label",
    "group_id",
    "group_name",
    "x_px",
    "y_px",
    "z_index",
    "channel_context",
    "notes",
    "source",
    "mask_id",
    "confidence",
    "physical_x",
    "physical_y",
    "physical_z",
]
def anchor_column(i,axis,units):
    return f'anchor_{i}_z_plane' if axis=='z' and units=='px' else f'anchor_{i}_{axis}_{units}'


CSV_COLUMNS += ['roi_kind','z_position']+[anchor_column(i,axis,units) for units in ('px','um') for i in (1,2) for axis in ('x','y','z')]


class CoordinateRows:
    """The editor needs only CSV serialization; avoid an otherwise unused pandas runtime."""
    def __init__(self, rows):
        self.rows = rows

    def to_csv(self, path=None, index=False):
        stream = io.StringIO(newline='')
        writer = csv.DictWriter(stream, fieldnames=CSV_COLUMNS)
        writer.writeheader(); writer.writerows(self.rows)
        text = stream.getvalue()
        if path is None:return text
        Path(path).write_text(text, encoding='utf-8', newline='')


def project_to_dataframe(project: Project, export_enabled_only: bool = True, group_ids: set[str] | None = None):
    from ..storage import synchronize
    synchronize(project)
    groups = {group.group_id: group for group in project.groups}
    rows = []
    for cell in project.cells:
        group = groups.get(cell.group_id)
        if group_ids is not None and cell.group_id not in group_ids:
            continue
        if export_enabled_only and group and not group.export_enabled:
            continue
        rows.append(
            {
                "cell_id": cell.cell_id,
                "label": cell.label,
                "group_id": cell.group_id,
                "group_name": group.name if group else "",
                "x_px": round(cell.x_px, 3),
                "y_px": round(cell.y_px, 3),
                "z_index": cell.z_index,
                "channel_context": cell.channel_context,
                "notes": cell.notes,
                "source": cell.source,
                "mask_id": cell.mask_id,
                "confidence": cell.confidence,
                "physical_x": cell.physical_x,
                "physical_y": cell.physical_y,
                "physical_z": cell.physical_z,
            }
        )
        rows[-1]['roi_kind']=cell.roi_kind
        rows[-1]['z_position']=cell.z_position if cell.z_position is not None else float(cell.z_index)
        for units,anchors in (('px',cell.anchors),('um',cell.anchors_um)):
            for i in (1,2):
                for j,axis in enumerate(('x','y','z')):
                    rows[-1][anchor_column(i,axis,units)]=anchors[i-1][j] if anchors is not None else None
    return CoordinateRows(rows)


def export_csv(project: Project, path: str | Path, export_enabled_only: bool = True, group_ids: set[str] | None = None) -> None:
    project_to_dataframe(project, export_enabled_only=export_enabled_only, group_ids=group_ids).to_csv(path, index=False)
