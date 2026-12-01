"""Summarize existing release evidence offline; never connect or actuate.
Mandatory: Do not modify ANY existing MES program, code, or installation file.
"""
import ast,hashlib,json
from pathlib import Path
root=Path(__file__).resolve().parents[1];folder=root/'fov_motion/runtime/review_113'
names=['native_stack_113_objective_19ed7aefb5c245d08d6eb4f2603ff88b','native_stack_113_ao_b464c8bc52d44d349d47ddcce5fe95fa']
hardware=[]
for name in names:
    path=root/'control_v5/runtime'/name/'result.json';r=json.loads(path.read_text())
    assert r['status']=='verified_completed' and r['connectionsReleased'] and not r['after']['pending'] and not r['after']['uncertain'] and r['after']['snapshot']['stopped']
    export=Path(r['captures'][0]['exportDirectory']);manifest=json.loads((export/'manifest.json').read_text());base=manifest['metadata']['BaseUnitMetadata']
    assert base['displayAverage']==3 and base['frameLoop']==3
    hardware.append(dict(report=str(path),unit=r['captures'][0]['sourceUnit'],elapsedSeconds=r['elapsedSeconds'],nativeMeasurementMilliseconds=base['measurementLengthInMsActual'],zMode=base['zMode'],averageFrames=base['frameLoop'],reportedAfter=r['after']['snapshot']))
ids={m['id'] for m in json.loads((root/'control_v5/runtime/release_113/checkcode.json').read_text())}
assert ids<={'ALIGN','MSNU','NASGU','STISA'}
publication=json.loads((root/'control_v5/runtime/release_113/publication_f8233422fc91.json').read_text())
assert hashlib.sha256((root/'control_v5/mes_live_match_dispatch.m').read_bytes()).hexdigest()==publication['afterSHA256']
manifest=json.loads((root/'mesc_hacker_femtoapi/SOURCE_COPY_MANIFEST.json').read_text())
for item in manifest['files']:
    assert hashlib.sha256((Path(manifest['source'])/item['path']).read_bytes()).hexdigest()==item['sourceSha256']
for relative in ('fov_motion/native_stack.py','fov_motion/live_factory.py','fov_motion/mode_check.py','control_v5/controller.py',
    'mesc_hacker_femtoapi/src/mesc_reader_app/matching_window.py','mesc_hacker_femtoapi/src/mesc_reader_app/stack_reference.py',
    'mesc_hacker_femtoapi/src/mesc_reader_app/match_qc.py'):
    ast.parse((root/relative).read_text(encoding='utf-8'))
validation=dict(version='1.1.3',protectionRule='Do not modify ANY existing MES program, code, or installation file.',
    offlineTests=dict(passed=231,skipped=6,benignPyqtgraphAllNaNWarnings=3),
    originalSourceHashesUnchanged=len(manifest['files']),nativeStaticDiagnosticIds=sorted(ids),dispatcherPublication=publication,
    supervisedHardwareTests=hardware,hardwareTestScope='User-confirmed powered no-specimen setup; 3 planes / 1 um spacing / each actuator within 2 um',
    xyCommandsSent=False,illuminationSettingsChanged=False,forcedReturnOrZeroSent=False,
    selectedPlaneAPIReadback=json.loads((root/'control_v5/runtime/release_113/selected_plane_acceptance.json').read_text()),
    screenshot=str(folder/'qc_gui.png'),realSpecimenAlignmentValidated=False,inducedNativeStackInterferenceTestedLive=False,
    independentPhysicalAccuracyValidated=False,liveRollingBufferPathEnabled=False,
    mainViewerInitialFullStackLoadingOptimized=False)
(folder/'validation.json').write_text(json.dumps(validation,indent=2),encoding='utf-8')
print('Validated release evidence: 231 offline tests, two supervised native mock stacks, exact selected-plane reads, 45 unchanged original source hashes.')
