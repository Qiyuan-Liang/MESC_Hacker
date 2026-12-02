"""Mandatory: Do not modify ANY existing MES program, code, or installation file.
Synthetic safety/GUI tests only; no real MES connection or hardware calls.
"""
import json
import subprocess
from threading import Event
from types import SimpleNamespace

import pytest
from control_v5.gui import ZControlDialog, _backend


def snapshot():
    return dict(objectiveUm=-12000.,fastZUm=0.,sumUm=-12000.,objectiveMinUm=-48000.,
                objectiveMaxUm=0.,fastZMinUm=-1000.,fastZMaxUm=1000.,stopped=True,state="Stopped",pmtOff=True)


@pytest.fixture
def control(tmp_path,monkeypatch):
    monkeypatch.setattr(_backend,"ROOT",tmp_path)
    monkeypatch.setattr(_backend,"NATIVE_START_INTERLOCK",tmp_path/'unresolved_native.json')
    calls=[]
    def runner(entry):
        request=json.loads((entry.parent/"request.json").read_text())
        calls.append(request)
        reply=dict(id=request["id"],ok=True,snapshot=snapshot(),token="test-token",pending=[],uncertain=False,
                   preparedPlan=[],lastResult=[])
        if request["command"]=="prepare_stack":
            reply["preparedPlan"]=dict(id=request["id"],requested=request["parameters"])
        (entry.parent/"reply.json").write_text(json.dumps(reply))
        return SimpleNamespace(stdout="",stderr="",returncode=0)
    c=_backend.MesController(runner)
    c.connect()
    return c,calls


@pytest.mark.parametrize("args",[(0,float("nan"),21,1),(999,5,21,1),(-1001,5,21,1),
    (0,5,22,1),(0,5,True,1),(0,5,21,True),(0,0,21,1),(0,5,21,51)])
def test_bad_stack_never_dispatched(control,args):
    c,calls=control
    with pytest.raises(ValueError):c.prepare_stack(*args)
    assert len(calls)==1


def test_generated_request_is_a_unique_function_not_a_callback_workspace_script(control):
    c,calls=control
    entries=list(c.last_directory.glob('mesbridge_*.m'))
    assert len(entries)==1
    entry=entries[0];source=entry.read_text()
    assert f'function {entry.stem}()' in source and source.rstrip().endswith('end')
    assert "mesz5RequestFile = '" in source and 'assignin' not in source
    assert entry.stem=='mesbridge_'+calls[-1]['id']


@pytest.mark.parametrize('wrong_id',[False,True])
def test_native_event_completion_uses_one_owned_wait_not_status_polling(control,wrong_id):
    c,calls=control
    c.native_stack_event_wait=True
    c.reply=dict(pending=dict(id='owned',kind='acquisition',command='start_stack'))
    def runner(entry):
        q=json.loads((entry.parent/'request.json').read_text());calls.append(q)
        assert q['command']=='wait_native_stack' and q['parameters']==dict(operationId='owned')
        reply=dict(id=q['id'],ok=True,snapshot=snapshot(),pending=[],uncertain=False,
                   lastResult=dict(id='other' if wrong_id else 'owned',finished=True))
        (entry.parent/'reply.json').write_text(json.dumps(reply))
        return SimpleNamespace(stdout='',stderr='',returncode=0)
    c._runner=runner
    if wrong_id:
        with pytest.raises(_backend.OutcomeUnknown,match='exact stopped'):c.wait()
        assert c.unknown
    else:assert c.wait()['lastResult']['id']=='owned'
    assert [q['command'] for q in calls]==['connect','wait_native_stack']


