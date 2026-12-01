"""The copied MESC Hacker GUI with read-only FemtoAPI source loading.

Mandatory: Do not modify ANY existing MES program, code, or installation file.
Match FOV integrates explicit operator-run alignment through a separate scoped
controller. Manual hardware testers stay outside the main app; the data API
remains read-only apart from the existing guarded comment-edit path.
"""
from __future__ import annotations

from dataclasses import replace
from functools import partial
from pathlib import Path

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QMessageBox, QPushButton,QProgressBar,QTreeWidgetItem

from .femtoapi_source import FemtoRepository
from .femtoapi_binary.client import FemtoAPIBusy
from .api_comments import CommentConflict, save_api_comment
from . import DISPLAY_NAME
from .models import CancelledError
from .window import MainWindow


class FemtoMainWindow(MainWindow):
    def __init__(self, repository=None, *, viewer_only=False):
        self.repository = repository or FemtoRepository()
        self.viewer_only = viewer_only
        # Discovery starts on connection. A fault latches it off until an explicit
        # reconnect; metadata observations do not lock out an independent scan.
        self.background_api_hold = True
        self.auto_api_fault = None
        self.completed_auto_enabled = False
        self.femto_worker = None
        self.probe_worker = None
        self.femto_connected = False
        self.api_comment_baselines = {}
        self.matching_dialog = None
        self._waiting_match_close = None
        self.roi_match_record = None
        self.trace_load_worker=None
        self.roi_load_worker = None
        super().__init__()
        self.setWindowTitle(f"{DISPLAY_NAME} · Viewer only" if viewer_only else DISPLAY_NAME)
        self.match_fov_button = QPushButton("Match FOV")
        self.match_fov_button.setEnabled(False)
        self.match_fov_button.clicked.connect(self.match_fov)
        self.connect_femto_button = QPushButton("Connect FemtoAPI")
        self.connect_femto_button.setToolTip("Connect while MES is idle. The recording list then updates automatically every second.")
        self.connect_femto_button.clicked.connect(self.connect_femtoapi)
        self.disconnect_femto_button = QPushButton("Disconnect")
        self.disconnect_femto_button.setToolTip("Disconnect the FemtoAPI recording browser")
        self.disconnect_femto_button.clicked.connect(self.disconnect_femtoapi)
        self.temporary_copy.setToolTip("Applies to Open .mesc disk files. FemtoAPI sources always use read-only private snapshots.")
        self.temporary_copy.setText("Temporary copy (disk files)")
        top = self.centralWidget().layout().itemAt(0).layout()
        position = top.indexOf(self.open_button)
        top.insertWidget(position, self.match_fov_button)
        top.insertWidget(position + 1, self.connect_femto_button)
        top.insertWidget(position + 2, self.disconnect_femto_button)
        from .spike_qc.window import install as install_spike_qc
        install_spike_qc(self)
        self.tools_menu.addAction('Spike QC…', self.spike_qc_button.click)
        from .cell_map.integration import install as install_cell_map
        install_cell_map(self)
        self.connection_timer = QTimer(self)
        self.connection_timer.setTimerType(Qt.TimerType.PreciseTimer)
        self.connection_timer.setInterval(1000)
        self.connection_timer.timeout.connect(self.check_femtoapi)
        self.connection_timer.start()
        self.update_femto_state()

        self.reference_progress=QProgressBar(self)
        self.reference_progress.setFixedHeight(5);self.reference_progress.setTextVisible(False)
        policy=self.reference_progress.sizePolicy();policy.setRetainSizeWhenHidden(True);self.reference_progress.setSizePolicy(policy)
        self.reference_progress.hide();self.centralWidget().layout().insertWidget(1,self.reference_progress)

    def connect_femtoapi(self):
        if self.femto_worker or self.workers:
            self.status.setText("Wait for the current read/export to finish, then connect FemtoAPI.")
            return
        self.set_auto_detection(False)
        self.busy("Refreshing the FemtoAPI catalog..." if self.femto_connected else
                  "Connecting FemtoAPI and reading the open-file catalog...")

        def receive(holders):
            self.auto_api_fault = None
            # Remove only old API tree entries; never close source files in MESc.
            self.remove_api_sources()
            for holder in holders:
                self.snapshots.append(holder)
                self.snapshot_by_source[holder.source] = holder
                self.file_units[holder.source] = holder.units
                self.units.extend(holder.units)
            self.snapshot = holders[0] if holders else next(iter(self.snapshots), None)
            self.femto_connected = True
            self.set_auto_detection(True)
            self.rebuild_tree()
            self.status.setText(f"FemtoAPI connected · {len(holders)} open MESc file(s) · read only. Select a recording to load its snapshot.")
            self.update_femto_state()

        def failed(message):
            if message == 'Server is busy!':
                self.status.setText('MESc is busy. Cached recordings remain available; wait for the current operation to finish.')
                return
            self.femto_connected = False
            self.update_femto_state()
            self.show_error(message)

        self.femto_worker = self.start_worker(self.repository.refresh, receive, failed, autostart=False)
        self.femto_worker.signals.progress.connect(self.update_progress)
        self.femto_worker.signals.finished.connect(self.connection_finished)
        self.update_femto_state()
        self.pool.start(self.femto_worker)

    def connection_finished(self):
        self.femto_worker = None
        self.finish_busy()
        self.update_femto_state()
        if self.femto_connected and not self.background_api_hold:
            QTimer.singleShot(0, self.check_femtoapi)

    def remove_api_sources(self):
        sources = {source for source, holder in self.snapshot_by_source.items()
                   if getattr(holder, 'is_femtoapi', False)}
        for source in sources:
            holder = self.snapshot_by_source.pop(source)
            self.snapshots.remove(holder)
            self.file_units.pop(source)
        self.units = [unit for unit in self.units if self.unit_key(unit)[0] not in sources]
        if self.current_unit and self.unit_key(self.current_unit)[0] in sources:
            self.image_timer.stop()
            self.selection_token += 1
            self.image_token += 1
            self.current_unit = None
            self.images = {}
            self.image_item.clear()
            for overlay in self.overlays:
                self.plot.removeItem(overlay)
            self.overlays.clear()
            self.summary.clear()
            self.meta_tree.clear()
            self.preview_title.setText('Reference field of view')
            self.preview_hint.setText('Select a recording to preview it.')
            self.preview_hint.show()
            self.trace_button.setEnabled(False)
            self.items = {}
        self.snapshot = next(iter(self.snapshots), None)

    def disconnect_femtoapi(self):
        if self.probe_worker and self.workers == {self.probe_worker}:
            self.probe_worker.gui_callbacks.finished_callbacks.append(self.disconnect_femtoapi)
            return
        if self.workers:
            self.status.setText("Wait for the current read to finish before disconnecting.")
            return
        if self.matching_dialog and getattr(self.matching_dialog.reference_unit, 'api_handle', None):
            if self.matching_dialog.job or not self.matching_dialog.close():
                self.status.setText("Finish the active Match FOV operation before disconnecting.")
                return
            self.matching_dialog = None
        if self.roi_match_record and 'fileUuid' in self.roi_match_record['sourceFrame']:
            self.invalidate_roi_match()
        self.femto_connected = False
        self.set_auto_detection(False)
        self.repository.disconnect()
        self.remove_api_sources()
        self.rebuild_tree()
        self.status.setText("FemtoAPI disconnected. Saved recordings remain in the list.")

    def set_auto_detection(self, enabled):
        enabled = bool(enabled and self.femto_connected and not self.auto_api_fault)
        self.background_api_hold = not enabled
        self.completed_auto_enabled = enabled
        if not enabled and hasattr(self, 'spike_qc_dialog'):
            self.spike_qc_dialog.auto.setChecked(False)
            self.spike_qc_dialog.auto_queue.clear()
            if self.spike_qc_dialog.worker and getattr(self.spike_qc_dialog,'automatic_read',False):
                self.spike_qc_dialog.worker.cancel.set()
        if hasattr(self, 'status'):
            self.status.setText(('Auto stopped after an API error. No retry. Reconnect manually when MES is idle. '+self.auto_api_fault)
                                if self.auto_api_fault else ('Automatic refresh enabled; QC reads completed recordings.' if enabled else
                                'Automatic API work paused. Cached results remain available.'))
        return enabled

    def stop_automatic_api(self, message):
        self.auto_api_fault = message
        self.set_auto_detection(False)
        self.femto_connected = False
        self.status.setText('Auto stopped after an API error. No retry. Keep MESc open; reconnect manually when idle. '+message)
        self.update_femto_state()

    def check_femtoapi(self):
        if self._closing:return
        self.update_femto_state()
        if self.background_api_hold:return
        if not self.femto_connected or self.probe_worker or self.femto_worker:
            return

        def failed(message):
            if message == 'Server is busy!':
                self.status.setText('MESc is busy; catalog refresh deferred. Cached recordings remain available.')
                return
            self.stop_automatic_api(message)

        if self.comment_worker or self.roi_load_worker:
            return
        qc = self.spike_qc_dialog
        if qc.auto.isChecked() and any(qc.tracker.ready(u) and self.repository.automatic_ready(u) for u in qc.auto_queue):
            return  # Give a ready QC job the reader before another background query.
        dialog=self.matching_dialog
        if dialog and (dialog.job or (dialog.live_services or {}).get('has_retained_owner',lambda:False)()):
            return # Resume catalog discovery after the hardware run releases.
        def receive(holders):
            if holders is None:return
            api_sources={s for s,h in self.snapshot_by_source.items() if getattr(h,'is_femtoapi',False)}
            for source in api_sources:
                old=self.snapshot_by_source.pop(source)
                self.snapshots.remove(old);self.file_units.pop(source,None)
            self.units=[u for u in self.units if self.unit_key(u)[0] not in api_sources]
            for holder in holders:
                self.snapshots.append(holder);self.snapshot_by_source[holder.source]=holder
                self.file_units[holder.source]=holder.units;self.units.extend(holder.units)
            if self.current_unit and self.unit_key(self.current_unit)[0] in api_sources:
                available={(u.api_handle,u.api_unit_uuid):u for h in holders for u in h.units}
                if (self.current_unit.api_handle,self.current_unit.api_unit_uuid) not in available:
                    self.image_timer.stop();self.selection_token+=1;self.current_unit=None
                    self.images={};self.image_item.clear();self.trace_button.setEnabled(False)
                else:
                    fresh=available[(self.current_unit.api_handle,self.current_unit.api_unit_uuid)]
                    if fresh.attributes.get('FemtoAPIBaseMetadataJSON')!=self.current_unit.attributes.get('FemtoAPIBaseMetadataJSON'):
                        # Publish changed state without fetching images. A later
                        # explicit selection may hydrate this catalog-only item.
                        self.image_timer.stop();self.selection_token+=1;self.image_token+=1
                        self.reference_progress.hide()
                        self.receive_unit(self.selection_token,fresh)
            self.snapshot=next(iter(self.snapshots),None)
            # A metadata-only catalog update must not trigger the browser's
            # normal implicit reference-image load or select the new unit.
            self._metadata_rebuild = True
            try:
                self.rebuild_tree()
                if self.current_unit is None:
                    self.tree.blockSignals(True);self.tree.clearSelection();self.tree.setCurrentItem(None);self.tree.blockSignals(False)
            finally:self._metadata_rebuild = False
            self.update_femto_state()
        self.probe_worker = self.start_worker(self.repository.discover_if_idle,
            receive, failed, autostart=False)
        self.probe_worker.gui_callbacks.finished_callbacks.append(lambda: setattr(self, "probe_worker", None))
        self.pool.start(self.probe_worker)

    def update_femto_state(self):
        if not hasattr(self, "match_fov_button"):
            return
        connected = self.femto_connected and self.repository.connected
        if not connected:
            self.femto_connected = False
        selected = self.selected_units()
        loaded = self.current_unit is not None and any(self.unit_key(u) == self.unit_key(self.current_unit) for u in selected)
        unit = self.current_unit
        supported = loaded and (unit.method in (1, 2) or unit.method in range(5, 13))
        if supported and not unit.source_read_only:
            supported = unit.viewport is not None and (
                unit.method == 2 or bool(unit.reference_path) or
                (unit.method == 1 and unit.layout is not None and unit.layout.samples == 1))
        source_ready = supported and (not unit.source_read_only or connected)
        self.match_fov_button.setEnabled(bool(source_ready and not self.femto_worker and not self.viewer_only))
        self.match_fov_button.setToolTip(
            "Viewer only. Use MES for acquisition." if self.viewer_only
            else "Match the selected disk or FemtoAPI reference. Live Run requires MES and its acquisition data service.")
        self.connect_femto_button.setVisible(not connected)
        self.disconnect_femto_button.setVisible(connected)
        self.spike_qc_dialog.auto.setEnabled(connected and not self.auto_api_fault)
        for button in (self.connect_femto_button, self.disconnect_femto_button):
            button.setEnabled(self.femto_worker is None)
        api_selected = any(u.source_read_only for u in selected)
        if api_selected:
            eligible = bool(connected and selected and all(u.source_read_only and
                u.attributes.get("IsBeingRecorded") is False for u in selected))
            self.edit_comments.setEnabled(eligible and not self.comment_worker)
            self.edit_comments.setToolTip("Edit comments through MESc's API only. Saving is refused while any unit in the target file is recording. Data and trial deletion stay read-only.")
            if not eligible:
                self.edit_comments.setChecked(False)
            source = self.snapshot.source if self.snapshot else None
            self.save_comments_button.setEnabled(eligible and not self.comment_worker and self.edit_comments.isChecked()
                and any(key[0] == source for key in self.pending_comments))
            self.save_comments_button.setVisible(self.edit_comments.isChecked())
        else:
            self.edit_comments.setEnabled(True)

    def selection_changed(self, *_):
        if getattr(self,'_metadata_rebuild',False):return
        if self.current_unit and self.current_unit.attributes.get('FemtoAPICatalogOnly'):
            self.current_unit=None  # Allow an explicit reselect to check fresh state.
        if getattr(self,'trace_load_worker',None):self.trace_load_worker.cancel.set()
        super().selection_changed()
        if hasattr(self,'reference_progress') and self.current_unit is None and self.selection_worker:
            token=self.selection_token;self.reference_progress.setRange(0,0);self.reference_progress.show()
            self.selection_worker.gui_callbacks.finished_callbacks.append(lambda:self.reference_progress.hide() if token==self.selection_token else None)
        self.update_femto_state()

    def load_unit_for_selection(self, unit, cancel):
        if not unit.source_read_only:
            return super().load_unit_for_selection(unit, cancel)
        try:
            if unit.attributes.get('IsBeingRecorded') is not False:
                unit=self.repository.refresh_unit_state(unit,cancel)
            if unit.attributes.get('IsBeingRecorded') is not False:
                state='recording' if unit.attributes.get('IsBeingRecorded') is True else 'not finalized'
                return replace(unit,warnings=[f'MESc reports {unit.title} ({unit.api_handle}) as {state}. No recording pixels were read. Select a completed recording for QC; reselect this item after completion.'])
            return getattr(self.repository,'preview',self.repository.materialize)(unit, cancel)
        except CancelledError:
            raise
        except FemtoAPIBusy:
            raise
        except (ConnectionError,TimeoutError,OSError):
            self.repository.disconnect()
            raise

    def load_image(self, fit=False):
        unit=self.current_unit
        if unit is not None and unit.source_read_only and (unit.attributes.get('FemtoAPICatalogOnly') or not Path(unit.file).is_file()):
            # API tree paths identify catalog entries; they are not HDF5 files.
            # Invalidate an older image callback before showing metadata only.
            self.image_timer.stop();self.image_token+=1;self.images={};self.render_image()
            if unit.attributes.get('FemtoAPICatalogOnly'):
                message=('Recording completed. Select this recording again to load its reference image.' if unit.attributes.get('IsBeingRecorded') is False else
                         'Recording metadata only. Select a completed recording to load its reference image.')
            else:message='Private preview is unavailable. Reconnect FemtoAPI when idle, then select this recording again.'
            self.preview_hint.setText(message)
            self.preview_hint.show()
            return
        return super().load_image(fit)

    def receive_unit(self, token, unit):
        if token != self.selection_token:
            return
        if unit.source_read_only:
            key = self.unit_key(unit)
            item = self.unit_items.get(key)
            if item is not None:
                self.tree.blockSignals(True)
                item.setData(0, Qt.ItemDataRole.UserRole, unit)
                if unit.duration_s is not None:item.setText(4,f'{unit.duration_s:.3f} s')
                self.tree.blockSignals(False)
            self.units = [unit if self.unit_key(u) == key else u for u in self.units]
            source = key[0]
            self.file_units[source] = [unit if self.unit_key(u) == key else u for u in self.file_units[source]]
        super().receive_unit(token, unit)
        if unit.attributes.get('FemtoAPIPreviewOnly'):
            self.trace_button.setEnabled(unit.method in (6,8) and self.trace_load_worker is None);self.trace_button.setText('Load ROI traces…')
            self.status.setText('Reference ready · ROI geometry loaded from metadata; trace pixels load when requested.' if unit.measurement_rois else 'Reference ready · ROI geometry unavailable; see the recording warning. Trace pixels load when requested.')
            dims=unit.attributes.get('LogicalDimSizes',[])
            if dims:QTreeWidgetItem(self.summary,['Recording dimensions',' × '.join(map(str,dims))])
            interval=unit.interval_s
            if interval and len(dims)==3:
                QTreeWidgetItem(self.summary,['Frame rate',f'{1/interval:,.3f} Hz']);QTreeWidgetItem(self.summary,['Duration',f'{dims[2]*interval:.6f} s'])
            for i in range(self.summary.topLevelItemCount()):
                row=self.summary.topLevelItem(i)
                if row.text(0)=='Channels':row.setText(0,'Reference channels')
                elif row.text(0) in ('Measurement ROIs','Trace ROIs') and not unit.measurement_rois:row.setText(1,'Unavailable from recorded metadata')
                elif row.text(0)=='Motion correction':row.setText(1,'Deferred until detailed metadata loads')
        else:self.trace_button.setText('View ROI traces…')
        self.update_femto_state()

    def open_trace(self,*args):
        unit=self.current_unit
        if args and isinstance(args[0],QTreeWidgetItem):
            requested=args[0].data(0,Qt.ItemDataRole.UserRole)
            if requested and (unit is None or self.unit_key(requested)!=self.unit_key(unit)):return super().open_trace(*args)
        if unit is None or not unit.attributes.get('FemtoAPIPreviewOnly'):return super().open_trace(*args)
        if self.trace_load_worker:return
        token=self.selection_token;self.trace_button.setEnabled(False);self.trace_button.setText('Loading ROI traces…')
        self.reference_progress.setRange(0,100);self.reference_progress.setValue(0);self.reference_progress.show()
        def receive(full):
            if token!=self.selection_token:return
            self.receive_unit(token,full);super(FemtoMainWindow,self).open_trace()
        worker=self.start_worker(lambda cancel,progress:self.repository.materialize(unit,cancel,progress),receive,autostart=False)
        self.trace_load_worker=worker
        worker.gui_callbacks.progress_callback=lambda n,t:self.reference_progress_update(n,t) if token==self.selection_token else None
        worker.signals.progress.connect(worker.gui_callbacks.progress)
        def finished():
            self.trace_load_worker=None
            if token==self.selection_token:
                self.reference_progress.hide()
            if self.current_unit and self.current_unit.attributes.get('FemtoAPIPreviewOnly'):
                self.trace_button.setText('Load ROI traces…');self.trace_button.setEnabled(self.current_unit.method in (6,8))
        worker.gui_callbacks.finished_callbacks.append(finished);self.pool.start(worker)

    def reference_progress_update(self,value,text):
        self.reference_progress.setValue(value);self.status.setText(text)

    def prepare_export_request(self, request, cancel):
        return replace(request, units=[self.repository.materialize(u, cancel) if u.source_read_only else u
                                      for u in request.units])

    def create_source_menu(self, source):
        menu = super().create_source_menu(source)
        if any(getattr(u,'source_read_only',False) for u in self.selected_units()):
            for action in menu.actions():
                if "Delete" in action.text():
                    action.setEnabled(False)
        return self.add_roi_transfer_action(menu)

    def confirm_delete_trials(self):
        if any(u.source_read_only for u in self.selected_units()):
            self.status.setText("FemtoAPI recordings are read-only. Trial deletion is unavailable.")
            return
        super().confirm_delete_trials()

    def confirm_save_comments(self):
        if self.snapshot and getattr(self.snapshot, "read_only", False):
            self.save_api_comments()
            return
        super().confirm_save_comments()

    def comment_changed(self, item, column):
        unit = item.data(0, Qt.ItemDataRole.UserRole)
        if unit is not None and unit.source_read_only:
            if not self.edit_comments.isChecked() or not self.femto_connected or not self.repository.connected:
                self.tree.blockSignals(True)
                item.setText(1, " ".join(unit.comment.split()))
                self.tree.blockSignals(False)
                return
            key = self.unit_key(unit)
            self.api_comment_baselines.setdefault(key, (unit.api_unit_uuid, unit.comment))
        super().comment_changed(item, column)

    def toggle_comment_editing(self, enabled):
        super().toggle_comment_editing(enabled)
        self.update_femto_state()

    def save_api_comments(self):
        if self.comment_worker or not self.edit_comments.isChecked() or not self.snapshot:
            return
        source = self.snapshot.source
        edits = [(key, text) for key, text in self.pending_comments.items() if key[0] == source]
        if not edits:
            return
        units = {u.path: u for u in self.file_units[source]}
        self.tree.setEnabled(False)
        self.open_button.setEnabled(False)
        self.status.setText("Checking recording state and saving comments through MESc's API...")

        def work(cancel, progress):
            result = {"saved": [], "error": None}
            for key, text in edits:
                if cancel.is_set():
                    break
                try:
                    unit = units[key[1]]
                    expected_uuid, expected_text = self.api_comment_baselines[key]
                    if unit.api_unit_uuid != expected_uuid:
                        raise CommentConflict("Recording identity changed since editing; no comment written")
                    saved = save_api_comment(self.repository, unit, expected_text, text)
                    result["saved"].append((key, saved["comment"]))
                except Exception as failure:
                    result["error"] = str(failure)
                    break
            return result

        def receive(result):
            for key, text in result["saved"]:
                self.pending_comments.pop(key, None)
                self.api_comment_baselines.pop(key, None)
                units[key[1]].comment = text
                units[key[1]].attributes["Comment"] = text
            self.status.setText(result["error"] or "Comments verified in MESc. Use MESc Save/Save As for permanent file persistence.")
            self.femto_connected = self.repository.connected
            self.update_femto_state()

        self.comment_worker = self.start_worker(work, receive, autostart=False)
        self.update_femto_state()

        def finished():
            self.comment_worker = None
            self.tree.setEnabled(True)
            self.open_button.setEnabled(True)
            self.update_femto_state()

        self.comment_worker.gui_callbacks.finished_callbacks.append(finished)
        self.pool.start(self.comment_worker)

    def rebuild_tree(self, *args, **kwargs):
        super().rebuild_tree(*args, **kwargs)
        for source, holder in self.snapshot_by_source.items():
            if getattr(holder, "is_femtoapi", False) and source in self.file_items:
                item = self.file_items[source]
                item.setText(0, source.name + " · FemtoAPI (data read only)")
                item.setToolTip(0, str(holder.file_info.get("path", source.name)) + "\nData read through the API; optional comments are saved by MESc, never with direct HDF5 writes.")
        self.update_femto_state()

    def close_source(self, source):
        is_api = getattr(self.snapshot_by_source.get(source), "is_femtoapi", False)
        result = super().close_source(source)
        if result and is_api:
            self.status.setText("Closed the read-only API view; the recording remains open in MESc.")
        self.update_femto_state()
        return result

    def match_fov(self):
        if self.viewer_only:
            return
        self.update_femto_state()
        if not self.match_fov_button.isEnabled() or self.roi_load_worker:
            return
        unit = self.current_unit
        if self.matching_dialog and self.matching_dialog.job:
            if self.matching_dialog.isMinimized():
                self.matching_dialog.showNormal()
            else:
                self.matching_dialog.show()
            self.matching_dialog.raise_()
            self.matching_dialog.activateWindow()
            return
        if self.matching_dialog and not self.matching_dialog.close():
            self.status.setText('Existing Match FOV owner is busy or unresolved; reconcile it before opening another reference.')
            self.matching_dialog.show();return
        from .matching_window import FovMatchDialog
        stacks=[(u.api_handle,u.title) for u in self.units
                if unit.api_handle and u.api_handle and u.method==2]
        identities={}
        for candidate in self.units:
            handle=getattr(candidate,'api_handle',None)
            if not handle:continue
            holder=self.snapshot_by_source.get(getattr(candidate,'source_file',None))
            identities[handle]=dict(unitUuid=getattr(candidate,'api_unit_uuid',None),
                fileUuid=getattr(holder,'file_info',{}).get('uuid'))
        plane = self.frame_number.value() - 1 if unit.method == 2 else None
        handle = unit.api_handle
        kwargs = {}
        if not unit.api_handle:
            from .match_reference import disk_signature, fetch_disk_reference
            try:
                signature = disk_signature(unit.file)
            except OSError as exc:
                self.show_error(str(exc))
                return
            handle = f'Disk · {(unit.source_file or unit.file).name} · {unit.path}'
            kwargs['reference_loader'] = partial(fetch_disk_reference, unit, signature, plane)
        self.matching_dialog=FovMatchDialog(reference_handle=handle,reference_title=unit.title,
            stack_options=stacks,identities=identities,
            channel_names=[c.name for c in getattr(unit,'channels',[])],
            reference_plane_index0=plane, **kwargs)
        self.matching_dialog.reference_unit=unit
        if unit.method in range(5,13):
            self.matching_dialog.translated_rois_button.clicked.connect(
                lambda: self.preview_translated_rois(unit, parent=self.matching_dialog))
        self.matching_dialog.roi_match_ready.connect(self.retain_roi_match)
        self.matching_dialog.roi_match_invalidated.connect(self.invalidate_roi_match)
        self.matching_dialog.show();self.matching_dialog.raise_();self.matching_dialog.activateWindow()
        if self.matching_dialog.live_services:
            QTimer.singleShot(0, self.matching_dialog.check_connections)

    def invalidate_roi_match(self):
        self.roi_match_record=None
        for window in getattr(self,'cell_map_windows',[]):
            window.cell_match_record=None;window.update_mes_actions()
        if self.matching_dialog:
            self.matching_dialog.translated_rois_button.hide()

    def retain_roi_match(self,result):
        from .roi_transfer import successful_match_record
        try:self.roi_match_record=successful_match_record(result)
        except (KeyError,ValueError,TypeError) as exc:
            self.roi_match_record=None
            self.status.setText('Match finished; reusable ROI transform unavailable: '+str(exc))
        if self.roi_match_record and self.matching_dialog and self.matching_dialog.reference_unit.method in range(5,13):
            # ROI loading remains in the recording context menu; keep the
            # matching workspace footer to one row of image/QC controls.
            self.matching_dialog.translated_rois_button.hide()
            self.status.setText('Match verified. Right-click a special recording in the same coordinate frame to load translated ROIs.')

    def add_roi_transfer_action(self,menu):
        if self.viewer_only:
            return menu
        units=self.selected_units()
        if len(units)==1 and units[0].method in range(5,13) and not units[0].background:
            action=menu.addAction('load ROIs (translated)')
            unit = units[0]
            kind = 'fileUuid' if unit.api_handle else 'diskSource'
            action.setEnabled(bool(self.roi_match_record and kind in self.roi_match_record['sourceFrame']
                                   and (not unit.api_handle or self.femto_connected)
                                   and not self.workers and not self.femto_worker))
            action.setToolTip('Review the translated scan pattern and apply it to a compatible MES Pattern 2.')
            action.triggered.connect(lambda:self.preview_translated_rois(units[0]))
        return menu

    def preview_translated_rois(self,unit,parent=None):
        from copy import deepcopy
        from .roi_transfer import read_disk_proposal, read_proposal
        if self.roi_match_record is None or self.workers or (unit.api_handle and not self.femto_connected):
            return
        match_id = self.roi_match_record['id']
        record=deepcopy(self.roi_match_record)
        self.busy('Reading recorded scan parameters and preparing translated ROI preview…')
        def work(cancel, progress):
            if unit.api_handle:
                return read_proposal(unit.api_handle, unit.api_unit_uuid, record)
            return read_disk_proposal(unit, record)

        def receive(proposal):
            self.finish_busy()
            if self.roi_match_record and self.roi_match_record['id'] == match_id:
                self.show_translated_rois(proposal, unit, parent)

        self.start_worker(work, receive)

    def show_translated_rois(self,proposal,unit=None,parent=None):
        self.finish_busy()
        import json
        import numpy as np
        from scipy.spatial.transform import Rotation
        from PySide6.QtWidgets import QFileDialog
        from .roi_transfer import native_load_block
        m=np.asarray(proposal['matchRecord']['matrix']);angles=Rotation.from_matrix(m[:3,:3]).as_euler('xyz',degrees=True)
        parent = parent or self
        box=QMessageBox(parent);box.setWindowTitle('Load translated ROIs')
        box.setWindowModality(Qt.WindowModality.WindowModal)
        block = native_load_block(proposal['matchRecord'], proposal['originalPattern'])
        mode = {3: 'Chessboard-scan', 5: 'Line-scan'}.get(proposal['originalPattern'].get('scanMode'))
        box.setText('Reference-frame rigid transformation\n'+
            'ΔXYZ = ('+', '.join(f'{x:+.3f}' for x in m[:3,3])+') µm\n'+
            'Rotation XYZ = ('+', '.join(f'{x:+.3f}' for x in angles)+') degrees\n\n'+
            (block or f'Stop Live or recording in MES. Loading updates Pattern 2 at the saved absolute XYZ. '
             f'If the current pattern is incompatible, MES imports the recorded {mode} settings.\n\n'
             'ROIs may extend outside the displayed FOV; loading checks the calibrated AO scan range.\n\n'
             'If the XY stage moved, check the overlay before scanning. The tissue may have shifted relative to these coordinates.'))
        box.setDetailedText(json.dumps(proposal,indent=2));box.setStandardButtons(QMessageBox.StandardButton.Close)
        export=box.addButton('Export translated parameters…',QMessageBox.ButtonRole.ActionRole)
        load = box.addButton('Load ROIs into Pattern 2', QMessageBox.ButtonRole.ActionRole)
        load.setEnabled(unit is not None and block is None)
        box.exec()
        if box.clickedButton() is export:
            path,_=QFileDialog.getSaveFileName(parent,'Export translated ROI proposal','translated_rois.json','JSON (*.json)')
            if path:
                from pathlib import Path
                Path(path).write_text(json.dumps(proposal,indent=2,allow_nan=False),encoding='utf-8')
        elif box.clickedButton() is load:
            self.load_translated_rois(unit, proposal, parent)

    def load_translated_rois(self, unit, proposal, parent=None):
        if self.viewer_only:
            return
        from .roi_transfer import native_load_block, read_disk_proposal, read_proposal, roi_load_guidance

        match = proposal['matchRecord']
        if (not self.roi_match_record or self.roi_match_record['id'] != match['id']
                or self.roi_load_worker or (self.matching_dialog and self.matching_dialog.job)):
            self.status.setText('The verified match changed or another operation is running.')
            return
        block = native_load_block(match, proposal['originalPattern'])
        if block:
            self.status.setText(block)
            QMessageBox.information(parent or self, 'Match FOV required', block)
            return
        if self.matching_dialog:
            self.matching_dialog.loading_rois = True
            self.matching_dialog.update_buttons()
        self.status.setText('Checking MES focus and preparing Pattern 2…')

        def work(cancel, progress):
            if unit.api_handle:
                fresh = read_proposal(unit.api_handle, unit.api_unit_uuid, match)
            else:
                fresh = read_disk_proposal(unit, match)
            if fresh != proposal or cancel.is_set():
                raise ValueError('Recorded ROI geometry or source changed before loading.')
            import sys
            project = str(Path(__file__).resolve().parents[3])
            if project not in sys.path:
                sys.path.insert(0, project)
            from roi_relocation.mes_config import MesMatchedRoiConfig
            return MesMatchedRoiConfig().apply(fresh)

        def receive(reply):
            if reply.get('reconciledPrevious'):
                text = 'Previous load verified. Review Pattern 2, then choose Load ROIs again to apply this selection.'
            else:
                detail = 'Recorded scan settings imported.' if reply.get('importedRecordedProfile') else 'Current sampling preserved.'
                text = f'Translated ROIs loaded into MES Pattern 2. {detail}'
                if reply.get('outsideMatchedImage'):
                    text += ' Some ROI footprints extend outside the matched image; check placement before scanning.'
            self.status.setText(text)
            if self.matching_dialog:
                self.matching_dialog.status.setText(text)
                self.matching_dialog.log_action(text)

        def finished():
            self.roi_load_worker = None
            if self.matching_dialog:
                self.matching_dialog.loading_rois = False
                self.matching_dialog.update_buttons()

        def failed(message):
            title, steps = roi_load_guidance(message, proposal['originalPattern'].get('scanMode'))
            self.status.setText(title + '. ' + steps)
            box = QMessageBox(QMessageBox.Icon.Warning, title, steps,
                              QMessageBox.StandardButton.Ok, parent or self)
            box.setWindowModality(Qt.WindowModality.WindowModal)
            box.setDetailedText(message)
            box.exec()

        self.roi_load_worker = self.start_worker(work, receive, failed, autostart=False)
        self.roi_load_worker.gui_callbacks.finished_callbacks.append(finished)
        self.pool.start(self.roi_load_worker)

    def closeEvent(self, event):
        for window in getattr(self, 'cell_map_windows', []):
            if window.isVisible() and not window.close():
                event.ignore(); return
        if self.roi_load_worker:
            self.status.setText('Wait for the MES Pattern 2 readback before closing.')
            event.ignore()
            return
        dialog = self.matching_dialog
        if dialog and not dialog.close():
            if dialog.job or getattr(dialog, 'releasing_owner', False):
                self.status.setText('Closing after Match FOV releases its connection…')
                if self._waiting_match_close is not dialog:
                    self._waiting_match_close = dialog
                    def resume_close():
                        if self._waiting_match_close is dialog:
                            self._waiting_match_close = None
                            if self.matching_dialog is dialog:
                                self.matching_dialog = None
                                QTimer.singleShot(0, self.close)
                    dialog.close_accepted.connect(resume_close)
            else:
                self.status.setText('Match FOV hardware state is unresolved; check its native operation before closing.')
            event.ignore();return
        self.connection_timer.stop()
        super().closeEvent(event)
        if event.isAccepted():
            self.repository.disconnect()
        else:
            self.connection_timer.start()
