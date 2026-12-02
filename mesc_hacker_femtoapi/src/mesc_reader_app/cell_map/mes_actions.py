"""Explicit Cell Map actions, reusing the shared Match FOV and ROI transactions."""
from copy import deepcopy
from types import SimpleNamespace
import numpy as np
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import (QMessageBox,QDialog,QVBoxLayout,QFormLayout,QLabel,QComboBox,QDialogButtonBox)
from .alignment import plane_reference,chessboard_proposal,line_proposal,selection_hash,exported_cells
from ..roi_transfer import successful_match_record,roi_load_guidance


def available(window):
    owner=window.mesc_owner
    if owner is None or owner.viewer_only:
        raise ValueError('Open Cell Map from the main MESC Hacker in control mode to use Match FOV or Export to MES.')
    if window.stack is None:raise ValueError('Open a calibrated MES Z stack first.')
    match=owner.matching_dialog
    if match and (match.job or getattr(match,'releasing_owner',False) or
                  (match.live_services or {}).get('has_retained_owner',lambda:False)()):
        raise ValueError('Finish or reconcile the existing Match FOV operation first.')
    if owner.roi_load_worker or window.mes_export_busy:raise ValueError('Wait for the current MES configuration readback.')
    return owner


def match_fov(window):
    try:
        owner=available(window)
        if owner.matching_dialog and not owner.matching_dialog.close():raise ValueError('Release the existing Match FOV window first.')
        reference=plane_reference(window,int(window.z_spin.value()))
        from ..matching_window import FovMatchDialog
        plane=reference['identity']['selection']['planeIndex0']
        dialog=FovMatchDialog(reference_handle='cellmap:'+window.volume_token,
            reference_title=f'{window.project.image_path} · Cell Map plane {plane+1}',
            channel_names=reference['channels'],reference_loader=lambda:deepcopy(reference))
        dialog.reference_unit=SimpleNamespace(method=2,api_handle=None,api_unit_uuid=None)
        owner.matching_dialog=dialog;window.match_dialog=dialog
        token=window.volume_token
        def invalidate():
            window.cell_match_record=None;window.update_mes_actions()
            owner.invalidate_roi_match()
        def receive(result):
            if window.volume_token!=token:return
            try:record=successful_match_record(result)
            except (ValueError,KeyError,TypeError) as exc:
                window.statusBar().showMessage('Cell Map match cannot be reused: '+str(exc));return
            window.cell_match_record=record
            window.project.image_metadata['last_alignment']=dict(id=record['id'],matrix=record['matrix'],
                planeIndex0=plane,runDirectory=record.get('runDirectory'),matlabPid=record['finalFocus']['matlabPid'])
            window.update_mes_actions()
        dialog.roi_match_invalidated.connect(invalidate);dialog.roi_match_ready.connect(receive)
        dialog.show();dialog.raise_();dialog.activateWindow()
        if dialog.live_services:QTimer.singleShot(0,dialog.check_connections)
    except Exception as exc:QMessageBox.information(window,'Cell Map Match FOV',str(exc))