@pytest.mark.parametrize('retained',[False,True])
def test_new_native_dispatcher_cannot_bypass_retained_legacy_owner(tmp_path,monkeypatch,retained):
    monkeypatch.setattr(_backend,'ROOT',tmp_path);calls=[]
    def runner(entry):
        q=json.loads((entry.parent/'request.json').read_text());calls.append((q['command'],entry.read_text()))
        reply=dict(id=q['id'],ok=True,snapshot=snapshot(),pending=[],uncertain=False)
        if q['command']=='inspect_readiness' and retained:reply['originUm']=-100
        if q['command']=='connect':reply['token']='new-owner'
        (entry.parent/'reply.json').write_text(json.dumps(reply))
        return SimpleNamespace(stdout='',stderr='',returncode=0)
    c=_backend.MesController(runner,dispatcher_name='mes_native_stack_1222.m')
    if retained:
        with pytest.raises(_backend.OutcomeUnknown,match='previous native-stack owner'):c.connect()
        assert not c.token and len(calls)==1
    else:assert c.connect()['token']=='new-owner' and len(calls)==2
    assert calls[0][0]=='inspect_readiness' and 'mes_native_stack_1132.m' in calls[0][1]
    assert c.dispatcher_name=='mes_native_stack_1222.m'


def test_missing_reply_exposes_native_error_without_resending(control):
    c,calls=control;attempts=[]
    def rejected(entry):
        attempts.append(entry)
        return SimpleNamespace(stdout='',stderr='Attempt to add a variable to a static workspace.',returncode=1)
    c._runner=rejected
    with pytest.raises(_backend.OutcomeUnknown,match='static workspace'):c.focus_relative('objective',1)
    with pytest.raises(_backend.OutcomeUnknown):c.focus_relative('objective',1)
    assert len(attempts)==1


def test_no_implicit_plan_adoption_or_repeat(control):
    c,calls=control
    with pytest.raises(_backend.ControlError,match="Apply"):c.start_stack()
    assert len(calls)==1
    c.prepare_stack(-50,5,21)
    assert c.prepared_plan_id==calls[-1]["id"]
    c.focus_relative("ao",1)
    assert c.prepared_plan_id is None
    assert len({r["id"] for r in calls})==len(calls)


def test_call_timeout_never_retries_or_allows_motion(control):
    c,calls=control
    def timeout(entry):
        calls.append("timeout")
        raise subprocess.TimeoutExpired("test",20)
    c._runner=timeout
    with pytest.raises(_backend.OutcomeUnknown):c.focus_relative("objective",1)
    with pytest.raises(_backend.OutcomeUnknown):c.focus_relative("objective",1)
    assert calls.count("timeout")==1 and c.unknown


def test_match_readiness_check_creates_no_control_token(control):
    existing, calls = control

    def runner(entry):
        request = json.loads((entry.parent / "request.json").read_text())
        calls.append(request)
        assert request["command"] == "inspect_readiness" and not request["token"]
        reply = dict(id=request["id"], ok=True, attempted=False, snapshot=snapshot())
        (entry.parent / "reply.json").write_text(json.dumps(reply))
        return SimpleNamespace(stdout="", stderr="", returncode=0)

    probe = _backend.MesController(runner, dispatcher_name="mes_live_match_dispatch_1114.m")
    try:
        assert probe.inspect_readiness()["snapshot"]["stopped"]
        assert not probe.token and existing.token == "test-token"
        with pytest.raises(_backend.ControlError, match="Connect to the existing MES"):
            probe.capture()
    finally:
        probe.close()
    assert [request["command"] for request in calls] == ["connect", "inspect_readiness"]


def test_owned_stack_status_timeout_stops_polling_and_blocks_commands(control):
    controller, _ = control
    controller.reply.update(pending=dict(id="owned-stack", kind="acquisition"))
    commands = []

    def runner(entry):
        request = json.loads((entry.parent / "request.json").read_text())
        commands.append(request["command"])
        raise subprocess.TimeoutExpired("test", 20)

    controller._runner = runner
    with pytest.raises(_backend.MatlabCallTimeout, match="Check MES for dialogs or a crash"):
        controller.wait(interval=0)
    audit = json.loads((controller.last_directory / "transport_timeout.json").read_text())
    assert audit["pendingOperationId"] == "owned-stack" and not audit["actionResent"]
    with pytest.raises(_backend.OutcomeUnknown):
        controller.stop_owned()
    with pytest.raises(_backend.OutcomeUnknown):
        controller.focus_relative("objective", 1)
    assert commands == ["status"]


