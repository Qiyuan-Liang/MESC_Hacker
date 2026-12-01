"""Catalog-only image handling and fresh-target manual QC; fake endpoints only."""
from dataclasses import replace
from threading import Event
import pytest
from mesc_reader_app.femto_window import FemtoMainWindow
from mesc_reader_app.femtoapi_source import FemtoRepository
from test_spike_api_traces import repo
from test_femtoapi_sources import FakeAPI


def stopped_timers(window):
    window.connection_timer.stop();window.spike_qc_dialog.poll.stop();window.spike_qc_dialog.debounce.stop()


def test_connect_active_catalog_never_opens_virtual_hdf5_path(qtbot,tmp_path,monkeypatch):
    from mesc_reader_app import femtoapi_source,window as gui
    monkeypatch.setattr(femtoapi_source,'PROJECT_ROOT',tmp_path)
    api=FakeAPI(tmp_path/'native.mesc',active=True)
    r=FemtoRepository(lambda:api);w=FemtoMainWindow(r,viewer_only=True);qtbot.addWidget(w);stopped_timers(w)
    errors=[];reads=[]
    monkeypatch.setattr(w,'show_error',errors.append)
    monkeypatch.setattr(gui,'read_image',lambda *a,**k:reads.append(a) or pytest.fail('Virtual catalog path reached HDF5 reader'))
    w.connect_femtoapi()
    qtbot.waitUntil(lambda:w.femto_worker is None and not w.workers,timeout=5000)
    assert w.current_unit is not None and w.current_unit.attributes['FemtoAPICatalogOnly']
    assert not w.current_unit.file.exists() and not errors and not reads
    assert '11,0,2' in w.warning.text() and 'No recording pixels were read' in w.warning.text()
    assert 'metadata only' in w.preview_hint.text().lower()
    w.load_image();w.image_timer.timeout.emit()
    assert not errors and not reads
    w.close()


def test_stale_active_selection_rechecks_metadata_before_preview(repo,qtbot,monkeypatch):
    r,api,u,_=repo
    # The catalog was captured during acquisition; the current API state is idle.
    stale=replace(u,attributes=dict(u.attributes,IsBeingRecorded=True))
    w=FemtoMainWindow(r,viewer_only=True);qtbot.addWidget(w);stopped_timers(w)
    selected=[];monkeypatch.setattr(r,'preview',lambda item,*a:selected.append(item) or item)
    api.audit.clear();fresh=w.load_unit_for_selection(stale,Event())
    assert fresh.attributes['IsBeingRecorded'] is False and selected==[fresh]
    assert [a['method'] for a in api.audit]==['getFileMetadata']  # unit_metadata is direct in this fake
    assert not any('readRaw' in a['method'] for a in api.audit)
    w.close()


@pytest.mark.parametrize('changed', ['file','unit'])
def test_selected_state_check_rejects_replacement_without_pixels(repo,changed):
    r,api,u,_=repo
    if changed=='file':api.file['uuid']='replacement'
    else:api.base['uuid']='replacement'
    api.audit.clear()
    with pytest.raises(ValueError,match='identity|UUID'):r.refresh_unit_state(u,Event())
    assert not any('readRaw' in a['method'] for a in api.audit)


