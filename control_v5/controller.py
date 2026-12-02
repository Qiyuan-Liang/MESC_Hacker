"""Project-only MES controller for the GUI and future Match FOV calls.

Mandatory: Do not modify ANY existing MES program, code, or installation file.
Attaches only to existing R2020b via COM. No action retries, MATLAB startup,
timers, foreground MATLAB polling loop, hardware driver or native-file handle.
"""
from __future__ import annotations

import argparse
import json
import math
import os
from pathlib import Path
import subprocess
import threading
import time
import uuid
import importlib.util

ROOT = Path(__file__).resolve().parent
POWERSHELL = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32/WindowsPowerShell/v1.0/powershell.exe"
NATIVE_START_INTERLOCK = ROOT / 'runtime/NATIVE_START_UNRESOLVED.json'
LIVE_MATCH_DISPATCHERS = {'mes_live_match_dispatch.m', 'mes_live_match_dispatch_1114.m', 'mes_live_readout_dispatch.m','mes_live_readout_1132.m','mes_live_readout_1133.m','mes_live_readout_1134.m','mes_live_readout_1217.m','mes_native_stack_1132.m','mes_native_stack_1222.m'}


class ControlError(RuntimeError):
    pass


class OutcomeUnknown(ControlError):
    pass


class MatlabCallTimeout(OutcomeUnknown):
    pass


def assert_native_start_resolved():
    """No new hardware owner while an exact native start remains unresolved."""
    if not NATIVE_START_INTERLOCK.is_file():return
    try:
        incident = json.loads(NATIVE_START_INTERLOCK.read_text(encoding='utf-8'))
    except (ValueError, OSError):
        incident = {}
    if not isinstance(incident, dict):
        incident = {}
    if incident.get('resolved') is True:
        return
    if incident.get('requiresNativeSessionRetirement') is True:
        from control_v5.verify_retired_match_owner import verify_retirement

        try:
            verify_retirement(NATIVE_START_INTERLOCK, root=ROOT, powershell=POWERSHELL)
            return
        except (ValueError, OSError, RuntimeError, subprocess.SubprocessError) as exc:
            raise OutcomeUnknown('Previous Match FOV is still held. ' + str(exc)) from exc
    raise OutcomeUnknown('A native start is unresolved. Resolve its MES dialog and reconcile the exact task before connecting another controller. '+str(NATIVE_START_INTERLOCK))