@pytest.mark.parametrize('same',[True,False])
def test_only_missing_status_can_reconcile_once_without_repeating_action(control,same):
    c,calls=control;operation='pinned-operation'
    c.reply=dict(pending=dict(id=operation));count=[]
    def status_runner(entry):
        request=json.loads((entry.parent/'request.json').read_text());count.append(request['command'])
        if len(count)==2:
            reply=dict(id=request['id'],ok=True,pending=[],uncertain=False,snapshot=snapshot(),lastResult=dict(id=operation if same else 'different'))
            (entry.parent/'reply.json').write_text(json.dumps(reply))
        return SimpleNamespace(stdout='',stderr='',returncode=0)
    c._runner=status_runner
    if same:assert c.wait(interval=0)['lastResult']['id']==operation
    else:
        with pytest.raises(_backend.OutcomeUnknown,match='same owned'):c.wait(interval=0)
        assert c.unknown
    assert count==['status','status']


@pytest.mark.parametrize('finish_current',[False,True])
def test_match_cancel_uses_the_pinned_acquisition_cancellation_policy(control,finish_current):
    controller, _ = control
    pending = dict(id='owned-stack', kind='acquisition', finishCurrentOnCancel=finish_current)
    controller.reply = dict(pending=pending)
    cancel = Event()
    cancel.set()
    observed = []

    def runner(entry):
        request = json.loads((entry.parent / 'request.json').read_text())
        command = request['command']
        observed.append(command)
        finished = command == 'status' and (len(observed)>1 if finish_current else 'stop' in observed)
        reply = dict(id=request['id'], ok=True, uncertain=False,
                     pending=[] if finished else pending,
                     snapshot=dict(snapshot(), stopped=finished))
        (entry.parent / 'reply.json').write_text(json.dumps(reply))
        return SimpleNamespace(stdout='', stderr='')

    controller._runner = runner
    assert controller.wait(interval=0, cancel=cancel)['snapshot']['stopped']
    assert observed == (['status','status'] if finish_current else ['status','stop','status'])


@pytest.mark.parametrize('terminal_id', ['owned-stack', 'other-stack'])
@pytest.mark.parametrize('error', [
    'MESZ5:Readback: Incoherent focus readback.',
    'MATLAB:class:InvalidHandle: Invalid or deleted object.',
])
def test_transient_status_is_rechecked_for_the_same_owned_stack(control, terminal_id, error):
    controller, _ = control
    controller.dispatcher_name = 'mes_live_match_dispatch_1114.m'
    pending = dict(id='owned-stack', kind='acquisition', command='start_stack', observedRunning=True)
    controller.reply = dict(pending=pending)
    commands = []

    def runner(entry):
        request = json.loads((entry.parent / 'request.json').read_text())
        commands.append(request['command'])
        reply = dict(id=request['id'], uncertain=False)
        if len(commands) == 1:
            reply.update(ok=False, error=error, pending=pending, attempted=False)
        else:
            reply.update(ok=True, pending=[], snapshot=snapshot(), lastResult=dict(id=terminal_id))
        (entry.parent / 'reply.json').write_text(json.dumps(reply))
        return SimpleNamespace(stdout='', stderr='')

    controller._runner = runner
    if terminal_id == pending['id']:
        assert controller.wait(interval=0)['lastResult']['id'] == terminal_id
    else:
        with pytest.raises(_backend.OutcomeUnknown, match='same stack'):
            controller.wait(interval=0)
    assert commands == ['status', 'status']


