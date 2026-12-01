"""Automatic completion discovery with fake endpoints only."""
from copy import deepcopy
from types import SimpleNamespace
import json
import pytest
from mesc_reader_app.femtoapi_discovery import CompletedDiscovery


class Catalog:
    def __init__(self):
        self.calls=[]
        self.file=dict(handle=[11],uuid='file',sessionHandles=[[11,0]],path='test.mesc')
        self.sessions={'11,0':dict(handle=[11,0],uuid='session',unitHandles=[[11,0,0]])}
        self.units={'11,0,0':dict(uuid='baseline',isBeingRecorded=False,logicalDimSizes=[4,2,20],methodType='multiROIChessboard')}
    def query(self, method, *args):
        self.calls.append((method,*args))
        if method=='getCurrentSession':return '11,0'
        if method=='getFileList':return [11]
        if method=='getFileMetadata':return deepcopy(self.file)
        if method=='getSessionMetadata':return deepcopy(self.sessions[args[0]])
        if method=='getUnitMetadata':
            assert args[1]=='BaseUnitMetadata'
            return deepcopy(self.units[args[0]])
        pytest.fail('Unexpected command '+method)
    def catalog(self):
        return [dict(metadata=deepcopy(self.file), units=[dict(handle=h,base=deepcopy(b)) for h,b in self.units.items()])]

    def unit_metadata(self,handle,item):return self.query('getUnitMetadata',handle,item)


def item(handle, base):
    return SimpleNamespace(api_handle=handle,api_unit_uuid=base['uuid'])


def advance(discovery, api, clock, count=1):
    for _ in range(count):
        before=len(api.calls);discovery.step(api);assert len(api.calls)==before+1
        clock[0]+=5


def test_new_session_and_completion_have_no_artificial_grace():
    api=Catalog();clock=[0.];d=CompletedDiscovery(api.catalog(),lambda:clock[0])
    api.file['sessionHandles'].append([11,1])
    api.sessions['11,1']=dict(handle=[11,1],uuid='new-session',unitHandles=[[11,1,0]])
    api.units['11,1,0']=dict(api.units['11,0,0'],uuid='new-unit',isBeingRecorded=True)
    advance(d,api,clock,5)
    assert d.units['11,1,0']['isBeingRecorded'] is True
    candidate=item('11,1,0',api.units['11,1,0'])
    assert not d.ready(candidate)
    api.units['11,1,0']['isBeingRecorded']=False
    while d.units['11,1,0']['isBeingRecorded'] is True:advance(d,api,clock)
    observed=d.observations['11,1,0'][1];clock[0]=observed
    assert d.ready(candidate)
    before=len(api.calls);assert d.validate_session(api,candidate)
    assert len(api.calls)==before+1
    # Finished baseline pixels, geometry and metadata are never polled repeatedly.
    assert ('getUnitMetadata','11,0,0','BaseUnitMetadata') not in api.calls
    assert all('subscribe' not in c and 'readRawChannelDataJSON' not in c for c in api.calls)


def test_changed_metadata_can_be_refreshed_without_an_extra_grace():
    api=Catalog();clock=[0.];d=CompletedDiscovery([],lambda:clock[0])
    advance(d,api,clock,4)
    assert d.observations['11,0,0'][2]==1
    api.units['11,0,0']['logicalDimSizes']=[4,2,30]
    d.defer(item('11,0,0',api.units['11,0,0']))
    d.step(api,pending_only=True)
    assert d.observations['11,0,0'][2]==1
    candidate=item('11,0,0',api.units['11,0,0'])
    assert d.ready(candidate)


def test_provisional_inactive_baseline_keeps_being_checked():
    api=Catalog();clock=[0.]
    api.units['11,0,0']['logicalDimSizes']=[4,2,1]
    d=CompletedDiscovery(api.catalog(),lambda:clock[0])
    advance(d,api,clock,8)
    assert d.observations['11,0,0'][2]==0
    assert not d.ready(item('11,0,0',api.units['11,0,0']))
    api.units['11,0,0']['logicalDimSizes']=[4,2,20]
    advance(d,api,clock,8)
    assert d.observations['11,0,0'][2]==1


def test_identity_replacement_and_new_unit_at_read_admission():
    api=Catalog();clock=[0.];d=CompletedDiscovery(api.catalog(),lambda:clock[0])
    advance(d,api,clock,3)
    candidate=item('11,0,0',api.units['11,0,0']);assert d.ready(candidate)
    api.sessions['11,0']['unitHandles'].append([11,0,1])
    api.units['11,0,1']=dict(api.units['11,0,0'],uuid='new-target',isBeingRecorded=True)
    assert d.validate_session(api,candidate)
    advance(d,api,clock,3)
    assert d.ready(candidate)  # unrelated active siblings do not veto this target
    api.sessions['11,0']['unitHandles']=[[11,0,0]]
    api.sessions['11,0']['uuid']='replacement-session'
    api.units['11,0,0']['uuid']='replacement-unit'
    advance(d,api,clock,6)
    assert not d.ready(candidate)


