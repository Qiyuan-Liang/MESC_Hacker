"""Standalone MCM301 controller using the installed official SDK.

Mandatory: Do not modify ANY existing MES program, code, or installation file.
No MES connection, homing, zeroing, motor-enable, settings writes or replay.
Structured runtime audit files are owned by this module and this protection rule.
"""
from __future__ import annotations

import ctypes as C
import json
import math
from pathlib import Path
import re
import threading
import time
import uuid
import winreg

SDK = Path(r"C:\Program Files (x86)\Thorlabs\MCM301\Sample\Thorlabs_MCM301_PythonSDK")
RUNTIME = Path(__file__).resolve().parent / "runtime"
NATIVE_START_INTERLOCK = Path(__file__).resolve().parents[1] / 'control_v5/runtime/NATIVE_START_UNRESOLVED.json'
MOVING = 0x2F0  # direction, jog and homing bits; 0x100 means motor connected


def assert_native_start_resolved():
    """Refuse a competing project stage owner during a pending MES start."""
    if not NATIVE_START_INTERLOCK.is_file():return
    try:
        resolved=json.loads(NATIVE_START_INTERLOCK.read_text(encoding='utf-8')).get('resolved') is True
    except (ValueError,OSError):resolved=False
    if not resolved:raise RuntimeError('Native MES start unresolved; reconcile the warning/task before connecting stage control. '+str(NATIVE_START_INTERLOCK))


class Params(C.Structure):
    _fields_ = [(n, C.c_uint32) for n in (
        "counts_per_unit", "minimum_position", "maximum_position",
        "acceleration", "deceleration", "maximum_speed")]+[
        ("minimum_speed", C.c_uint16), ("micro_stepping_mode", C.c_byte),
        ("encoder_coefficient", C.c_float), ("feature_flags", C.c_byte)]


def plan_target(state, origin, delta_um, convert, travel_limit_um=100.):
    """Bounded initial tester: <=10 um/click, +/-100 um from connection origin.

    These are conservative software test bounds, not calibrated hardware limits.
    Native limits are intersected without changing them. Coordinates are not zeroed.
    An explicitly scoped integration may use up to 200 um; the tester keeps 100.
    """
    if not math.isfinite(travel_limit_um) or not 0<travel_limit_um<=200:
        raise ValueError('Explicit software travel limit must be within 0..200 um')
    if not math.isfinite(delta_um) or not 0 < abs(delta_um) <= 10:
        raise ValueError("Step must be finite, nonzero and at most 10 um")
    if state["pnp"] != 0 or state["enabled"] != 1 or not state["status"] & 0x100:
        raise RuntimeError("Stage must be connected, PNP healthy and already enabled")
    if state["status"] & (MOVING | 0xF):
        raise RuntimeError("Stage is moving/homing or at a limit")
    target = state["encoder"] + convert(delta_um * 1000)
    actual = (target-state["encoder"]) * state["nm_per_count"] / 1000
    low, high = state["minimum"], state["maximum"]
    cw_on, cw, ccw_on, ccw = state["software_limits"]
    if cw_on not in (0, 1) or ccw_on not in (0, 1):
        raise RuntimeError("Unknown native software-limit flags")
    if cw_on: high = min(high, cw)
    if ccw_on: low = max(low, ccw)
    if low >= high or not low <= target <= high:
        raise ValueError("Target outside reported native stage/soft limits")
    if target == state["encoder"] or actual*delta_um <= 0 or abs(actual) > 10.3:
        raise ValueError("Invalid SDK position conversion")
    if abs((target-origin)*state["nm_per_count"]/1000) > travel_limit_um:
        raise ValueError("Target exceeds accepted software travel window")
    return target


