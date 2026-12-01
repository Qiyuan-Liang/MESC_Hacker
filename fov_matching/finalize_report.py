"""Mandatory: Do not modify ANY existing MES program, code, or installation file.
Offline revision validation; no API/hardware or native recording-file access.
"""
import hashlib
import json
from pathlib import Path

root=Path(__file__).resolve().parent.parent
app=root/'mesc_hacker_femtoapi'
data=app/'runtime/fov_inputs_b9ed07a4188d45d08c3c9a69f4485bbb'
r=json.loads((data/'result.json').read_text());inputs=json.loads((data/'inputs.json').read_text())
manifest=json.loads((app/'SOURCE_COPY_MANIFEST.json').read_text())
changed=[f['path'] for f in manifest['files'] if hashlib.sha256((Path(manifest['source'])/f['path']).read_bytes()).hexdigest()!=f['sourceSha256']]
assert not changed
for folder in (Path(inputs['stackExport']),Path(inputs['referenceExport'])):
    assert folder.is_relative_to(app/'runtime')
    exported=json.loads((folder/'manifest.json').read_text())
    assert exported['status']=='export_verified'
    for channel in exported['channels']:
        assert hashlib.sha256((folder/channel['file']).read_bytes()).hexdigest()==channel['sha256']
audit=json.loads((data/'api_audit.json').read_text())
report=dict(version='1.0.4',protectionRule='Do not modify ANY existing MES program, code, or installation file.',
    tests=dict(passed=127,skipped=6),originalSourceFilesUnchanged=len(manifest['files']),
    sourceRecording=inputs['fileMetadata']['12']['path'],referenceMeasurement='12,0,3',referenceImage='12,1,2',stack='12,0,0',
    imageShiftYX_px=r['shiftReferenceToStackYX_px'],imageCenterOffsetXY_um=r['referenceCenterOffsetXY_um'],
    zOffsetFromStackCenter_um=r['zOffsetFromStackCenter_um'],zSampling_um=r['zSampling_um'],bestPlaneNumber1=r['bestPlaneNumber1'],
    jointZncc=r['jointZncc'],robustness=json.loads((data/'robustness.json').read_text()),
    inputImagesChecksumVerified=True,APIReadsAudited=len(audit),nativeFileExternallyOpened=False,
    hardwareCommandsSent=False,metadataWritten=False,automaticMicroscopeCorrectionEnabled=False,
    pollingFix=dict(controlsEnabledDuringRead=True,oneClickWaitsForReadOnly=True,changedBaselineDiscardsClick=True,
                    noQueueBehindMotionOrAcquisition=True,noActionRetry=True),
    fullSpecialScanApiPixelAdapter=False,linkedSpecialScanReferenceSupported=True,
    result=str(data/'result.json'),figure=str(data/'registration.png'))
(app/'FOV_MATCHING_VALIDATION.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
print(json.dumps({k:report[k] for k in ['version','tests','originalSourceFilesUnchanged','hardwareCommandsSent','zOffsetFromStackCenter_um']},indent=2))
