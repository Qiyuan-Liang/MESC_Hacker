"""One authorized seven-plane FastZ stack for the current slide.
Mandatory: Do not modify ANY existing MES program, code, or installation file.
No stage or objective move, optical power change, or ROI write.
"""
import json
import time
from pathlib import Path

import numpy as np

from roi_relocation.slide_relocation_trial import Trial
from roi_relocation.slide_trial_guards import check_stage
from mesc_reader_app.femtoapi_transport import normalize_handle
from mesc_reader_app.match_reference import fetch_reference
from mesc_reader_app.registration import register_plane_volume
from fov_motion.metric_grid import common_metric_images
from stage_xy.controller import Controller

SOURCE = '11,0,5'
SOURCE_UUID = '1bcfef90-e16c-4d54-a845-dc6f86a9be11'
FILE_UUID = 'ccb5273d-6069-4605-a4a5-b2689ed3b3a6'


def run():
    trial = Trial(dict(scope='Approved one seven-plane FastZ stack at 4 um, XY and Objective fixed'))
    try:
        trial.owner._claim()
        trial.api.connect()
        target = normalize_handle(trial.api.query('getCurrentSession'), 2)
        file = trial.api.query('getFileMetadata', target.split(',')[0])
        if target != '11,0' or file['uuid'] != FILE_UUID:
            raise ValueError('The expected disposable acquisition target is not selected.')
        trial.report.update(targetSession=target, targetFileUuid=FILE_UUID, expiresAt=trial.deadline)
        reference = fetch_reference(SOURCE, expected={SOURCE: dict(unitUuid=SOURCE_UUID, fileUuid=FILE_UUID)})
        initial = trial.script('inspect_native_stack_gui.m', 'before_selection')
        if (initial['state'] != 'Stopped' or not initial['mode']['ao2pConfirmed']
                or any(initial[name]['AO'] != 10 for name in ('deviceStart', 'deviceInterm', 'deviceStop'))):
            raise ValueError('Require idle AO 2P and the agreed Z-stack power of 10.')
        trial.stage = Controller()
        devices = [device for device in trial.stage.devices()
                   if device['serial'] == 'TP03852161-698754' and device['port'] == 'COM12']
        if len(devices) != 1:
            raise ValueError('The verified COM12 stage is unavailable.')
        trial.stage.connect(devices[0])
        trial.expected_stage = trial.stage.snapshot()
        check_stage(trial.expected_stage)
        if not initial['validatorIsNativeStack']:
            trial.script('select_native_stack_panel.m', 'select_native_stack_panel')
        trial.fresh_native()
        if any(trial.initial[name] != initial[name] for name in ('focus','deviceStart','deviceInterm','deviceStop')):
            raise ValueError('Optical power or focus changed during tab selection.')
        trial.report.update(initialNative=trial.initial, initialStage=trial.expected_stage)
        trial.save()
        stack = trial.stack('alignment_test1_fastz_only')
        if stack['channels'] != reference['channels']:
            raise ValueError('Recorded reference and target channels differ.')
        ref, volume, pitch = common_metric_images(reference['pixels'], stack['pixels'],
                                                   reference['pixel_size_xy_um'], stack['pitch'])
        origin_z = float(stack['record']['viewport']['geomTransTransl'][2])
        depths = origin_z + np.arange(7) * 4
        fit = register_plane_volume(ref, volume, pitch, depths)
        trial.report.update(state='one_fastz_stack_verified', reference=reference['identity'],
                            fit=fit, finalStage=trial.stage_snapshot(), finalNative=trial.fresh_native(),
                            finalPlacementVerified=False, roiWritesSent=False)
    except Exception as exc:
        trial.report.update(state='stopped', error=str(exc))
        if trial.report['stacks'] and not trial.report['stacks'][-1].get('projectReferenceReleased'):
            operation = trial.report['stacks'][-1]
            marker = Path(operation['nativeRun']).parent / 'NATIVE_START_UNRESOLVED.json'
            previous = json.loads(marker.read_text()) if marker.exists() else None
            if not previous or previous.get('resolved'):
                archived = marker.with_name(f'NATIVE_START_PRIOR_{int(time.time())}.json')
                if previous:
                    archived.write_text(json.dumps(previous, indent=2), encoding='utf-8')
                marker.write_text(json.dumps(dict(resolved=False, reason=str(exc), run=operation['nativeRun'],
                                                  trial=str(trial.folder), planesConsumed=7), indent=2),
                                  encoding='utf-8')
        raise
    finally:
        try:
            if trial.stage is not None:
                trial.stage.close()
        finally:
            try:
                trial.api.close()
            finally:
                trial.owner.close()
                trial.save()
                print('Report:', trial.folder, flush=True)


if __name__ == '__main__':
    run()
