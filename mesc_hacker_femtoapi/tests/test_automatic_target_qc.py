"""New completed targets remain analyzable with permanently active old entries."""
from copy import deepcopy
import numpy as np
import pytest
from mesc_reader_app.femtoapi_discovery import CompletedDiscovery
from mesc_reader_app.femtoapi_source import FemtoRepository
from mesc_reader_app.femto_window import FemtoMainWindow
from test_completed_discovery import Catalog,item
from test_spike_api_traces import TwoChannelAPI,repo
from test_catalog_state_qc import stopped_timers


def test_discovery_readiness_scopes_state_to_target_file_and_session():
    api=Catalog()
    for n in (67,81,83):
        api.units[f'11,0,{n}']=dict(api.units['11,0,0'],uuid=f'old-{n}',isBeingRecorded=True)
        api.sessions['11,0']['unitHandles'].append([11,0,n])
    d=CompletedDiscovery(api.catalog());d.cycle(api)
    target=item('11,0,0',api.units['11,0,0'])
    d.files['12']=None;d.sessions['12,0']=None
    assert d.ready(target) and d.validate_session(api,target)
    assert all(d.units[f'11,0,{n}']['isBeingRecorded'] is True for n in (67,81,83))
    for n in (67,81,83):assert not d.ready(item(f'11,0,{n}',api.units[f'11,0,{n}']))


@pytest.mark.parametrize('change',['session_uuid','target_removed','wrong_handle','target_uuid','active_target','provisional_target'])
def test_admission_keeps_exact_target_identity_and_completion_checks(change):
    api=Catalog();d=CompletedDiscovery(api.catalog());d.cycle(api)
    target=item('11,0,0',api.units['11,0,0'])
    if change=='session_uuid':api.sessions['11,0']['uuid']='replaced'
    if change=='target_removed':api.sessions['11,0']['unitHandles']=[]
    if change=='wrong_handle':api.sessions['11,0']['handle']=[12,0]
    if change in ('target_uuid','active_target','provisional_target'):
        if change=='target_uuid':api.units['11,0,0']['uuid']='replaced'
        if change=='active_target':api.units['11,0,0']['isBeingRecorded']=True
        if change=='provisional_target':api.units['11,0,0']['logicalDimSizes']=[4,2,1]
        d.accept(('getUnitMetadata','11,0,0','BaseUnitMetadata'),api.units['11,0,0'])
    assert not d.validate_session(api,target)


def test_sibling_and_session_timestamp_changes_do_not_defeat_target_admission():
    api=Catalog();d=CompletedDiscovery(api.catalog());d.cycle(api)
    api.sessions['11,0'].update(modificationTime='new',unitHandles=[[11,0,0],[11,0,1]])
    assert d.validate_session(api,item('11,0,0',api.units['11,0,0']))
    assert [11,0,1] in d.sessions['11,0']['unitHandles']


class CompletionAPI(TwoChannelAPI):
    def __init__(self,path):
        super().__init__(path)
        self.pixels=(1000+np.random.default_rng(3).integers(0,5,(600,3,4))).astype('uint16')
        self.pixels[250:254]-=100
        self.base.update(uuid='new-84',isBeingRecorded=True,logicalDimSizes=[4,3,600],zDim=600)
        self.current={f'11,0,{n}':dict(self.base,uuid=f'old-{n}') for n in (67,81,83)}
    def inventory(self):
        return [dict(metadata=deepcopy(self.file),sessions=[self.session()],
                     units=[dict(handle=h,base=deepcopy(b)) for h,b in self.current.items()])]
    def session(self):return dict(handle=[11,0],uuid='session',unitHandles=[list(map(int,h.split(','))) for h in self.current])
    def unit_metadata(self,handle,key):
        if handle=='11,0,84':return super().unit_metadata('11,0,2',key)
        if handle in self.current:
            assert key=='BaseUnitMetadata','No old-unit pixels or scientific metadata may be read'
            return deepcopy(self.current[handle])
        return super().unit_metadata(handle,key)
    def query(self,method,*args):
        if method=='getSessionMetadata':return self.session()
        return super().query(method,*args)