def test_malformed_event_is_not_accepted_as_a_metadata_reply():
    api=Catalog();d=CompletedDiscovery()
    api.query=lambda *args:dict(event='sessionMetadataChanged',values=[])
    with pytest.raises(ValueError):d.step(api)


def test_latest_unit_status_uses_current_session_example_not_old_true_flags():
    api=Catalog();api.units['11,0,0']['isBeingRecorded']=True
    api.units['11,0,8']=dict(api.units['11,0,0'],uuid='latest',isBeingRecorded=False)
    api.sessions['11,0']['unitHandles'].append([11,0,8])
    d=CompletedDiscovery(api.catalog());d.cycle(api)
    status=d.latest_unit_status()
    assert status['handle']=='11,0,8' and status['status']=='finished'
    assert d.units['11,0,0']['isBeingRecorded'] is True
    assert 'not native microscope state' in status['source']
    d.units['11,0,8']['isBeingRecorded']=True
    assert d.latest_unit_status()['status']=='recording'


def test_removed_auto_controls_and_error_latches(qtbot):
    from mesc_reader_app.femto_window import FemtoMainWindow
    w=FemtoMainWindow(viewer_only=True);qtbot.addWidget(w)
    w.connection_timer.stop();w.spike_qc_dialog.poll.stop()
    assert w.background_api_hold and not hasattr(w,'auto_femto') and not hasattr(w,'refresh_femto_button')
    w.femto_connected=True;w.repository.connected=True;w.update_femto_state()
    assert w.spike_qc_dialog.auto.isEnabled()
    w.spike_qc_dialog.auto.setChecked(True)
    assert not w.background_api_hold and w.completed_auto_enabled
    w.stop_automatic_api('simulated timeout')
    assert not w.spike_qc_dialog.auto.isChecked()
    assert w.background_api_hold and not w.set_auto_detection(True)
    assert 'No retry' in w.status.text()
    w.close()


def test_automatic_qc_never_falls_back_when_binary_is_unavailable(repo, monkeypatch):
    # This fixture is defined in test_spike_api_traces.
    from mesc_reader_app.femtoapi_binary import client
    from mesc_reader_app.spike_qc.api_traces import read_traces
    from threading import Event
    r,api,unit,_=repo
    monkeypatch.setattr(client,'open_reader',lambda *args:(None,'unavailable'))
    api.audit.clear()
    with pytest.raises(ConnectionError,match='no JSON pixel fallback'):
        read_traces(unit,r,Event(),'UG',binary_only=True)
    assert not any(c.get('method')=='readRawChannelDataJSON' for c in api.audit)


from test_spike_api_traces import repo


def test_auto_metadata_refresh_never_loads_reference_pixels(qtbot,monkeypatch,tmp_path):
    from mesc_reader_app import femtoapi_source
    from mesc_reader_app.femtoapi_source import FemtoRepository
    from mesc_reader_app.femto_window import FemtoMainWindow
    monkeypatch.setattr(femtoapi_source,'PROJECT_ROOT',tmp_path)
    api=Catalog()
    api.connect=lambda:api
    api.close=lambda:None
    api.inventory=api.catalog
    r=FemtoRepository(lambda:api);r.refresh()
    # Start with no browser selection, to catch automatic selection of a new item.
    w=FemtoMainWindow(repository=r,viewer_only=True);qtbot.addWidget(w)
    w.connection_timer.stop();w.spike_qc_dialog.poll.stop();w.femto_connected=True
    w.set_auto_detection(True)
    monkeypatch.setattr(r,'preview',lambda *a,**k:pytest.fail('Auto catalog must not fetch a reference'))
    api.units['11,0,1']=dict(api.units['11,0,0'],uuid='new',isBeingRecorded=True)
    api.sessions['11,0']['unitHandles'].append([11,0,1])
    w.check_femtoapi();qtbot.waitUntil(lambda:w.probe_worker is None,timeout=5000)
    assert len(w.units)==2 and w.current_unit is None and not w.selected_units()
    assert not w.workers
    # An explicitly selected active target also stays metadata-only.
    target=next(u for u in w.units if u.api_unit_uuid=='new')
    from threading import Event
    assert w.load_unit_for_selection(target,Event()).warnings
    w.close()


