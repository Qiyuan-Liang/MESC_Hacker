"""Finite owned native-stack acquisition, with exact-unit owner API readout.
Mandatory: Do not modify ANY existing MES program, code, or installation file.
Never use a Live rolling buffer, latest-unit inference, or uncertain replay.
"""
import json
from pathlib import Path
import numpy as np
from .recovery import ExternalActuatorChange
from .mode_check import require_ao2p


def acquire_native_stack(rig,targets,step):
    if step>rig.clearance['max_z_step_um'] or targets[-1]-targets[0]>100:raise ValueError('Native stack exceeds verified step/span')
    # The first move uses the existing bounded focus path, not a large sequencer jump.
    rig.focus_to_once(float(targets[0]));before=rig._snapshot();rig._stage_snapshot();require_ao2p(before)
    mode=before['hardwareMode'];average=mode.get('displayAverage')
    if type(average) not in (int,float) or not 1<=average<=50 or int(average)!=average:raise RuntimeError('Unknown native display averaging')
    prepared=rig.mes.prepare_match_stack(rig.z_axis,float(targets[0]),float(step),len(targets))
    plan=prepared['preparedPlan']
    if plan['requested']['average']<average:raise RuntimeError('Prepared stack averaging is below display average')
    rig.remaining_captures-=len(targets) # Consumed before start, including unknown outcomes.
    if rig.report:rig.report(dict(action='acquiring_native_stack',planes=len(targets),axis=rig.z_axis,
        averageFrames=average,frameSeconds=mode.get('frameSeconds'),minimumIntegrationPerPlaneSeconds=(mode.get('frameSeconds') or 0)*average))
    rig._check()
    started=rig.mes.start_stack();changed=False;observation_error=None
    def observe_stage():
        nonlocal changed,observation_error
        try:
            state=rig.stage.snapshot();positions=np.array([state[i]['position_um'] for i in (1,2)])
            if np.any(abs(positions-rig.expected_stage)>rig.clearance['stage_resolution_um']+1e-5) or any(p.get('status',0)&0x2F0 for p in state.values()):changed=True
        except Exception as exc:observation_error=str(exc)
    def observe(reply):
        nonlocal changed,observation_error
        try:
            s=reply['snapshot'];require_ao2p(s)
            observe_stage()
            inactive='fastZUm' if rig.z_axis=='objective' else 'objectiveUm'
            if abs(s[inactive]-before[inactive])>.051:observation_error='Inactive focus changed during native stack'
        except Exception as exc:observation_error=str(exc)
    estimate=len(targets)*average*(mode.get('frameSeconds') or 1.)
    wait_options=dict(timeout=min(1800,max(120,estimate*3+30)),on_status=observe,cancel=rig.cancel)
    if getattr(rig.mes,'native_stack_event_wait',False):
        wait_options['on_wait']=observe_stage
        if rig.report:rig.report(dict(action='waiting_native_completion',operation_id=(started or {}).get('id')))
    reply=rig.mes.wait(**wait_options)
    native_owned=rig.clearance.get('stack_acquisition')=='native_owned_stack'
    result=reply.get('lastResult') or {}
    if native_owned and not reply.get('pending') and not reply.get('uncertain'):
        if not started or result.get('id')!=started.get('id') or not reply['snapshot']['stopped']:
            raise RuntimeError('Stack result does not identify this native sequencer request')
        restored=rig.mes.restore_native_stack_settings(result['id'])
        if restored.get('stackSettingsRestored') is not True:
            raise RuntimeError('Native stack settings did not verify after restoration')
    if rig.cancel is not None and rig.cancel.is_set() and not reply.get('pending') and not reply.get('uncertain'):
        from mesc_reader_app.models import CancelledError
        raise CancelledError()
    pending=reply.get('pending') or {}
    if isinstance(pending,dict) and pending.get('externalFocusChangeObserved') and pending.get('nativeCaptureFinished'):
        rig.capture_history.append(dict(requestId=pending['id'],kind='native_stack',planes=len(targets),discarded=True,reason='external_focus_motion'))
        raise ExternalActuatorChange('Inactive focus changed during an exactly completed native stack; iteration discarded')
    if reply.get('pending') or reply.get('uncertain'):raise RuntimeError('Native stack outcome unresolved; no retry')
    if not result.get('finished') or result.get('error'):raise RuntimeError('Native stack did not finish; no matching volume accepted')
    after=reply['snapshot'];inactive='fastZUm' if rig.z_axis=='objective' else 'objectiveUm'
    if abs(after[inactive]-before[inactive])>.051 or not targets[0]-.051<=after['sumUm']<=targets[-1]+.051:raise RuntimeError('Unexpected native stack focus response')
    rig.expected_focus=np.array([after['objectiveUm'],after['fastZUm']])
    receipt=dict(requestId=result['id'],kind='native_stack',planes=len(targets),axis=rig.z_axis,averageFrames=average)
    if getattr(rig.mes,'native_stack_event_wait',False):receipt['completionMode']='event_wait'
    if native_owned:receipt.update(stackSettingsRestored=True,nativeTaskRetained=True)
    rig.capture_history.append(receipt)
    if observation_error:raise RuntimeError(observation_error)
    if changed:
        receipt['discarded']=True
        raise ExternalActuatorChange('Uncommanded XY motion during exactly completed native stack; iteration discarded')
    rig._check();rig._snapshot();rig._stage_snapshot()
    verified=rig.mes.verify_stack_result(result,download=True)
    folder=Path(verified['exportDirectory']);manifest=json.loads((folder/'manifest.json').read_text())
    if manifest['status']!='export_verified' or manifest['sourceUnit']!=verified['sourceUnit'] or manifest['sourceUnitUuid']!=verified['sourceUuid']:raise RuntimeError('Native stack export identity mismatch')
    channels=[c['name'] for c in manifest['channels']]
    pixels=np.stack([np.load(folder/c['file'],allow_pickle=False) for c in manifest['channels']])
    if pixels.ndim!=4 or pixels.shape[1]!=len(targets):raise RuntimeError('Native stack image dimensions mismatch')
    v=verified['viewport']['viewports'][0];b=verified['metadata'];q=np.asarray(v['geomTransRot'])
    viewport=dict(widthUm=v['width'],heightUm=v['height'],pixelNumberX=b['logicalDimSizes'][0],pixelNumberY=b['logicalDimSizes'][1],
        translationUm=v['geomTransTransl'],rotationQuaternion=q[[3,0,1,2]].tolist(),axisOrder=(rig.expected_viewport or {}).get('axisOrder','312'))
    if rig.expected_viewport is not None and not rig.same_viewport_geometry(viewport,rig.expected_viewport):raise RuntimeError('Native stack viewport changed')
    if abs(v['geomTransTransl'][2]-targets[0]-(rig.viewport_z_offset or 0))>.051:raise RuntimeError('Native stack first-plane focus convention changed')
    receipt.update(sourceUnit=verified['sourceUnit'],exportDirectory=str(folder));rig.last_step=step
    return dict(pixels=pixels,z_um=targets,pixel_size_xy_um=[float(b['pixelSizeX'][0]),float(b['pixelSizeY'][0])],channels=channels,viewport=viewport)
