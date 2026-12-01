"""Explicit no-specimen Live test; execute only with current operator permission.

Mandatory: Do not modify ANY existing MES program, code, or installation file.
Existing-session COM only. No XY driver, illumination/settings setters, native
task copy, recording, action replay or return after an uncertain result.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import sys
import subprocess
import time
import uuid

import numpy as np
from scipy.io import loadmat

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from control_v5.controller import MesController, POWERSHELL


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('axis', choices=('objective', 'ao'))
    parser.add_argument('--motion', action='store_true', help='Also sample -1, 0, +1 um and return to the accepted origin')
    parser.add_argument('--stop-existing-live', action='store_true', help='Explicitly authorized one-shot native Live stop before testing')
    args = parser.parse_args()
    directory = ROOT / 'control_v5/runtime' / ('live_acceptance_' + uuid.uuid4().hex)
    directory.mkdir()
    mes = MesController(dispatcher_name='mes_live_readout_dispatch.m')
    report = dict(axis=args.axis, motion=args.motion, samples=[], commands=[], released=False)
    def save():
        (directory / 'result.json').write_text(json.dumps(report, indent=2, allow_nan=False), encoding='utf-8')
    def move(target):
        before = mes.status()['snapshot']
        key, other = ('objectiveUm', 'fastZUm') if args.axis == 'objective' else ('fastZUm', 'objectiveUm')
        delta = round(target - before[key], 1)
        if abs(delta) < .051:
            return
        if abs(delta) > 1.001:
            raise RuntimeError('One test request must be <=1 um')
        report['commands'].append(dict(axis=args.axis, deltaUm=delta, targetUm=target))
        save()
        mes.focus_relative(args.axis, delta)
        after = mes.wait(timeout=20)['snapshot']
        if abs(after[key] - target) > .051 or abs(after[other] - before[other]) > .051:
            raise RuntimeError('Unexpected focus response; stop without another move')
    def sample(label):
        before = mes.status()['snapshot']
        mode = before['hardwareMode']
        wait = mode['frameSeconds'] * (mode['displayAverage'] + 1)
        time.sleep(wait)
        started = time.monotonic()
        reply = mes.sample_live()
        result = reply['lastResult']
        if result['id'] != reply['id'] or result['provenance'] != 'pinned_native_live_sample' or not result['finished']:
            raise RuntimeError('Live result identity mismatch')
        path = Path(result['imageFile']).resolve()
        if path.parent.name != 'operation_' + reply['id'] or path.name != 'capture.mat' or not path.is_relative_to(ROOT / 'control_v5/runtime'):
            raise RuntimeError('Unexpected transfer path')
        data = loadmat(path, simplify_cells=True, mat_dtype=True)
        pixels = np.asarray(data['pixels'])
        z = float(np.asarray(data['viewport']['translationUm']).reshape(3)[2])
        after = reply['snapshot']
        if not np.isfinite(pixels).all() or abs(z - after['sumUm']) > .151 or any(abs(after[k] - before[k]) > .051 for k in ('objectiveUm', 'fastZUm')):
            raise RuntimeError('Live image/focus identity mismatch')
        record = dict(label=label, requestId=reply['id'], shape=list(pixels.shape),
            channels=np.asarray(data['channelNames']).reshape(-1).tolist(), imageZUm=z,
            objectiveUm=after['objectiveUm'], fastZUm=after['fastZUm'],
            averagingWaitSeconds=wait, readSeconds=time.monotonic()-started,
            sha256=hashlib.sha256(pixels.tobytes()).hexdigest())
        path.unlink()
        report['samples'].append(record)
        save()
        print(json.dumps(record), flush=True)
    try:
        if args.stop_existing_live:
            mes._claim()
            request = directory / 'stop_request.json'
            request.write_text(json.dumps(dict(authorizedStopLive=True, createdAt=time.time())), encoding='utf-8')
            entry = directory / 'stop_entry.m'
            entry.write_text("% Mandatory: Do not modify ANY existing MES program, code, or installation file.\n"
                "meszLiveStopRequestFile='"+str(request).replace("'", "''")+"';\n"
                "run('"+str(ROOT/'control_v5/stop_existing_live_once.m').replace("'", "''")+"');\n"
                "clear meszLiveStopRequestFile;\n", encoding='utf-8')
            stopped = subprocess.run([str(POWERSHELL), '-NoProfile', '-File', str(ROOT/'control_v5/automation_call.ps1'),
                '-Script', str(entry)], capture_output=True, text=True, timeout=20,
                creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
            (directory/'stop_console.txt').write_text(stopped.stdout+stopped.stderr, encoding='utf-8')
            stop_reply = json.loads((directory/'stop_reply.json').read_text(encoding='utf-8'))
            report['preparationStop'] = stop_reply
            if not stop_reply['stopped'] or stop_reply['error']:
                raise RuntimeError('Native Live stop needs review: '+stop_reply['error'])
        connected = mes.connect()
        before = connected['snapshot']
        report['before'] = before
        if not before['stopped'] or not before['hardwareMode']['ao2pConfirmed'] or connected.get('pending') or connected.get('uncertain'):
            raise RuntimeError('Require stopped AO 2P with reconciled focus')
        profile = mes._call('inspect_profile')['profileJSON']
        mes._call('authorize_run', dict(scope='supervised_match_fov', axis=args.axis,
            maximumDeltaUm=2, maximumStepUm=1, captureBudget=4, maximumExternalRestarts=0,
            objectiveOriginUm=before['objectiveUm'], aoOriginUm=before['fastZUm'],
            globalObjectiveOriginUm=before['objectiveUm'], globalAOOriginUm=before['fastZUm'],
            expiresAtUnix=time.time()+300, expectedProfileJSON=profile))
        mes.start_live()
        if not mes.snapshot.get('liveOwned'):
            raise RuntimeError('Native Live start was not confirmed')
        report['liveStartedFromPython'] = True
        save()
        sample('baseline')
        if args.motion:
            origin = before['objectiveUm'] if args.axis == 'objective' else before['fastZUm']
            for offset in (-1., 0., 1.):
                move(origin+offset)
                sample(str(offset))
            move(origin)  # Planned return only after all prior results are known.
        report['status'] = 'verified_native_live_sampling'
    except Exception as exc:
        report.update(status='stopped_error_no_retry', error=str(exc))
        print('STOPPED:', str(exc), flush=True)
        raise
    finally:
        try:
            if mes.token and not mes.transport_timed_out:
                status = mes.status()
                if not status.get('pending') and not status.get('uncertain'):
                    if status['snapshot'].get('liveOwned'):
                        stopped = mes.stop_live()
                        if stopped.get('pending'):
                            mes.wait(timeout=15)
                    final = mes.status()
                    report['after'] = final
                    if final['snapshot']['stopped'] and not final.get('pending') and not final.get('uncertain'):
                        mes.detach()
                        mes.close()
                        report['released'] = True
        except Exception as exc:
            report['cleanupError'] = str(exc)
        save()
        print('Report:', str(directory / 'result.json'), flush=True)


if __name__ == '__main__':
    main()
