"""Offline re-audit: pending UI work must not restart API activity after disconnect."""
import pytest
from test_spike_qc import recording,unit


def make_window(qtbot):
    from mesc_reader_app.femto_window import FemtoMainWindow
    w=FemtoMainWindow(viewer_only=True);qtbot.addWidget(w)
    w.connection_timer.stop();w.spike_qc_dialog.poll.stop();w.spike_qc_dialog.debounce.stop()
    return w


def test_channel_change_under_hold_never_starts_a_new_api_read(qtbot,monkeypatch):
    w=make_window(qtbot);d=w.spike_qc_dialog
    d.recording=recording();d.source_unit=unit('cached-source')
    monkeypatch.setattr(d,'load_unit',lambda *a,**k:pytest.fail('Implicit API read must remain held'))
    d.channel.blockSignals(True);d.channel.setCurrentText('UR');d.channel.blockSignals(False)
    d.run()
    assert d.worker is None and 'not cached' in d.status.text()
    w.close()


def test_disconnect_cancels_pending_preview_and_all_background_ticks(qtbot,monkeypatch):
    w=make_window(qtbot);d=w.spike_qc_dialog
    w.image_timer.start();assert w.image_timer.isActive()
    # Pending preview belongs to an API selection, as in remove_api_sources.
    selected=unit('queued-preview');selected.source_read_only=True;selected.path='/MSession_0/MUnit_1'
    w.current_unit=selected
    class Holder:
        is_femtoapi=True
        source=w.unit_key(selected)[0]
    holder=Holder();w.snapshots.append(holder);w.snapshot_by_source[holder.source]=holder
    w.file_units[holder.source]=[selected];w.units=[selected]
    w.disconnect_femtoapi()
    assert not w.femto_connected and not w.image_timer.isActive() and w.current_unit is None
    monkeypatch.setattr(w,'start_worker',lambda *a,**k:pytest.fail('No API work after disconnect'))
    for _ in range(5):w.check_femtoapi();d.tick()
    assert not w.workers and not d.worker
    w.close()


def test_closed_cell_map_and_qc_exports_need_no_repository_calls(qtbot,monkeypatch):
    from mesc_reader_app.cell_map.window import CellMapWindow
    from mesc_reader_app.spike_qc.cell_map_export import add_rois
    from test_qc_cell_map_export import inputs
    w=make_window(qtbot);volume,metadata,r=inputs()
    target=CellMapWindow();qtbot.addWidget(target);target.set_volume(volume,metadata,'local map')
    monkeypatch.setattr(w.repository,'materialize',lambda *a,**k:pytest.fail('Local ROI export must not use API'))
    assert add_rois(target,r,[0],'group_best')==1
    target._saved_project_state=target.project.to_dict();target.close();w.close()


def test_real_qt_timer_ticks_cannot_launch_background_api_work(qtbot,monkeypatch):
    w=make_window(qtbot);d=w.spike_qc_dialog
    w.femto_connected=True;w.repository.connected=True
    monkeypatch.setattr(w,'start_worker',lambda *a,**k:pytest.fail('Unexpected job from a live UI timer'))
    w.connection_timer.start();d.poll.start()
    qtbot.wait(3200)  # exercise the actual 3 s catalog and 500 ms QC timers
    assert not w.workers and not d.worker and not w.probe_worker
    w.connection_timer.stop();d.poll.stop();w.close()