class ChessboardExportDialog(QDialog):
    def __init__(self,window,inspection):
        super().__init__(window);self.setWindowTitle('Export Cell Map cells to MES');self.proposal=None
        self.window=window;self.slot=int(inspection['selectedSlot'])
        patterns=inspection['collection']['patterns']
        self.patterns=patterns
        layout=QVBoxLayout(self);self.summary=QLabel();self.summary.setWordWrap(True);layout.addWidget(self.summary)
        form=QFormLayout();self.profile=QComboBox()
        self.kind=QComboBox();self.kind.addItem('Chessboard — centers','chessboard');self.kind.addItem('Line scan — Line ROIs','line')
        self.kind.setCurrentIndex(1 if any(c.roi_kind=='line' for c in exported_cells(window)) else 0)
        form.addRow('Export as',self.kind);form.addRow('MES settings',self.profile);layout.addLayout(form)
        self.selection_note=QLabel();self.selection_note.setWordWrap(True);layout.addWidget(self.selection_note)
        note=QLabel('Replaces the selected MES pattern. Stage, focus, protocol and illumination stay unchanged. Re-match if the sample moved after matching.')
        note.setWordWrap(True);layout.addWidget(note)
        buttons=self.buttons=QDialogButtonBox(QDialogButtonBox.StandardButton.Ok|QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText('Load to MES')
        buttons.accepted.connect(self.accept);buttons.rejected.connect(self.reject);layout.addWidget(buttons)
        self.kind.currentIndexChanged.connect(self.refresh_profiles)
        self.profile.currentIndexChanged.connect(self.update_proposal);self.refresh_profiles()

    def refresh_profiles(self):
        mode=5 if self.kind.currentData()=='line' else 3
        self.profiles=[(i,p) for i,p in enumerate(self.patterns,1) if i>=2 and p.get('scanMode')==mode and p.get('keepSampleNumberPerCycle') is False]
        self.profile.blockSignals(True);self.profile.clear()
        for i,p in self.profiles:
            details=(f'pixel {p.get("pixelSize")} µm · drift {p.get("driftLength")} µm' if mode==5 else
                     f'edge {p.get("edgeSize")} µm · pixels {p.get("pixelSizeX")} × {p.get("pixelSizeY")} µm')
            self.profile.addItem(f'Pattern {i}: '+details)
        self.profile.setCurrentIndex(next((k for k,(i,p) in enumerate(self.profiles) if i==self.slot),0))
        self.profile.blockSignals(False)
        self.update_proposal()

    def update_proposal(self):
        self.proposal=None
        self.buttons.button(QDialogButtonBox.StandardButton.Ok).setEnabled(bool(self.profiles))
        if not self.profiles:
            name='Line' if self.kind.currentData()=='line' else 'Chessboard'
            self.summary.setText(f'Configure an existing fixed-pixel {name} profile in MES AO Special scan, then reopen this export.')
            self.selection_note.clear()
            return
        profile=self.profiles[self.profile.currentIndex()][1]
        method=line_proposal if self.kind.currentData()=='line' else chessboard_proposal
        try:self.proposal=method(self.window,profile,self.slot)
        except ValueError as exc:
            self.summary.setText(str(exc));self.buttons.button(QDialogButtonBox.StandardButton.Ok).setEnabled(False);return
        total=len(exported_cells(self.window));count=len(self.proposal['cellIds'])
        self.selection_note.setText((f'{total-count} Point ROI(s) excluded. Line export uses two guide anchors; MES generates the drift scan.' if self.kind.currentData()=='line'
                                    else 'All checked groups exported as centers. Line ROIs use their midpoints.'))
        delta=np.asarray(self.proposal['matchRecord']['matrix'])[:3,3]
        self.summary.setText(f'{len(self.proposal["cellIds"])} cells → MES Pattern {self.slot}\nTranslation XYZ: '+', '.join(f'{v:+.3f}' for v in delta)+' µm')

    def accept(self):
        # A second Cell Map can be edited while this review is open. Rebuild the
        # frozen selection at the explicit load click, then pin it for the worker.
        try:self.update_proposal()
        except Exception as exc:QMessageBox.warning(self,'Cannot export Cell Map',str(exc));return
        if self.proposal is None:return
        super().accept()


def export_to_mes(window):
    try:
        owner=available(window)
        if window.cell_match_record is None:raise ValueError('Run Match FOV in this Cell Map first, using a recognizable plane selected with its Z slider.')
        if owner.probe_worker and owner.workers=={owner.probe_worker}:
            owner.probe_worker.gui_callbacks.finished_callbacks.append(lambda:export_to_mes(window));return
        if owner.workers:raise ValueError('Wait for the current recording read or export to finish.')
        from roi_relocation.mes_config import MesCellMapRoiConfig
        holder={};window.mes_export_busy=True;window.update_mes_actions()
        def failed(message):
            title,steps=roi_load_guidance(message,(holder.get('proposal') or {}).get('originalPattern',{}).get('scanMode',3))
            box=QMessageBox(QMessageBox.Icon.Warning,title,steps,QMessageBox.StandardButton.Ok,window)
            box.setDetailedText(message);box.exec()
        def inspect(cancel,progress):return MesCellMapRoiConfig().inspect_templates()
        def receive(value):holder['inspection']=value
        def done():
            owner.roi_load_worker=None;window.mes_export_busy=False;window.update_mes_actions()
            if 'inspection' in holder:QTimer.singleShot(0,lambda:review(holder['inspection']))
        def review(inspection):
            try:
                dialog=ChessboardExportDialog(window,inspection)
                if dialog.exec()!=QDialog.DialogCode.Accepted:return
                proposal=dialog.proposal
                holder['proposal']=proposal
                if window.cell_match_record is None or window.cell_match_record['id']!=proposal['matchRecord']['id']:
                    raise ValueError('Cell Map match changed; review Export to MES again.')
                window.mes_export_busy=True;window.setEnabled(False)
                def work(cancel,progress):
                    if cancel.is_set() or selection_hash(window)!=proposal['cellMapSelectionHash']:
                        raise ValueError('Exported cells changed before loading; review again.')
                    if inspection['matlabPid']!=proposal['matchRecord']['finalFocus']['matlabPid']:
                        raise ValueError('MES restarted after Cell Map Match FOV. Run Match FOV again.')
                    return MesCellMapRoiConfig(proposal['destinationSlot']).apply(proposal)
                def loaded(reply):
                    message=('Previous write verified; choose Export to MES again for this selection.' if reply.get('reconciledPrevious') else
                             f'Loaded {len(proposal["cellIds"])} cells into MES Pattern {proposal["destinationSlot"]}. Check placement before scanning.')
                    window.statusBar().showMessage(message)
                def finish():
                    owner.roi_load_worker=None;window.mes_export_busy=False;window.setEnabled(True);window.update_mes_actions()
                worker=owner.start_worker(work,loaded,failed,autostart=False)
                owner.roi_load_worker=worker;worker.gui_callbacks.finished_callbacks.append(finish);owner.pool.start(worker)
            except Exception as exc:QMessageBox.warning(window,'Cannot export Cell Map',str(exc))
        worker=owner.start_worker(inspect,receive,failed,autostart=False)
        owner.roi_load_worker=worker;worker.gui_callbacks.finished_callbacks.append(done);owner.pool.start(worker)
    except Exception as exc:QMessageBox.information(window,'Export to MES',str(exc))