@pytest.mark.parametrize('running, expected_checks', [(False, 1), (True, 2)])
def test_invalid_handle_never_rechecks_an_unobserved_stack_or_loops(control, running, expected_checks):
    controller, _ = control
    controller.dispatcher_name = 'mes_live_match_dispatch_1114.m'
    pending = dict(id='owned-stack', kind='acquisition', command='start_stack', observedRunning=running)
    controller.reply = dict(pending=pending)
    commands = []

    def runner(entry):
        request = json.loads((entry.parent / 'request.json').read_text())
        commands.append(request['command'])
        reply = dict(id=request['id'], ok=False, pending=pending, attempted=False, uncertain=False,
                     error='MATLAB:class:InvalidHandle: Invalid or deleted object.')
        (entry.parent / 'reply.json').write_text(json.dumps(reply))
        return SimpleNamespace(stdout='', stderr='')

    controller._runner = runner
    with pytest.raises(_backend.ControlError, match='InvalidHandle'):
        controller.wait(interval=0)
    assert commands == ['status'] * expected_checks


def test_no_queued_commands(control):
    c,calls=control
    c._lock.acquire()
    try:
        with pytest.raises(_backend.ControlError,match="not queued"):c.focus_relative("ao",1)
    finally:c._lock.release()
    assert len(calls)==1


def test_finished_capture_with_external_focus_change_requires_explicit_reconciliation(control):
    c,calls=control
    operation='owned-completed-frame'
    c.reply=dict(pending=dict(id=operation))
    def status_runner(entry):
        request=json.loads((entry.parent/'request.json').read_text());calls.append(request)
        reply=dict(id=request['id'],ok=True,uncertain=True,snapshot=snapshot(),
            pending=dict(id=operation,externalFocusChangeObserved=True,nativeCaptureFinished=True))
        (entry.parent/'reply.json').write_text(json.dumps(reply))
        return SimpleNamespace(stdout='',stderr='',returncode=0)
    c._runner=status_runner;observations=[]
    reply=c.wait(interval=0,on_status=observations.append)
    assert reply['pending']['id']==operation and c.unknown and len(observations)==1
    with pytest.raises(_backend.OutcomeUnknown):c.capture()
    assert [r['command'] for r in calls]==['connect','status']


def test_one_local_control_owner_and_close_releases_lease(control):
    c,_=control
    other=_backend.MesController()
    c._uses_real_transport=True
    c._claim()
    try:
        with pytest.raises(_backend.ControlError,match="Another Z-control"):other._claim()
    finally:c.close()
    other._claim()
    other.close()


def test_uncertain_stop_is_not_resent(control):
    c,calls=control
    def timeout(entry):
        calls.append("stop-timeout")
        raise subprocess.TimeoutExpired("test",180)
    c._runner=timeout
    with pytest.raises(_backend.OutcomeUnknown):c.stop_owned()
    with pytest.raises(_backend.OutcomeUnknown,match="already requested"):c.stop_owned()
    assert calls.count("stop-timeout")==1


def test_gui_single_connection_no_arm_checkboxes(qtbot,control):
    c,calls=control
    w=ZControlDialog(controller=c,auto_connect=False)
    qtbot.addWidget(w)
    w.receive(c.reply)
    w.timer.stop()
    w.update_enabled()
    assert not w.connect_button.isVisible()
    assert w.plus.isEnabled() and not w.start_button.isEnabled()
    w.prepare()
    qtbot.waitUntil(lambda:w.job is None,timeout=5000)
    w.timer.stop()
    assert w.start_button.isEnabled()
    w.layers.setValue(20)
    assert not w.start_button.isEnabled()
    from PySide6.QtWidgets import QCheckBox
    assert not w.findChildren(QCheckBox)
    w.close()


def test_external_focus_change_invalidates_prepared_start(qtbot,control):
    c,calls=control
    w=ZControlDialog(controller=c,auto_connect=False)
    qtbot.addWidget(w)
    w.receive(c.reply);w.timer.stop();w.prepare()
    qtbot.waitUntil(lambda:w.job is None,timeout=5000)
    reply=dict(c.reply);reply["snapshot"]=dict(snapshot(),objectiveUm=-11999.)
    w.receive(reply);w.timer.stop();w.update_enabled()
    assert not w.start_button.isEnabled() and c.prepared_plan_id is None
    w.close()