def finite(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValueError("A finite number is required")
    return float(value)


def stack_plan(start_fast_z_um, step_um, layers, average=1):
    start, step = finite(start_fast_z_um), finite(step_um)
    if isinstance(layers, bool) or int(layers) != layers or not 2 <= layers <= 1001:
        raise ValueError("Use 2..1001 planes")
    if isinstance(average, bool) or int(average) != average or not 1 <= average <= 50:
        raise ValueError("Use an integer average of 1..50")
    span = (layers - 1) * step
    if step < 0.1 or not 0 < span <= 100.000001 or start < -1000 or start + span > 1000:
        raise ValueError("AO stack must span at most 100 µm and remain within ±1000 µm")
    return dict(startFastZUm=start, stepUm=step, layers=int(layers), average=int(average))


class MesController:
    """Serial, synchronous backend; GUI runs calls in a worker thread.

    A single call never retries. status() only reads/reconciles, never moves.
    Each controller retains its token and immutable request/result audit files.
    """
    def __init__(self, runner=None, dispatcher_name='mes_control_dispatch.m'):
        if dispatcher_name not in {'mes_control_dispatch.m','mes_match_dispatch.m'} | LIVE_MATCH_DISPATCHERS:
            raise ValueError('Unknown project dispatcher')
        self.dispatcher_name=dispatcher_name
        self.native_stack_event_wait=dispatcher_name=='mes_native_stack_1222.m'
        self._native_wait_timeout=120
        self._native_wait_observer=None
        self.fast_live = dispatcher_name in {'mes_live_readout_1132.m','mes_live_readout_1133.m','mes_live_readout_1134.m','mes_live_readout_1217.m'}
        self.combined_live_wait_limit_seconds = 5 if dispatcher_name in {'mes_live_readout_1134.m','mes_live_readout_1217.m'} else 2
        self.token = ""
        self.snapshot = None
        self.reply = None
        self.unknown = False
        self._lock = threading.Lock()
        self._runner = runner or self._run
        self._transport = None
        self._uses_real_transport = runner is None
        self._lease = None
        self.last_directory = None
        self.acquisition_context = None
        self.prepared_plan_id = None
        self.stop_requested = False
        self.verified_results = {}
        self.transport_timed_out = False
        self.session_directory = ROOT / "runtime" / ("client_" + uuid.uuid4().hex)

    def _run(self, script):
        command = json.loads((script.parent / "request.json").read_text(encoding="utf-8"))["command"]
        if self.dispatcher_name in {'mes_live_readout_1132.m','mes_live_readout_1133.m','mes_live_readout_1134.m','mes_live_readout_1217.m','mes_native_stack_1132.m','mes_native_stack_1222.m'}:
            if self._transport is None:
                from control_v5.automation_transport import AutomationTransport
                self._transport = AutomationTransport(ROOT,POWERSHELL)
            timeout=20
            if command=='start_stack':
                planned=(self.reply or {}).get('preparedPlan') or {}
                requested=planned.get('requested') or {}
                mode=(self.snapshot or {}).get('hardwareMode') or {}
                timeout=min(1800,max(30,20+requested.get('layers',1)*((mode.get('frameSeconds') or 1)*(requested.get('average',1)+1)+.3)))
            if command=='wait_native_stack':
                return self._transport(script,timeout=self._native_wait_timeout,on_idle=self._native_wait_observer)
            return self._transport(script,timeout=timeout)
        return subprocess.run(
            [str(POWERSHELL), "-NoProfile", "-File", str(ROOT / "automation_call.ps1"), "-Script", str(script)],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=180 if command == "stop" else 20,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )

    def _call(self, command, parameters=None):
        if not self._lock.acquire(blocking=False):
            raise ControlError("An operation is already outstanding; commands are not queued")
        try:
            opening = command in {"connect", "inspect_readiness"}
            if opening:
                self._claim()
            elif self._uses_real_transport and self._lease is None:
                raise ControlError("Connect before controlling MES")
            if not opening and not self.token:
                raise ControlError("Connect to the existing MES first")
            uncertain_reads={"status", "release_status", "release_idle", "accept_external_pose"}
            if self.fast_live:uncertain_reads.add('live_stop') # server pins task and prevents duplicate Stop
            if self.unknown and command not in uncertain_reads and (
                    command != "stop" or self.transport_timed_out):
                raise OutcomeUnknown("Previous outcome is uncertain. Recheck status; do not replay")
            request_id = uuid.uuid4().hex
            directory = self.session_directory / request_id
            directory.mkdir(parents=True, exist_ok=False)
            self.last_directory = directory
            request = dict(id=request_id, command=command, createdAt=time.time(),
                           token=self.token, parameters=parameters or {}, expected=self.snapshot or {})
            with (directory / "request.json").open("x", encoding="utf-8") as f:
                json.dump(request, f, allow_nan=False)
            # Only trusted, generated local paths appear in MATLAB source.
            def quote(path):
                return str(path).replace("'", "''")
            source = (
                "% Mandatory: Do not modify ANY existing MES program, code, or installation file.\n"
                f"function mesbridge_{request_id}()\n"
                f"mesz5RequestFile = '{quote(directory / 'request.json')}';\n"
                f"run('{quote(ROOT / self.dispatcher_name)}');\n"
                "end\n"
            )
            # run() may be reentered from MES's nested timer/waitbar callback.
            # Invoke a uniquely named FUNCTION, so request variables are local
            # rather than inserted into the callback's static workspace.
            entry = directory / f"mesbridge_{request_id}.m"
            entry.write_text(source, encoding="utf-8")
            try:
                process = self._runner(entry)
            except subprocess.TimeoutExpired as exc:
                self.transport_timed_out = True
                pending = (self.reply or {}).get("pending")
                self.unknown = bool(pending) or (not opening and command != "status") or self.unknown
                (directory / "transport_timeout.json").write_text(json.dumps(dict(
                    command=command, pendingOperationId=pending.get("id") if isinstance(pending, dict) else None,
                    matlabPid=(self.snapshot or {}).get("matlabPid"), actionResent=False)), encoding="utf-8")
                raise MatlabCallTimeout(
                    f"MATLAB did not respond to {command}. Check MES for dialogs or a crash. "
                    "If MATLAB crashed, restart MES normally before running again."
                ) from exc
            except OSError as exc:
                self.unknown = (not opening and command != "status") or self.unknown
                raise OutcomeUnknown("MATLAB call did not return; no action will be resent") from exc
            (directory / "console.txt").write_text(process.stdout + "\n" + process.stderr, encoding="utf-8")
            try:
                reply = json.loads((directory / "reply.json").read_text(encoding="utf-8"))
                if reply.get("id") != request_id:
                    raise ValueError("Reply identity mismatch")
            except (OSError, ValueError) as exc:
                for line in process.stderr.splitlines():
                    if line.startswith(("MESBridge:NoMatlab:", "MESBridge:SessionCount:", "MESBridge:AutomationUnavailable:")):
                        raise OutcomeUnknown(line) from exc
                self.unknown = (not opening and command != "status") or self.unknown
                import re
                diagnostic=re.sub(r'<[^>]*>','',process.stderr).strip().splitlines()
                detail=next((line for line in diagnostic if line.strip()),process.stdout[-400:]).strip()
                raise OutcomeUnknown("No verified MATLAB reply. No action was retried. " + detail[:400]) from exc
            self.reply = reply
            self.transport_timed_out = False
            self.unknown = bool(reply.get("uncertain", self.unknown))
            if reply.get("snapshot"):
                self.snapshot = reply["snapshot"]
            if "token" in reply:
                self.token = reply["token"]
            if not reply.get("ok"):
                raise ControlError(reply.get("error", "MES rejected the request"))
            if command == "detach":
                self.token = ""
                self.snapshot = None
            return reply
        finally:
            self._lock.release()

    def connect(self):
        if self.native_stack_event_wait:
            # A new dispatcher must never bypass a retained owner in 1132.
            # Inspection issues no token and never clears that old state.
            current=self.dispatcher_name
            try:
                self.dispatcher_name='mes_native_stack_1132.m'
                legacy=self._call('inspect_readiness')
            finally:
                self.dispatcher_name=current
            if 'originUm' in legacy or legacy.get('pending') or legacy.get('uncertain'):
                raise OutcomeUnknown('The previous native-stack owner is still retained. Reconcile that exact operation before using the new native path; no state was cleared.')
        return self._call("connect")

    def inspect_readiness(self):
        return self._call("inspect_readiness")

    def _claim(self):
        if not self._uses_real_transport or self._lease is not None:
            return
        assert_native_start_resolved()
        if os.name != "nt":
            raise ControlError("Microscope control requires this Windows/R2020b installation")
        import msvcrt
        (ROOT / "runtime").mkdir(exist_ok=True)
        lease = (ROOT / "runtime" / "controller.lock").open("a+b")
        try:
            if lease.seek(0,2) == 0:
                lease.write(b"0")
                lease.flush()
            lease.seek(0)
            msvcrt.locking(lease.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError as exc:
            lease.close()
            raise ControlError("Another Z-control window owns the connection. Close its idle window first") from exc
        self._lease = lease

    def close(self):
        """Release this client's local lease only. No MATLAB/hardware command."""
        transport, self._transport = self._transport, None
        if transport is not None:transport.close()
        lease, self._lease = self._lease, None
        if lease:
            import msvcrt
            try:
                lease.seek(0)
                msvcrt.locking(lease.fileno(), msvcrt.LK_UNLCK, 1)
            finally:
                lease.close()
        self.token = ""

    def __del__(self):
        try:
            self.close()
        except Exception:
            pass

    def status(self):
        return self._call("status")

    def release_status(self):
        return self._call('release_status')

    def release_idle(self):
        reply=self._call('release_idle')
        self.token=''
        return reply

    def focus_relative(self, axis, delta_um):
        delta = finite(delta_um)
        if axis not in {"objective", "ao"} or not 0.09999 <= abs(delta) <= 50 or abs(delta * 10 - round(delta * 10)) > 1e-7:
            raise ValueError("Choose objective/ao and a nonzero step of 0.1..50 µm in 0.1 µm increments")
        self.prepared_plan_id = None
        return self._call("focus", dict(axis=axis, deltaUm=delta))

    def prepare_stack(self, start_fast_z_um, step_um, layers, average=1):
        self.prepared_plan_id = None
        reply = self._call("prepare_stack", stack_plan(start_fast_z_um, step_um, layers, average))
        self.prepared_plan_id = reply["preparedPlan"]["id"]
        return reply

    def prepare_match_stack(self,axis,start_sum_z_um,step_um,layers):
        if self.dispatcher_name not in LIVE_MATCH_DISPATCHERS or axis not in ('objective','ao'):
            raise ValueError('Use the dedicated Match FOV owner and explicit Z actuator')
        if type(layers) is not int or not 3<=layers<=61:raise ValueError('Use 3..61 stack planes')
        start,step=finite(start_sum_z_um),finite(step_um)
        if step<.1 or step>4 or (layers-1)*step>100:raise ValueError('Native stack step <=4 um, span <=100 um')
        self.prepared_plan_id=None
        reply=self._call('prepare_stack',dict(axis=axis,startSumZUm=start,stepUm=step,layers=layers))
        self.prepared_plan_id=reply['preparedPlan']['id']
        return reply

    def start_stack(self):
        if not self.prepared_plan_id:
            raise ControlError("Apply the stack parameters in this client before starting")
        self.acquisition_context = self._api_preflight()
        reply = self._call("start_stack", dict(planId=self.prepared_plan_id, destination=self.acquisition_context))
        self.stop_requested = False
        self.prepared_plan_id = None
        self.acquisition_context["operationId"] = reply["id"]
        context_path = self.last_directory / "api_preflight.json"
        context_path.write_text(json.dumps(self.acquisition_context, indent=2), encoding="utf-8")
        return reply

    def capture(self):
        reply = self._call("capture")
        self.stop_requested = False
        return reply

    def start_live(self):
        return self._call('live_start')

    def sample_live(self):
        return self._call('live_sample')

    def focus_sample_live(self,axis,delta_um):
        if not self.fast_live:raise ValueError('Combined sampling requires the current Live dispatcher')
        return self._call('focus_sample',dict(axis=axis,deltaUm=finite(delta_um)))

    def stop_live(self):
        return self._call('live_stop')

    def restore_native_stack_settings(self, operation_id):
        return self._call('restore_stack_settings', dict(operationId=operation_id))

    def stop_owned(self):
        if self.stop_requested:
            raise OutcomeUnknown("Stop was already requested. Resolve the native prompt and read status; do not resend")
        self.stop_requested = True
        return self._call("stop")

    def detach(self):
        return self._call("detach")

    @staticmethod
    def _reader():
        # Shared reader preserves UUID/state/calibration/layout proofs and busy yielding.
        import sys
        source = str(ROOT.parent / "mesc_hacker_femtoapi" / "src")
        if source not in sys.path:
            sys.path.insert(0, source)
        from mesc_reader_app import femtoapi_transport
        return femtoapi_transport

    def _api_preflight(self):
        api = self._reader().ReadOnlyFemtoAPI().connect()
        try:
            session = api.query("getCurrentSession")
            file_id = session.split(",")[0]
            file = api.query("getFileMetadata", file_id)
            if not isinstance(file.get("uuid"), str) or not file["uuid"]:
                raise ControlError("Cannot pin the MESc destination file")
            units = {}
            for session_handle in file.get("sessionHandles", []):
                handle = ",".join(map(str, session_handle))
                metadata = api.query("getSessionMetadata", handle)
                for unit_handle in metadata.get("unitHandles", []):
                    unit = ",".join(map(str, unit_handle))
                    base = api.unit_metadata(unit, "BaseUnitMetadata")
                    if base.get("isBeingRecorded") is not False:
                        raise ControlError("The destination file has an active or unknown recording")
                    if not isinstance(base.get("uuid"), str) or not base["uuid"]:
                        raise ControlError("Destination unit identity is unknown")
                    units[unit] = base.get("uuid")
            return dict(session=session, fileId=file_id, fileUuid=file["uuid"], units=units)
        finally:
            api.close()

    def verify_stack_result(self, result=None, download=True):
        """Return only the exact finished AO result, pinned to its preflight file.

        Download uses only read-only API slabs. It never opens the native .mesc.
        A metadata mismatch returns no matching volume and never repeats a scan.
        """
        result = result or (self.reply or {}).get("lastResult") or {}
        if result.get("id") in self.verified_results:
            return self.verified_results[result["id"]]
        if not result.get("finished") or result.get("error") or result.get("taskClass") != "AOZStackTask":
            raise ControlError("No exact finished AO stack result is available")
        context = self.acquisition_context
        if not context or context.get("operationId") != result["id"]:
            raise ControlError("This client has no destination preflight for that result")
        unit = ",".join(map(str, result["unitHandle"]))
        if not unit.startswith(context["session"] + ",") or unit in context["units"]:
            raise ControlError("Result is not a new unit in the pinned destination session")
        reader = self._reader()
        api = reader.ReadOnlyFemtoAPI().connect()
        try:
            file = api.query("getFileMetadata", context["fileId"])
            if file.get("uuid") != context["fileUuid"]:
                raise ControlError("Destination file identity changed")
            base = api.unit_metadata(unit, "BaseUnitMetadata")
            requested = result["plan"]["requested"]
            effective = result["plan"]["effective"]
            dimensions = reader.validate_recording(base)
            spacing = base.get("pixelSizeZ", [])
            if len(spacing) != 1:
                raise ControlError("Recorded Z spacing is ambiguous")
            spacing_um = finite(spacing[0])
            min_z, max_z = finite(base.get("minZ")), finite(base.get("maxZ"))
            expected_mode='slow' if requested.get('axis')=='objective' else 'fast'
            if (base.get("methodType") != "zStack" or base.get("zMode") != expected_mode
                    or dimensions != (effective["pixelNumberX"], effective["pixelNumberY"], requested["layers"])
                    or abs(spacing_um - requested["stepUm"]) > 1e-6
                    or abs(max_z - min_z - requested["stepUm"] * (requested["layers"] - 1)) > 1e-5):
                raise ControlError("Recorded stack actuator/plane count/step/span differs from the accepted plan")
            if 'axis' in requested and (base.get('displayAverage',0)<requested['average'] or base.get('frameLoop',0)<requested['average']):
                raise ControlError('Recorded stack averaging is below the requested native display average')
            viewport = api.unit_metadata(unit, "ReferenceViewport")
            channels = api.unit_metadata(unit, "ChannelInfo")
            if sorted(c["name"] for c in channels.get("channels", [])) != sorted(effective["channels"]):
                raise ControlError("Recorded channels differ from the prepared task")
            viewports = viewport.get("viewports", [])
            if not viewports or len(viewports[0].get("geomTransTransl", [])) != 3 or any(
                abs(finite(a)-finite(b)) > 0.051 for a, b in zip(viewports[0]["geomTransTransl"], effective["firstCenter"])
            ):
                raise ControlError("Recorded first-plane coordinates differ from the accepted plan")
            verified = dict(operationId=result["id"], sourceUnit=unit, sourceUuid=base["uuid"],
                            taskStopReason=result["stopReason"], nativeFileOpened=False,
                            dimensionsXYZ=list(dimensions), metadata=base, viewport=viewport)
            if download:
                directory, manifest = reader.download_recording(api, unit)
                verified["exportDirectory"] = str(directory)
                verified["channels"] = manifest["channels"]
            directory = ROOT / "runtime" / ("operation_" + result["id"])
            with (directory / "verified_api_result.json").open("x", encoding="utf-8") as f:
                json.dump(verified, f, indent=2, allow_nan=False)
            self.verified_results[result["id"]] = verified
            return verified
        finally:
            api.close()

    def wait(self, timeout=120, interval=0.75, on_status=None, cancel=None, on_wait=None):
        """Reconcile the pending result, with one owned Stop on operator cancellation."""
        deadline = time.monotonic() + timeout
        pending=(self.reply or {}).get('pending') or {}
        expected_id=pending.get('id') if isinstance(pending,dict) else None
        if self.native_stack_event_wait and expected_id and pending.get('command')=='start_stack':
            self._native_wait_timeout=timeout
            self._native_wait_observer=on_wait
            try:
                reply=self._call('wait_native_stack',dict(operationId=expected_id))
            finally:
                self._native_wait_observer=None
            if reply.get('pending') or reply.get('uncertain') or (reply.get('lastResult') or {}).get('id')!=expected_id or not reply.get('snapshot',{}).get('stopped'):
                self.unknown=True
                raise OutcomeUnknown('Native completion did not verify the exact stopped stack. No command was replayed.')
            if on_status:on_status(reply)
            return reply
        reconciled_missing_status=False
        retried_stack_readback=False
        verify_stack_retry_identity=False
        while time.monotonic() < deadline:
            try:
                reply = self.status()
            except MatlabCallTimeout:
                raise
            except OutcomeUnknown as exc:
                if str(exc).startswith(("MESBridge:NoMatlab:", "MESBridge:SessionCount:", "MESBridge:AutomationUnavailable:")):
                    raise
                if self.unknown or not expected_id or reconciled_missing_status or verify_stack_retry_identity:raise
                # The lost request was STATUS, never a movement/start command.
                # Make one NEW read-only query and pin it to the same owned task.
                reconciled_missing_status=True
                lost_directory=self.last_directory
                (lost_directory/'readonly_reconciliation.json').write_text(json.dumps(dict(
                    lostCommand='status',expectedOperationId=expected_id,actionResent=False)),encoding='utf-8')
                time.sleep(interval)
                reply=self.status()
                active=reply.get('pending') or {}
                terminal=reply.get('lastResult') or {}
                same=(active.get('id')==expected_id if isinstance(active,dict) and active else
                    isinstance(terminal,dict) and terminal.get('id')==expected_id and reply.get('snapshot',{}).get('stopped'))
                if reply.get('uncertain') or not same:
                    self.unknown=True
                    raise OutcomeUnknown('Read-only reconciliation did not identify the same owned operation; no action resent')
            except ControlError as exc:
                # Native widget/handle turnover can interrupt a read just as
                # an owned stack ends. Never retry a native action.
                failure = self.reply or {}
                pending_reply = failure.get('pending')
                error_code = str(exc).split(': ', 1)[0]
                if (retried_stack_readback or self.dispatcher_name != 'mes_live_match_dispatch_1114.m'
                        or not isinstance(pending_reply, dict) or not expected_id
                        or pending_reply.get('id') != expected_id
                        or pending_reply.get('command') != 'start_stack'
                        or failure.get('uncertain')):
                    raise
                invalid_handle = (error_code == 'MATLAB:class:InvalidHandle'
                                  and pending_reply.get('kind') == 'acquisition'
                                  and pending_reply.get('observedRunning') is True
                                  and failure.get('attempted') is False)
                if error_code != 'MESZ5:Readback' and not invalid_handle:
                    raise
                retried_stack_readback = True
                verify_stack_retry_identity = True
                (self.last_directory/'readonly_reconciliation.json').write_text(json.dumps(dict(
                    failedCommand='status',errorCode=error_code,expectedOperationId=expected_id,
                    actionResent=False)),encoding='utf-8')
                time.sleep(interval)
                continue
            if verify_stack_retry_identity:
                active = reply.get('pending')
                terminal = reply.get('lastResult')
                same_pending = isinstance(active, dict) and active.get('id') == expected_id
                same_terminal = (not active and isinstance(terminal, dict)
                                 and terminal.get('id') == expected_id and reply.get('snapshot', {}).get('stopped'))
                if reply.get('uncertain') or not (same_pending or same_terminal):
                    self.unknown = True
                    raise OutcomeUnknown('Read-only status did not identify the same stack. No action was resent.')
                verify_stack_retry_identity = False
            if on_status is not None:on_status(reply)
            if not reply.get("pending"):
                return reply
            pending=reply.get('pending') or {}
            if isinstance(pending,dict) and pending.get('externalFocusChangeObserved') and pending.get('nativeCaptureFinished'):
                return reply # Exact capture finished; caller must discard/reconcile, never reuse its frame.
            if (cancel is not None and cancel.is_set() and not self.stop_requested
                    and not reply.get('uncertain') and isinstance(pending, dict)
                    and expected_id and pending.get('id') == expected_id
                    and not pending.get('finishCurrentOnCancel')
                    and pending.get('kind') == 'acquisition' and not reply['snapshot']['stopped']):
                stopped = self.stop_owned()
                if not stopped.get('pending'):
                    return stopped
            time.sleep(interval)
        self.unknown = True
        raise OutcomeUnknown("Operation has no verified terminal result. No restart or return move issued")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--read-only", action="store_true", required=True)
    args = parser.parse_args()
    controller = MesController()
    print(json.dumps(controller.connect(), indent=2))
    print(json.dumps(controller.status(), indent=2))