class Controller:
    def __init__(self,travel_limit_um=100.):
        if not math.isfinite(travel_limit_um) or not 0<travel_limit_um<=200:
            raise ValueError('Explicit software travel limit must be within 0..200 um')
        self.travel_limit_um=float(travel_limit_um)
        self.dll = C.CDLL(str(SDK / "MCM301Lib_x64.dll"))
        i, b, p = C.c_int, C.c_byte, C.POINTER
        signatures = {
            "List": [C.c_char_p, i], "Open": [C.c_char_p, i, i], "Close": [i],
            "GetHardwareInfo": [i, C.c_char_p, i, C.c_char_p, i],
            "GetSlotDeviceType": [i,b,C.c_char_p,i],
            "GetMotStatus": [i,b,p(i),p(C.c_uint)],
            "GetPNPStatus": [i,b,p(C.c_uint)], "GetChanEnableState": [i,b,p(b)],
            "GetStageParams": [i,b,p(Params)],
            "GetSoftwareLimit": [i,b,p(i),p(i),p(i),p(i)],
            "ConvertEncoderTonm": [i,b,i,p(C.c_double)],
            "ConvertnmToEncoder": [i,b,C.c_double,p(i)],
            "MoveAbsolute": [i,b,i], "MoveStop": [i,b],
        }
        for name, args in signatures.items():
            fn = getattr(self.dll, name); fn.argtypes = args; fn.restype = i
        self.k = C.WinDLL("kernel32", use_last_error=True)
        self.k.DefineDosDeviceW.argtypes = [C.c_uint,C.c_wchar_p,C.c_wchar_p]
        self.k.QueryDosDeviceW.argtypes = [C.c_wchar_p,C.c_wchar_p,C.c_uint]
        self.k.CreateMutexW.argtypes = [C.c_void_p,C.c_bool,C.c_wchar_p]
        self.k.CreateMutexW.restype = C.c_void_p
        self.k.CloseHandle.argtypes = [C.c_void_p]
        self.h = -1; self.alias = None; self.mutex = None
        self.fault = None; self.origins = {}; self.identities = {}
        self.cancel = threading.Event()
        RUNTIME.mkdir(exist_ok=True)
        self.audit_path = RUNTIME / (time.strftime("%Y%m%d_%H%M%S")+"_"+uuid.uuid4().hex+".jsonl")

    def audit(self, event, **data):
        with self.audit_path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(dict(time=time.time(),event=event,**data))+"\n")
            f.flush()

    def call(self, name, *args):
        rc = getattr(self.dll,name)(self.h,*args)
        if rc != 0: raise RuntimeError(f"{name} failed ({rc}); no automatic retry")

    def devices(self):
        buf=C.create_string_buffer(10240)
        rc=self.dll.List(buf,len(buf))  # required before Open in this SDK
        if rc < 0: raise RuntimeError(f"List failed: {rc}")
        fields=buf.value.decode("utf-8",errors="strict").strip(",").split(",")
        if fields==[""]: return []
        if len(fields)%2: raise RuntimeError("Unexpected SDK device-list format")
        result=[]
        for serial, desc in zip(fields[::2],fields[1::2]):
            parts=desc.split("&")
            if parts[:3] != ["1313","2016","MCM301"]: continue
            ports=[x for x in parts if re.fullmatch(r"COM\d+",x)]
            if len(ports)==1: result.append(dict(serial=serial,port=ports[0],description=desc))
        return result

    def connect(self, device):
        assert_native_start_resolved()
        if self.h >= 0 or self.fault: raise RuntimeError("Restart tester after fault; no reconnect/replay")
        if device not in self.devices(): raise RuntimeError("Device identity changed")
        self.mutex=self.k.CreateMutexW(None,False,"Local\\MescHackerXY_"+device["serial"])
        if not self.mutex or C.get_last_error()==183:
            self.close(); raise RuntimeError("Another project stage controller owns this device")
        try:
            port=device["port"]; buf=C.create_unicode_buffer(4096)
            if not self.k.QueryDosDeviceW(port,buf,len(buf)):
                if C.get_last_error()!=2: raise C.WinError(C.get_last_error())
                # Session-local compatibility only; never replace an existing mapping.
                with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,r"HARDWARE\DEVICEMAP\SERIALCOMM") as key:
                    matches=[]
                    for n in range(winreg.QueryInfoKey(key)[1]):
                        target,value,_=winreg.EnumValue(key,n)
                        if value==port: matches.append(target)
                if len(matches)!=1 or not matches[0].startswith("\\Device\\USBSER"):
                    raise RuntimeError("No unique native USB serial endpoint for selected port")
                if not self.k.DefineDosDeviceW(9,port,matches[0]): raise C.WinError(C.get_last_error())
                self.alias=(port,matches[0]); self.audit("temporary_session_alias",port=port,target=matches[0])
            # Installed example's serial-number argument fails; COM name verified here.
            self.h=self.dll.Open(port.encode(),115200,3)
            if self.h < 0: raise RuntimeError("SDK Open failed; close other stage software and reconnect manually")
            fw=C.create_string_buffer(4); cp=C.create_string_buffer(4)
            self.call("GetHardwareInfo",fw,4,cp,4)
            self.device=device; self.firmware=list(fw.raw)
            states=self.snapshot()
            self.origins={s:x["encoder"] for s,x in states.items()}
            self.identities={s:x["model"] for s,x in states.items()}
            self.audit("connected",device=device,firmware=self.firmware,states=states)
            return states
        except Exception:
            self.close(); raise

    def read(self, slot):
        if self.h<0 or slot not in (1,2): raise RuntimeError("Disconnected or unsupported tester channel")
        enc=C.c_int(); status=C.c_uint(); pnp=C.c_uint(); enabled=C.c_byte()
        self.call("GetPNPStatus",slot,C.byref(pnp))
        if pnp.value: raise RuntimeError(f"Channel {slot} PNP error {pnp.value}")
        model=C.create_string_buffer(64); params=Params()
        self.call("GetSlotDeviceType",slot,model,len(model))
        self.call("GetMotStatus",slot,C.byref(enc),C.byref(status))
        self.call("GetChanEnableState",slot,C.byref(enabled))
        self.call("GetStageParams",slot,C.byref(params))
        lim=[C.c_int() for _ in range(4)]
        self.call("GetSoftwareLimit",slot,*(C.byref(x) for x in lim))
        nm=C.c_double(); zero=C.c_double()
        self.call("ConvertEncoderTonm",slot,1,C.byref(nm))
        self.call("ConvertEncoderTonm",slot,0,C.byref(zero))
        if not math.isfinite(nm.value) or nm.value<=0 or zero.value!=0:
            raise RuntimeError("Invalid SDK scale")
        return dict(model=model.value.decode(),encoder=enc.value,status=status.value,
                    pnp=pnp.value,enabled=enabled.value,nm_per_count=nm.value,
                    position_um=enc.value*nm.value/1000,
                    minimum=params.minimum_position,maximum=params.maximum_position,
                    software_limits=[x.value for x in lim])

    def snapshot(self):
        state={s:self.read(s) for s in (1,2)}
        pinned=getattr(self,'identities',{})
        if pinned and any(state[s]['model']!=pinned[s] for s in (1,2)):
            raise RuntimeError('Stage identity changed; static profile was not refreshed')
        self._pose_profile={s:dict(p) for s,p in state.items()}
        return state

    def pose_snapshot(self):
        """Fresh stationary pose/identity/health using a pinned static profile.

        No setters. Full snapshot() remains mandatory before every XY move and
        at stack/iteration boundaries; only repetitive Live sampling uses this.
        """
        if self.h<0:raise RuntimeError('Stage disconnected')
        profile=getattr(self,'_pose_profile',None)
        if profile is None:return self.snapshot()
        state={}
        for slot in (1,2):
            pnp=C.c_uint();enabled=C.c_byte();enc=C.c_int();status=C.c_uint();model=C.create_string_buffer(64)
            self.call('GetPNPStatus',slot,C.byref(pnp))
            if pnp.value:raise RuntimeError('Stage PNP state changed during Live sampling')
            self.call('GetSlotDeviceType',slot,model,len(model))
            if model.value.decode()!=profile[slot]['model']:raise RuntimeError('Stage identity changed during Live sampling')
            self.call('GetMotStatus',slot,C.byref(enc),C.byref(status))
            self.call('GetChanEnableState',slot,C.byref(enabled))
            if pnp.value or enabled.value!=1 or not status.value&0x100 or model.value.decode()!=profile[slot]['model']:
                raise RuntimeError('Stage identity, PNP or enabled state changed during Live sampling')
            state[slot]=dict(profile[slot],encoder=enc.value,status=status.value,pnp=pnp.value,
                enabled=enabled.value,position_um=enc.value*profile[slot]['nm_per_count']/1000)
        return state

    def move(self, slot, delta_um):
        if self.fault: raise RuntimeError(self.fault)
        before=self.snapshot()
        if any(x["status"] & MOVING for x in before.values()): raise RuntimeError("Stage already moving")
        if any(before[s]["model"]!=self.identities[s] for s in before): raise RuntimeError("Stage identity changed")
        def convert(nm):
            enc=C.c_int(); self.call("ConvertnmToEncoder",slot,nm,C.byref(enc)); return enc.value
        target=plan_target(before[slot],self.origins[slot],delta_um,convert,getattr(self,'travel_limit_um',100.))
        request=uuid.uuid4().hex
        self.audit("move_intent",request=request,slot=slot,delta_um=delta_um,target=target,before=before)
        try:
            if self.cancel.is_set(): raise RuntimeError("Intent cancelled before dispatch")
            self.call("MoveAbsolute",slot,target)  # exactly one dispatch
            deadline=time.monotonic()+15; stable=0; stopped=False
            while time.monotonic()<deadline:
                if self.cancel.is_set() and not stopped:
                    stopped=True; self.audit("stop_intent",request=request,slot=slot)
                    self.call("MoveStop",slot)  # once, never retried
                pos=C.c_int(); bits=C.c_uint()
                self.call("GetMotStatus",slot,C.byref(pos),C.byref(bits))
                if not bits.value & MOVING and (stopped or abs(pos.value-target)<=1): stable+=1
                else: stable=0
                if stable>=3:
                    after=self.snapshot(); other=3-slot
                    if after[other]["encoder"]!=before[other]["encoder"]: raise RuntimeError("Unselected channel changed")
                    if stopped:
                        self.fault="Move stopped; restart tester after reviewing stage position"
                    self.audit("stopped" if stopped else "completed",request=request,after=after)
                    return after
                time.sleep(.08)
            raise TimeoutError("Completion unknown; use native/physical Stop; no retry or automatic return")
        except Exception as exc:
            self.fault=str(exc); self.audit("fault_no_replay",request=request,error=str(exc)); raise

    def close(self):
        try:
            if self.h>=0:
                rc=self.dll.Close(self.h); self.h=-1
                self.audit("disconnected",result=rc)
        finally:
            if self.alias:
                if not self.k.DefineDosDeviceW(15,*self.alias):
                    self.audit("alias_cleanup_failed",error=C.get_last_error())
                self.alias=None
            if self.mutex: self.k.CloseHandle(self.mutex); self.mutex=None
