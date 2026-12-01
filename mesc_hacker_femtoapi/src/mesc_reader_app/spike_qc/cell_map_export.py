"""Local QC → Cell Map transfer. No API/native reads or microscope writes."""
from copy import deepcopy
import hashlib
import json
import numpy as np
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QDialog,QVBoxLayout,QFormLayout,QLabel,QComboBox,QDialogButtonBox,QMessageBox
from ..cell_map.storage import synchronize


def open_maps(owner):
    return [w for w in getattr(owner,'cell_map_windows',[]) if w.isVisible() and w.stack is not None]


def add_rois(target, recording, indices, group_id, *, use_alignment=True):
    """Validate the complete batch first. Keep exact Z between display planes."""
    project=target.project
    if project.group_by_id(group_id) is None:raise ValueError('The selected Cell Map group no longer exists')
    metadata=project.image_metadata
    if 'pixel_to_absolute_um' not in metadata:
        raise ValueError('This TIFF Cell Map has no absolute MES coordinate frame. Choose a Cell Map opened from a MES Z stack; no alignment is guessed.')
    inverse=np.linalg.inv(np.asarray(metadata['pixel_to_absolute_um'],float))
    if not recording.roi_geometry or len(recording.roi_geometry)!=len(recording.names):
        raise ValueError('Recorded ROI geometry is unavailable. Analyze a MES recording before exporting; CSV traces alone have no spatial frame.')
    if not indices or any(not 0<=i<len(recording.names) for i in indices):
        raise ValueError('Select one or more ROI rows before exporting')
    batch=[]
    for index in indices:
        geometry=deepcopy(recording.roi_geometry[index]);world=np.asarray(geometry['center_um'],float)
        from ..cell_map.alignment import current_to_volume
        mapped=current_to_volume(target,world) if use_alignment else world
        local=(inverse@np.r_[mapped,1])[:3]
        if not np.isfinite(local).all() or not (0<=local[0]<target.stack.size_x and 0<=local[1]<target.stack.size_y and -1e-6<=local[2]<=target.stack.size_z-1+1e-6):
            raise ValueError(f'{recording.names[index]} lies outside this Cell Map volume after coordinate conversion. Run Match FOV in this Cell Map using the corresponding plane, then export again; no ROI was added.')
        geometry['source_id']=recording.source_id
        key=json.dumps(dict(source=recording.source_id,number=geometry['number'],center=geometry['center_um'],outline=geometry['outline_um']),sort_keys=True)
        geometry['import_key']=hashlib.sha256(key.encode()).hexdigest()
        batch.append((index,local,geometry))
    target.record_undo('Export QC ROIs')
    for index,local,geometry in batch:
        cell=next((c for c in project.cells if (c.source_geometry or {}).get('import_key')==geometry['import_key']),None)
        if cell is None:
            cell=project.add_cell(local[0],local[1],int(round(local[2])),group_id,None)
            cell.z_position=float(np.clip(local[2],0,target.stack.size_z-1))
        cell.group_id=group_id
        cell.source_geometry=geometry;cell.source='Spike QC';cell.label=recording.names[index]
    synchronize(project);target.refresh_all()
    return len(batch)


class ExportROIDialog(QDialog):
    def __init__(self,qc):
        super().__init__(qc);self.qc=qc;self.setWindowTitle('Export ROI to Cell Map');self.resize(460,180)
        selected=sorted({i.row() for i in qc.table.selectionModel().selectedRows()})
        self.indices=selected or [qc.roi.currentIndex()]
        self.recording=qc.output['recording'];self.targets=[]
        layout=QVBoxLayout(self);layout.addWidget(QLabel(f'Add {len(self.indices)} selected ROI(s) using their recorded absolute coordinates.'))
        form=QFormLayout();layout.addLayout(form)
        self.maps=QComboBox();self.groups=QComboBox();form.addRow('Cell Map',self.maps);form.addRow('Group',self.groups)
        self.frame=QComboBox();self.frame.addItems(['Current matched MES coordinates','Original Cell Map coordinates'])
        form.addRow('ROI coordinate frame',self.frame)
        self.notice=QLabel('The Cell Map project will be saved. No microscope pattern is changed.');self.notice.setWordWrap(True);layout.addWidget(self.notice)
        self.buttons=QDialogButtonBox(QDialogButtonBox.StandardButton.Ok|QDialogButtonBox.StandardButton.Cancel)
        self.buttons.accepted.connect(self.export);self.buttons.rejected.connect(self.reject);layout.addWidget(self.buttons)
        self.maps.currentIndexChanged.connect(self.refresh_groups)
        self.timer=QTimer(self);self.timer.setInterval(250);self.timer.timeout.connect(self.refresh);self.timer.start()
        self.finished.connect(self.timer.stop)
        self.refresh()

    def refresh(self):
        targets=open_maps(self.qc.owner)
        labels=[str(w.project_path or w.project.image_path or 'Unsaved Cell Map') for w in targets]
        if targets!=self.targets or labels!=[self.maps.itemText(i) for i in range(self.maps.count())]:
            current=self.targets[self.maps.currentIndex()] if 0<=self.maps.currentIndex()<len(self.targets) else None
            self.maps.blockSignals(True);self.maps.clear();self.maps.addItems(labels);self.targets=targets
            self.maps.setCurrentIndex(targets.index(current) if current in targets else len(targets)-1);self.maps.blockSignals(False)
        self.refresh_groups()
        from ..cell_map.alignment import current_match
        i=self.maps.currentIndex();record=current_match(self.targets[i]) if 0<=i<len(self.targets) else None
        self.frame.setToolTip('A verified Cell Map/main-window match maps current XYZ back into the original volume.' if record else
                             'No verified match for this volume; coordinates are interpreted in the original volume frame.')
        self.buttons.button(QDialogButtonBox.StandardButton.Ok).setEnabled(bool(targets) and self.groups.count()>0)

    def refresh_groups(self,*_):
        i=self.maps.currentIndex();groups=self.targets[i].project.groups if 0<=i<len(self.targets) else []
        previous=self.groups.currentData();values=[(g.name,g.group_id) for g in groups]
        if values==[(self.groups.itemText(j),self.groups.itemData(j)) for j in range(self.groups.count())]:return
        self.groups.clear()
        for name,identity in values:self.groups.addItem(name,identity)
        selected=self.groups.findData(previous)
        if selected<0:selected=self.groups.findText('Best')
        self.groups.setCurrentIndex(max(0,selected))

    def export(self):
        self.refresh();i=self.maps.currentIndex()
        if not 0<=i<len(self.targets):return
        target=self.targets[i];old_project=deepcopy(target.project);old_undo=deepcopy(target.undo_stack)
        old_path=target.project_path;old_saved=deepcopy(target._saved_project_state)
        try:
            count=add_rois(target,self.recording,self.indices,self.groups.currentData(),use_alignment=self.frame.currentIndex()==0)
            if not target.save_project():
                target.project=old_project;target.undo_stack=old_undo;target.project_path=old_path;target._saved_project_state=old_saved;target.refresh_all();return
        except Exception as exc:
            target.project=old_project;target.undo_stack=old_undo;target.project_path=old_path;target._saved_project_state=old_saved;target.refresh_all()
            QMessageBox.warning(self,'Cannot export ROI',str(exc));return
        self.qc.status.setText(f'Exported {count} ROI(s) to Cell Map / {self.groups.currentText()}')
        self.accept()