def test_discovery_timeout_disconnects_and_sends_no_followup(tmp_path,monkeypatch):
    from mesc_reader_app import femtoapi_source
    from mesc_reader_app.femtoapi_source import FemtoRepository
    monkeypatch.setattr(femtoapi_source,'PROJECT_ROOT',tmp_path)
    api=Catalog();closed=[];api.connect=lambda:api;api.close=lambda:closed.append(True);api.inventory=api.catalog
    r=FemtoRepository(lambda:api);r.refresh()
    def query(*args):api.calls.append(args);raise TimeoutError('simulated stall')
    api.query=query
    with pytest.raises(TimeoutError):r.discover_step()
    assert len(api.calls)==1 and closed==[True] and not r.connected and r.api is None


def test_binary_disconnect_in_auto_has_no_json_pixel_fallback(repo,monkeypatch):
    from mesc_reader_app.femtoapi_binary import client
    from mesc_reader_app.spike_qc.api_traces import read_traces
    from test_spike_binary import FakeBinary
    from threading import Event
    r,api,unit,_=repo
    class Lost(FakeBinary):
        def read_raw(self,*args):raise EOFError('simulated binary loss')
    binary=Lost(api);monkeypatch.setattr(client,'open_reader',lambda *args:(binary,'binary'))
    api.audit.clear()
    with pytest.raises(EOFError):read_traces(unit,r,Event(),'UG',binary_only=True)
    assert binary.closed and not any(c.get('method')=='readRawChannelDataJSON' for c in api.audit)


def test_paced_pending_status_and_qc_priority(qtbot,monkeypatch,tmp_path):
    from mesc_reader_app import femtoapi_source
    from mesc_reader_app.femtoapi_source import FemtoRepository
    from mesc_reader_app.femto_window import FemtoMainWindow
    monkeypatch.setattr(femtoapi_source,'PROJECT_ROOT',tmp_path)
    api=Catalog();clock=[0.];api.connect=lambda:api;api.close=lambda:None;api.inventory=api.catalog
    r=FemtoRepository(lambda:api);r.refresh()
    r.discovery.clock=lambda:clock[0]
    monkeypatch.setattr(femtoapi_source,'monotonic',lambda:clock[0])
    # Establish the session, then simulate a known active recording.
    for _ in range(3):r.discover_step()
    api.units['11,0,0']['isBeingRecorded']=True
    candidate=item('11,0,0',api.units['11,0,0']);r.discovery.defer(candidate)
    r.discover_step(paced=True)
    assert ('getUnitMetadata','11,0,0','BaseUnitMetadata') in api.calls
    assert not r.automatic_ready(candidate)
    clock[0]=1;api.units['11,0,0']['isBeingRecorded']=False;r.discover_step(paced=True)
    assert r.automatic_ready(candidate)
    w=FemtoMainWindow(repository=r,viewer_only=True);qtbot.addWidget(w)
    w.connection_timer.stop();w.spike_qc_dialog.poll.stop();w.femto_connected=True;w.set_auto_detection(True)
    w.spike_qc_dialog.auto.setChecked(True)
    w.spike_qc_dialog.auto_queue=[next(u for h in r.sources.values() for u in h.units if u.api_unit_uuid==candidate.api_unit_uuid)]
    monkeypatch.setattr(w,'start_worker',lambda *a,**k:pytest.fail('Ready QC has priority over metadata'))
    w.check_femtoapi();assert w.probe_worker is None
    w.close()


def test_new_completed_recording_is_discovered_in_one_timer_pass():
    api=Catalog();clock=[0.];d=CompletedDiscovery(api.catalog(),lambda:clock[0])
    # A short trial starts AND finishes between two one-second timer ticks.
    api.sessions['11,0']['unitHandles'].append([11,0,1])
    api.units['11,0,1']=dict(api.units['11,0,0'],uuid='short-trial')
    d.cycle(api)
    assert d.units['11,0,1']['uuid']=='short-trial'
    assert d.ready(item('11,0,1',api.units['11,0,1']))
    assert len(api.calls)==5
    assert ('getUnitMetadata','11,0,0','BaseUnitMetadata') not in api.calls


def test_new_file_and_session_followups_do_not_wait_for_another_tick():
    api=Catalog();api.file.update(handle=[12],sessionHandles=[[12,0]],uuid='new-file')
    api.sessions={'12,0':dict(handle=[12,0],uuid='new-session',unitHandles=[[12,0,0]])}
    api.units={'12,0,0':dict(uuid='new-unit',isBeingRecorded=False,logicalDimSizes=[3,2,10],methodType='multiROIChessboard')}
    original=api.query
    api.query=lambda m,*a:[12] if m=='getFileList' else ('12,0' if m=='getCurrentSession' else original(m,*a))
    d=CompletedDiscovery();d.cycle(api)
    assert d.ready(item('12,0,0',api.units['12,0,0']))