def test_foreign_or_incomplete_unit_never_used_for_match(control):
    c,_=control
    c.acquisition_context=dict(operationId="wanted",session="11,0",units={})
    for result in [dict(id="other",finished=True,taskClass="AOZStackTask",error=""),
                   dict(id="wanted",finished=False,taskClass="AOZStackTask",error="")]:
        with pytest.raises(_backend.ControlError):c.verify_stack_result(result)


def test_gui_busy_and_uncertain_disable_motion(qtbot,control):
    c,_=control
    w=ZControlDialog(controller=c,auto_connect=False)
    qtbot.addWidget(w)
    reply=dict(c.reply,pending=dict(kind="acquisition",id="owned"))
    w.receive(reply);w.timer.stop();w.update_enabled()
    assert not w.plus.isEnabled() and w.stop_button.isEnabled()
    c.unknown=True
    w.receive(dict(c.reply,pending=[]));w.timer.stop();w.update_enabled()
    assert not w.plus.isEnabled()
    w.close()


def test_terminal_status_is_logged_once(qtbot,control):
    c,_=control
    w=ZControlDialog(controller=c,auto_connect=False)
    qtbot.addWidget(w)
    w.active_operation="owned"
    reply=dict(c.reply,lastResult=dict(id="owned",status="task_finished",stopReason="Finished"))
    w.receive(reply);w.receive(reply);w.timer.stop()
    assert w.log.toPlainText().count("Terminal result:")==1
    w.close()


@pytest.mark.parametrize("changed",[False,True])
def test_background_read_keeps_controls_live_and_click_is_once_or_discarded(qtbot,control,changed):
    c,calls=control
    release=Event()
    original=c._runner
    def slow_read(entry):
        request=json.loads((entry.parent/"request.json").read_text())
        if request["command"]=="status":
            assert release.wait(3)
        process=original(entry)
        if changed and request["command"]=="status":
            path=entry.parent/"reply.json"
            reply=json.loads(path.read_text())
            reply["snapshot"]["objectiveUm"]+=1
            path.write_text(json.dumps(reply))
        return process
    c._runner=slow_read
    w=ZControlDialog(controller=c,auto_connect=False)
    qtbot.addWidget(w)
    w.receive(c.reply);w.timer.stop();w.refresh()
    assert w.plus.isEnabled() and w.layers.isEnabled()
    w.jog(1)
    assert w.waiting_intent is not None and not w.plus.isEnabled()
    w.jog(1) # A second click never becomes a second pending action.
    release.set()
    qtbot.waitUntil(lambda:w.job is None and w.waiting_intent is None,timeout=5000)
    w.timer.stop()
    motions=[q for q in calls if q["command"]=="focus"]
    assert len(motions)==(0 if changed else 1)
    if changed:assert "NOT sent" in w.log.toPlainText()
    w.close()


def test_match_workspace_open_is_readonly_and_does_not_attach_microscope(qtbot,control,monkeypatch):
    from control_v5 import gui as z_control
    from mesc_reader_app.femto_window import FemtoMainWindow
    c,calls=control
    monkeypatch.setattr(z_control,"MesController",lambda:c)
    w=FemtoMainWindow()
    qtbot.addWidget(w)
    monkeypatch.setattr(w,"update_femto_state",lambda:None)
    w.match_fov_button.setEnabled(True)
    unit=SimpleNamespace(title="pinned reference",api_handle="12,0,3",method=-1)
    w.current_unit=unit
    w.units=[unit,SimpleNamespace(title='target stack',api_handle='12,0,0',method=2)]
    w.match_fov()
    d=w.matching_dialog
    w.connection_timer.stop()
    assert d.reference_unit is unit
    assert d.job is None and d.stack_combo.currentData()=='12,0,0'
    assert not hasattr(w,'z_control_dialog') and len(calls)==1
    d.close();w.current_unit=None;w.units=[];w.close()