def test_manual_qc_ignores_unrelated_active_flag_but_uses_fresh_target_and_binary(repo,qtbot,monkeypatch):
    from mesc_reader_app.femtoapi_binary import client
    from mesc_reader_app.spike_qc import window as qc_module
    from mesc_reader_app.spike_qc.engine import from_unit
    from test_spike_binary import FakeBinary
    class Binary(FakeBinary):
        def read_raw(self,handle,origin,counts,dtype):
            self.reads+=1;x,y,z=origin;dx,dy,dz=counts
            return self.api.pixels[z:z+dz,y:y+dy,x:x+dx].reshape(-1).copy()
    r,api,u,_=repo;binary=Binary(api)
    monkeypatch.setattr(client,'open_reader',lambda *a:(binary,'binary'))
    w=FemtoMainWindow(r,viewer_only=True);qtbot.addWidget(w);stopped_timers(w)
    unrelated=replace(u,api_handle='11,0,67',api_unit_uuid='old-active',unit=67,attributes=dict(u.attributes,IsBeingRecorded=True))
    w.units=[unrelated,u]
    captured=[]
    def read(*a,**kw):captured.append(kw);return from_unit(*a,**kw)
    monkeypatch.setattr(qc_module,'from_unit',read)
    monkeypatch.setattr(qc_module,'analyze',lambda recording,*a:recording)
    d=w.spike_qc_dialog;results=[]
    monkeypatch.setattr(d,'receive',results.append)
    d.load_unit(u)
    qtbot.waitUntil(lambda:d.worker is None,timeout=5000)
    assert results and captured[0]['binary_only'] is True
    assert binary.closed and binary.reads
    assert not any(a['method']=='readRawChannelDataJSON' for a in api.audit)
    w.close()


def test_manual_qc_rejects_fresh_active_target_without_opening_pixel_reader(repo,qtbot,monkeypatch):
    from mesc_reader_app.femtoapi_binary import client
    r,api,u,_=repo;api.base['isBeingRecorded']=True
    monkeypatch.setattr(client,'open_reader',lambda *a:pytest.fail('Active pixels must not be requested'))
    w=FemtoMainWindow(r,viewer_only=True);qtbot.addWidget(w);stopped_timers(w)
    w.units=[u];d=w.spike_qc_dialog;d.load_unit(u)
    qtbot.waitUntil(lambda:d.worker is None,timeout=5000)
    assert d.job_failed and '11,0,2' in d.status.text() and 'No pixels were read' in d.status.text()
    w.close()


def test_auto_does_not_veto_completed_target_for_unrelated_cached_flag(qtbot,monkeypatch):
    from test_spike_qc import unit
    w=FemtoMainWindow(viewer_only=True);qtbot.addWidget(w);stopped_timers(w)
    w.background_api_hold=False;w.units=[unit('old-active',True)]
    d=w.spike_qc_dialog
    calls=[];monkeypatch.setattr(d,'launch',lambda *a,**k:calls.append(a))
    d.load_unit(unit('complete',False),automatic=True)
    assert len(calls)==1 and d.automatic_read
    w.close()


def test_catalog_completion_updates_selected_state_without_implicit_pixels(qtbot,tmp_path,monkeypatch):
    from mesc_reader_app import femtoapi_source,window as gui
    monkeypatch.setattr(femtoapi_source,'PROJECT_ROOT',tmp_path)
    api=FakeAPI(tmp_path/'native.mesc',active=True);r=FemtoRepository(lambda:api)
    w=FemtoMainWindow(r,viewer_only=True);qtbot.addWidget(w);stopped_timers(w)
    errors=[];previews=[]
    monkeypatch.setattr(w,'show_error',errors.append)
    monkeypatch.setattr(gui,'read_image',lambda *a,**k:pytest.fail('Metadata refresh must not open a virtual file'))
    monkeypatch.setattr(r,'preview',lambda u,*a:previews.append(u) or u)
    w.connect_femtoapi();qtbot.waitUntil(lambda:w.femto_worker is None and not w.workers,timeout=5000)
    assert w.current_unit.attributes['IsBeingRecorded'] is True
    api.base['isBeingRecorded']=False
    w.check_femtoapi();qtbot.waitUntil(lambda:w.probe_worker is None and not w.workers,timeout=5000)
    assert w.current_unit.attributes['IsBeingRecorded'] is False
    assert 'completed' in w.preview_hint.text() and not previews and not errors
    w.selection_changed();qtbot.waitUntil(lambda:not w.workers,timeout=5000)
    assert len(previews)==1 and not errors
    w.close()


def test_canceled_state_check_sends_no_commands(repo):
    from mesc_reader_app.models import CancelledError
    r,api,u,_=repo;cancel=Event();cancel.set();api.audit.clear()
    with pytest.raises(CancelledError):r.refresh_unit_state(u,cancel)
    assert not api.audit
