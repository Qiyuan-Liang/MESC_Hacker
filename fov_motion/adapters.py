"""Pluggable supervised axis adapters. Never constructed by the FOV preview.

Mandatory: Do not modify ANY existing MES program, code, or installation file.
Use one serialized caller; underlying tested controllers retain bounds, ownership,
intent auditing, uncertain-outcome latching and no-retry behavior. No automatic
multi-axis sequence, fallback, hardware zero or correction dispatch is provided.
"""
from importlib.util import module_from_spec, spec_from_file_location
from contextlib import contextmanager
from pathlib import Path
import math
import threading
from typing import Protocol

ROOT=Path(__file__).resolve().parents[1]


class AxisBackend(Protocol):
    def positions_um(self) -> dict[str,float]: ...
    def move_once(self, axis: str, delta_um: float) -> dict: ...
    def close(self) -> None: ...


class SerializedAdapter:
    def __init__(self):self._busy=threading.Lock()

    @contextmanager
    def exclusive(self):
        if not self._busy.acquire(blocking=False):raise RuntimeError('Axis backend busy; command discarded, never queued')
        try:yield
        finally:self._busy.release()


def _module(relative,name):
    spec=spec_from_file_location(name,ROOT/relative)
    module=module_from_spec(spec);spec.loader.exec_module(module);return module


class ThorlabsXY(SerializedAdapter):
    """Controller channels stay explicit until optical X/Y mapping is measured.

    Construct on a standalone worker after selecting the SDK-listed device. Never
    create concurrently with stage_xy/gui.py. All movements remain <=10 um/call
    and within the maintained controller's +/-100 um connection envelope.
    """
    def __init__(self,controller):super().__init__();self.controller=controller

    @classmethod
    def connect_for_supervised_test(cls,device):
        controller=_module('stage_xy/controller.py','fov_thorlabs_driver').Controller()
        try:controller.connect(device)
        except Exception:controller.close();raise
        return cls(controller)

    def positions_um(self):
        with self.exclusive():return {f'ch{s}':float(p['position_um']) for s,p in self.controller.snapshot().items()}

    def move_once(self,axis,delta_um):
        if axis not in ('ch1','ch2'):raise ValueError('Select explicit channel ch1 or ch2; optical X/Y mapping is pending')
        if not math.isfinite(delta_um) or not 0<abs(delta_um)<=10:raise ValueError('Use a nonzero step <=10 um')
        with self.exclusive():result=self.controller.move(int(axis[-1]),delta_um)
        return dict(positions_um={f'ch{s}':float(p['position_um']) for s,p in result.items()},
                    physicalMotionVerified=False,feedback='controller counts',raw=result)

    def close(self):
        with self.exclusive():self.controller.close()


class MesZ(SerializedAdapter):
    """Independent objective/AO routing through the existing v5 controller only."""
    def __init__(self,controller,axis):
        if axis not in ('objective','ao'):raise ValueError('Explicit objective or ao route required')
        super().__init__();self.controller=controller;self.axis=axis

    @classmethod
    def connect_for_supervised_test(cls,axis):
        if axis not in ('objective','ao'):raise ValueError('Unknown MES Z axis')
        controller=_module('control_v5/controller.py','fov_mes_driver').MesController()
        try:controller.connect()
        except Exception:controller.close();raise
        return cls(controller,axis)

    def positions_um(self):
        with self.exclusive():reply=self.controller.status()
        display=reply.get('snapshot',{})
        # Concrete v5 reply shape is checked below; unknown state never becomes 0.
        values={}
        for axis,key in [('objective','objectiveUm'),('ao','fastZUm')]:
            if key in display and math.isfinite(float(display[key])):values[axis]=float(display[key])
        if len(values)!=2:raise ValueError('Unrecognized native position reply; inspect before using this adapter')
        return values

    def move_once(self,axis,delta_um):
        if axis!=self.axis:raise ValueError('Axis differs from the explicit connected Z route')
        if not math.isfinite(delta_um) or delta_um==0:raise ValueError('Finite nonzero Z step required')
        with self.exclusive():result=self.controller.focus_relative(axis,delta_um)
        return dict(physicalMotionVerified=False,feedback='native MES display',raw=result)

    def close(self):
        with self.exclusive():self.controller.close()