def test_z_control_reopens_with_read_only_attach(qtbot,control):
    c,calls=control
    d=ZControlDialog(controller=c)
    qtbot.addWidget(d);d.show()
    qtbot.waitUntil(lambda:d.job is None and d.connected,timeout=5000)
    d.timer.stop();d.close()
    d.show()
    qtbot.waitUntil(lambda:d.job is None and d.connected,timeout=5000)
    d.timer.stop()
    assert all(call["command"] in {"connect","status"} for call in calls)
    d.close()


def test_main_viewer_cannot_close_over_an_unresolved_match_owner(qtbot):
    from mesc_reader_app.femto_window import FemtoMainWindow
    w=FemtoMainWindow();qtbot.addWidget(w)
    w.connection_timer.stop()
    refused=[]
    w.matching_dialog=SimpleNamespace(job=None,close=lambda:refused.append(True) or False)
    assert not w.close()
    assert refused and 'unresolved' in w.status.text()
    w.matching_dialog=None;w.close()


@pytest.mark.parametrize("bad",[None,"file","mode","spacing","nan_spacing","coordinates","channels","dimensions"])
def test_exact_stack_metadata_required_before_match(control,monkeypatch,bad):
    c,_=control
    base=dict(uuid="new-unit",isBeingRecorded=False,methodType="zStack",zMode="fast",logicalDimSizes=[4,3,3],pixelSizeZ=[2.],minZ=0.,maxZ=4.)
    viewport=dict(viewports=[dict(geomTransTransl=[0.,0.,-12000.])])
    channels=dict(channels=[dict(name="UG"),dict(name="UR")])
    file_uuid="file-uuid"
    if bad=="file":file_uuid="reused-file"
    if bad=="mode":base["zMode"]="slow"
    if bad=="spacing":base["pixelSizeZ"]=[5.]
    if bad=="nan_spacing":base["pixelSizeZ"]=[float("nan")]
    if bad=="coordinates":viewport["viewports"][0]["geomTransTransl"][2]=float("nan")
    if bad=="channels":channels["channels"].pop()
    if bad=="dimensions":base["logicalDimSizes"][2]=21
    class API:
        def connect(self):return self
        def close(self):pass
        def query(self,method,*args):
            assert method=="getFileMetadata"
            return dict(uuid=file_uuid,path="DO NOT OPEN THIS NATIVE SOURCE")
        def unit_metadata(self,unit,item):
            assert unit=="11,0,7"
            return dict(BaseUnitMetadata=base,ReferenceViewport=viewport,ChannelInfo=channels)[item]
    reader=SimpleNamespace(ReadOnlyFemtoAPI=API,validate_recording=lambda b:tuple(b["logicalDimSizes"]))
    monkeypatch.setattr(c,"_reader",lambda:reader)
    c.acquisition_context=dict(operationId="owned",session="11,0",fileId="11",fileUuid="file-uuid",units={"11,0,6":"old"})
    result=dict(id="owned",finished=True,error="",taskClass="AOZStackTask",unitHandle=[11,0,7],stopReason="Finished",
        plan=dict(requested=dict(layers=3,stepUm=2),effective=dict(pixelNumberX=4,pixelNumberY=3,channels=["UG","UR"],firstCenter=[0,0,-12000])))
    (_backend.ROOT/"runtime"/"operation_owned").mkdir(parents=True)
    if bad:
        with pytest.raises((ValueError,_backend.ControlError)):c.verify_stack_result(result,download=False)
        assert not (_backend.ROOT/"runtime"/"operation_owned"/"verified_api_result.json").exists()
    else:
        verified=c.verify_stack_result(result,download=False)
        assert verified["sourceUnit"]=="11,0,7" and verified["nativeFileOpened"] is False