def test_real_gui_discovery_to_automatic_binary_qc_despite_three_old_flags(qtbot,monkeypatch,tmp_path):
    from mesc_reader_app import femtoapi_source,femtoapi_transport
    from mesc_reader_app.femtoapi_binary import client
    monkeypatch.setattr(femtoapi_source,'PROJECT_ROOT',tmp_path);monkeypatch.setattr(femtoapi_transport,'PROJECT_ROOT',tmp_path)
    api=CompletionAPI(tmp_path/'NATIVE_DO_NOT_OPEN.mesc');r=FemtoRepository(lambda:api);holder=r.refresh()[0]
    w=FemtoMainWindow(r,viewer_only=True);qtbot.addWidget(w);stopped_timers(w)
    w.femto_connected=True;w.units=holder.units
    w.snapshots=[holder];w.snapshot_by_source={holder.source:holder};w.file_units={holder.source:holder.units}
    d=w.spike_qc_dialog;d.tracker.stable_seconds=0;d.auto.setChecked(True);d.pending=False
    reads=[];closed=[]
    class Binary:
        def read_raw(self,handle,origin,counts,dtype):
            assert handle=='11,0,84,0';reads.append(handle)
            x,y,z=origin;dx,dy,dz=counts
            return api.pixels[z:z+dz,y:y+dy,x:x+dx].reshape(-1).copy()
        def query(self,method,*args):return dict(result=api.unit_metadata(*args) if method=='getUnitMetadata' else api.query(method,*args))
        def close(self):closed.append(True)
    monkeypatch.setattr(client,'open_reader',lambda *a:(Binary(),'binary'))
    from test_spike_qc import settings
    monkeypatch.setattr(d,'settings',lambda:dict(settings(),channel='UG'))
    results=[];receive=d.receive
    def received(output):results.append(output);receive(output)
    monkeypatch.setattr(d,'receive',received)
    api.current['11,0,84']=api.base
    def discover():
        w.check_femtoapi();qtbot.waitUntil(lambda:w.probe_worker is None and not w.workers,timeout=5000)
    discover();d.tick()
    assert not d.worker and not reads  # The new target itself is still active.
    api.base['isBeingRecorded']=False;discover();d.tick()
    qtbot.waitUntil(lambda:d.worker is None,timeout=5000)
    assert len(results)==1 and reads and closed,(d.status.text(),d.pending,w.background_api_hold,list(r.discovery.units))
    np.testing.assert_array_equal(results[0]['input_recording'].values[:,0],api.pixels.mean(axis=(1,2))*2-10)
    assert d.table.rowCount()==1 and d.output is not None and 'QC complete' in d.status.text()
    assert not any(a['method']=='readRawChannelDataJSON' for a in api.audit)
    assert all(b['isBeingRecorded'] is True for h,b in api.current.items() if h!='11,0,84')
    d.tick();assert len(results)==1 and not d.worker and 'last result ready' in d.status.text()
    w.close()


def test_nonready_queue_head_cannot_starve_completed_target(qtbot,monkeypatch):
    from test_spike_qc import unit
    w=FemtoMainWindow(viewer_only=True);qtbot.addWidget(w);stopped_timers(w)
    w.femto_connected=True;w.repository.connected=True;w.background_api_hold=False
    d=w.spike_qc_dialog;d.auto.setChecked(True);d.pending=False
    first=unit('unfinished',True);second=unit('complete',False);second.api_handle='1,0,2'
    w.units=[first,second];d.auto_queue=[first,second]
    d.tracker.seen.add(d.tracker.key(second));d.tracker.armed=True
    monkeypatch.setattr(w.repository,'automatic_ready',lambda u:u.api_unit_uuid=='complete')
    loaded=[];monkeypatch.setattr(d,'load_unit',lambda u,**k:loaded.append(u.api_unit_uuid))
    d.tick();assert loaded==['complete'] and d.auto_queue==[first]
    d.auto_queue.append(second)
    monkeypatch.setattr(w,'start_worker',lambda *a,**k:pytest.fail('Ready queued target takes priority'))
    w.check_femtoapi();assert w.probe_worker is None
    w.close()


def test_fresh_active_target_still_rejected_before_automatic_pixels(repo,qtbot,monkeypatch):
    from mesc_reader_app.femtoapi_binary import client
    r,api,u,_=repo;api.base['isBeingRecorded']=True
    w=FemtoMainWindow(r,viewer_only=True);qtbot.addWidget(w);stopped_timers(w)
    w.femto_connected=True;w.set_auto_detection(True)
    monkeypatch.setattr(r,'validate_automatic_read',lambda *a:None) # Simulate state changing after admission.
    monkeypatch.setattr(client,'open_reader',lambda *a:pytest.fail('No active target pixels'))
    d=w.spike_qc_dialog;d.load_unit(u,automatic=True)
    qtbot.waitUntil(lambda:d.worker is None,timeout=5000)
    assert d.output is None and 'Waiting for' in d.status.text() and d.auto_attempts[d.tracker.key(u)]==1
    assert not any(a['method']=='readRawChannelDataJSON' for a in api.audit)
    w.close()