def test_budgeted_cycles_keep_progress_and_timeout_is_not_replayed():
    api=Catalog();d=CompletedDiscovery()
    for _ in range(8):
        before=len(api.calls);d.cycle(api,max_requests=2)
        assert len(api.calls)-before<=2
    assert d.ready(item('11,0,0',api.units['11,0,0']))
    calls=[]
    def lost(*args):calls.append(args);raise TimeoutError('lost reply')
    with pytest.raises(TimeoutError):d.cycle(type('Lost',(),{'query':staticmethod(lost)})())
    assert len(calls)==1


def test_connect_enables_refresh_and_timer_finds_new_recording(qtbot,monkeypatch,tmp_path):
    from mesc_reader_app import femtoapi_source
    from mesc_reader_app.femtoapi_source import FemtoRepository
    from mesc_reader_app.femto_window import FemtoMainWindow
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QPushButton,QCheckBox
    monkeypatch.setattr(femtoapi_source,'PROJECT_ROOT',tmp_path)
    api=Catalog();api.connect=lambda:api;api.close=lambda:None;api.inventory=api.catalog
    r=FemtoRepository(lambda:api)
    w=FemtoMainWindow(repository=r,viewer_only=True);qtbot.addWidget(w);w.spike_qc_dialog.poll.stop()
    monkeypatch.setattr(w,'load_unit_for_selection',lambda unit,cancel:unit)  # no image reads in this discovery test
    w.connect_femtoapi()
    qtbot.waitUntil(lambda:w.femto_connected and w.femto_worker is None and not w.workers,timeout=5000)
    assert w.completed_auto_enabled and not w.background_api_hold
    assert w.connection_timer.interval()==1000 and w.connection_timer.timerType()==Qt.TimerType.PreciseTimer
    assert 'Refresh' not in {b.text() for b in w.findChildren(QPushButton)}
    assert 'Auto' not in {b.text() for b in w.findChildren(QCheckBox)}
    api.sessions['11,0']['unitHandles'].append([11,0,1])
    api.units['11,0,1']=dict(api.units['11,0,0'],uuid='added-between-ticks')
    qtbot.waitUntil(lambda:any(u.api_unit_uuid=='added-between-ticks' for u in w.units),timeout=2500)
    qtbot.waitUntil(lambda:not w.workers,timeout=2500)
    w.disconnect_femtoapi();assert w.background_api_hold and not w.units
    w.close()


def test_slow_metadata_pass_resumes_unsent_requests_instead_of_restarting():
    api=Catalog();clock=[0.];d=CompletedDiscovery(clock=lambda:clock[0]);original=api.query
    def delayed(*args):
        clock[0]+=.3
        return original(*args)
    api.query=delayed
    d.cycle(api)
    assert len(api.calls)==3  # .9s budget reached; next request was not sent
    d.cycle(api)
    assert len(api.calls)==5 and d.ready(item('11,0,0',api.units['11,0,0']))
    assert sum(c[0]=='getFileList' for c in api.calls)==1


def test_metadata_skips_locked_reader_but_not_local_cpu_jobs(qtbot,monkeypatch,tmp_path):
    from mesc_reader_app import femtoapi_source
    from mesc_reader_app.femtoapi_source import FemtoRepository
    from mesc_reader_app.femto_window import FemtoMainWindow
    from threading import Thread,Event
    monkeypatch.setattr(femtoapi_source,'PROJECT_ROOT',tmp_path)
    api=Catalog();api.connect=lambda:api;api.close=lambda:None;api.inventory=api.catalog
    r=FemtoRepository(lambda:api);r.refresh()
    locked=Event();release=Event()
    def reader():
        with r.lock:locked.set();release.wait(5)
    thread=Thread(target=reader);thread.start();assert locked.wait(1)
    try:assert r.discover_if_idle() is None and not api.calls
    finally:release.set();thread.join(2)
    w=FemtoMainWindow(repository=r,viewer_only=True);qtbot.addWidget(w)
    w.connection_timer.stop();w.spike_qc_dialog.poll.stop();w.femto_connected=True;w.set_auto_detection(True)
    local_cpu_job=object();w.workers.add(local_cpu_job)
    try:
        w.check_femtoapi();qtbot.waitUntil(lambda:w.probe_worker is None,timeout=5000)
        assert ('getSessionMetadata','11,0') in api.calls
    finally:w.workers.discard(local_cpu_job);w.close()
