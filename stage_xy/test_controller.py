"""Offline guard tests. Mandatory: Do not modify ANY existing MES program,
code, or installation file. No DLL construction or hardware commands in tests.
"""
import math
import pytest
from controller import plan_target


def state():
    return dict(pnp=0,enabled=1,status=0x80000100,encoder=1000,
                minimum=0,maximum=2000,software_limits=[0,0,0,0],nm_per_count=200.)


def test_valid_target():
    assert plan_target(state(),1000,1,lambda nm:round(nm/200))==1005


@pytest.mark.parametrize('delta',[0,11,-11,math.nan,math.inf])
def test_reject_bad_steps(delta):
    with pytest.raises(ValueError): plan_target(state(),1000,delta,lambda nm:round(nm/200))


@pytest.mark.parametrize('field,value',[('status',0x110),('status',0x101),('status',0),('pnp',1),('enabled',0)])
def test_reject_unready(field,value):
    s=state(); s[field]=value
    with pytest.raises(RuntimeError): plan_target(s,1000,1,lambda nm:round(nm/200))


def test_native_and_session_bounds():
    s=state(); s['software_limits']=[1,1002,0,0]
    with pytest.raises(ValueError): plan_target(s,1000,1,lambda nm:round(nm/200))
    with pytest.raises(ValueError): plan_target(state(),490,1,lambda nm:round(nm/200))


def test_conversion_rejection():
    for conversion in (lambda nm:0,lambda nm:-5):
        with pytest.raises(ValueError): plan_target(state(),1000,1,conversion)


def test_extended_scope_is_explicit_and_still_intersects_native_limits():
    with pytest.raises(ValueError):plan_target(state(),490,1,lambda nm:round(nm/200))
    assert plan_target(state(),490,1,lambda nm:round(nm/200),200)==1005
    with pytest.raises(ValueError):plan_target(state(),-10,1,lambda nm:round(nm/200),200)
    with pytest.raises(ValueError):plan_target(state(),490,1,lambda nm:round(nm/200),201)


def test_uncertain_motion_latches_fault_without_retry():
    from controller import Controller
    import threading
    c=Controller.__new__(Controller)
    c.fault=None; c.cancel=threading.Event(); c.origins={1:1000,2:1000}
    c.identities={1:'PLS-A',2:'PLS-B'}
    a=state(); a['model']='PLS-A'; b=state(); b['model']='PLS-B'
    c.snapshot=lambda:{1:a,2:b}; c.audit=lambda *args,**kwargs:None
    dispatched=[]
    def call(name,*args):
        if name=='ConvertnmToEncoder': args[-1]._obj.value=5
        elif name=='MoveAbsolute':
            dispatched.append(args)
            raise TimeoutError('acknowledgement lost')
        else: raise AssertionError(name)
    c.call=call
    with pytest.raises(TimeoutError): c.move(1,1)
    assert c.fault=='acknowledgement lost'
    with pytest.raises(RuntimeError): c.move(1,1)
    assert dispatched==[(1,1005)]
