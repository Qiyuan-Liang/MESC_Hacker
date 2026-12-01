"""Offline timing review of immutable project requests and completed frame files.

Mandatory: Do not modify ANY existing MES program, code, or installation file.
No controller import, microscope/API connection, motion or acquisition. Times
come from request timestamps and local file writes; they are not detector timing.
"""
from pathlib import Path
import argparse
import collections
import json
import statistics

ROOT=Path(__file__).resolve().parents[1]


def summarize(values):
    return dict(n=len(values),median=round(statistics.median(values),3),minimum=round(min(values),3),maximum=round(max(values),3)) if values else None


def analyze(run):
    run=Path(run).resolve()
    if not run.is_relative_to(ROOT/'fov_motion/runtime'):raise ValueError('Use a private project run directory')
    approval=json.loads((run/'native_approval.json').read_text())
    receipts=list((ROOT/'control_v5/runtime').glob('client_*/'+approval['id']+'/request.json'))
    if len(receipts)!=1:raise ValueError('Native client identity is missing or ambiguous')
    client=receipts[0].parent.parent;commands=[];by_command=collections.defaultdict(list);captures=[]
    for path in client.glob('*/request.json'):
        request=json.loads(path.read_text());end=path.parent/'console.txt'
        if not end.is_file():continue
        elapsed=end.stat().st_mtime-request['createdAt']
        if elapsed<0:continue
        commands.append(request);by_command[request['command']].append(elapsed)
        if request['command']=='capture':
            terminal=ROOT/'control_v5/runtime'/('operation_'+request['id'])/'terminal.json'
            if terminal.is_file():captures.append((request['createdAt'],terminal.stat().st_mtime,request['id']))
    events=[json.loads(line) for line in (run/'events.jsonl').read_text().splitlines()]
    plane_start=None;plane_times=[]
    for event in events:
        if event['action'] in ('sampling_plane','matching_images'):
            if plane_start is not None:plane_times.append(event['time']-plane_start)
            plane_start=event['time'] if event['action']=='sampling_plane' else None
    captures.sort();post_complete=[]
    for a,b in zip(captures,captures[1:]):
        # Only adjacent scan planes, excluding iteration matching/XY correction.
        if any(e['action']=='matching_images' and a[0]<e['time']<b[0] for e in events):continue
        gap=b[0]-a[1]
        if gap>=0:post_complete.append(gap)
    result=dict(protectionRule='Do not modify ANY existing MES program, code, or installation file.',
        sourceRun=str(run),sourceClient=str(client),measurement='Request-to-helper-return and local native-completion export timestamps, not detector exposure timing',
        planeSeconds=summarize(plane_times),captureRequestToCompletionExportSeconds=summarize([b-a for a,b,_ in captures]),
        completionExportToNextCaptureRequestSeconds=summarize(post_complete),
        calls={name:dict(count=len(values),seconds=summarize(values),totalSeconds=round(sum(values),3)) for name,values in by_command.items()},
        scriptedStatusPollIntervalSeconds=.75,scriptedMinimumFocusObservationSeconds=.75,requiredFocusObservations=2,
        hardwareCommandsSentByAnalysis=False)
    out=run/'timing_review.json';out.write_text(json.dumps(result,indent=2),encoding='utf-8')
    print(json.dumps(result,indent=2));return result


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('run');analyze(parser.parse_args().run)
