"""Mandatory: Do not modify ANY existing MES program, code, or installation file.
Compare XY alignment scores on the same cached interior; no API or hardware.
"""
import json
from pathlib import Path
import sys

import numpy as np
from scipy import ndimage

root=Path(__file__).resolve().parent.parent
sys.path.insert(0,str(root/'mesc_hacker_femtoapi/src'))
from mesc_reader_app.registration import preprocess

directory=root/'mesc_hacker_femtoapi/runtime/fov_inputs_b9ed07a4188d45d08c3c9a69f4485bbb'
inputs=json.loads((directory/'inputs.json').read_text())
result=json.loads((directory/'result.json').read_text())
dy,dx=result['shiftReferenceToStackYX_px'];plane=result['bestPlaneIndex0']
def channels(key):
    folder=Path(inputs[key]).resolve()
    assert folder.is_relative_to(root/'mesc_hacker_femtoapi/runtime')
    manifest=json.loads((folder/'manifest.json').read_text())
    return {c['name']:np.load(folder/c['file'],allow_pickle=False) for c in manifest['channels']}
reference=channels('referenceExport');stack=channels('stackExport')
report=dict(referenceMeasurement='12,0,3',referenceImage='12,1,2',stack='12,0,0',
            planeNumber1=plane+1,shiftYX_px=[dy,dx],sameEvaluationRegion=True,
            hardwareCommandsSent=False,channels={})
def correlation(a,b):
    a=a.ravel().astype(float);b=b.ravel().astype(float)
    a-=a.mean();b-=b.mean()
    return float(np.sum(a*b)/np.sqrt(np.sum(a*a)*np.sum(b*b)))
for name in inputs['channels']:
    r=preprocess(reference[name][0]);s=preprocess(stack[name][plane])
    # One common interior for both scores, safely inside all interpolated pixels.
    margin=int(np.ceil(max(abs(dy),abs(dx))))+3
    yy,xx=np.mgrid[margin:s.shape[0]-margin,margin:s.shape[1]-margin]
    aligned=ndimage.map_coordinates(r,[yy-dy,xx-dx],order=1,mode='constant',cval=np.nan)
    assert np.isfinite(aligned).all()
    report['channels'][name]=dict(beforeXY=correlation(s[yy,xx],r[yy,xx]),
                                 afterXY=correlation(s[yy,xx],aligned))
report['jointBeforeXY']=float(np.mean([c['beforeXY'] for c in report['channels'].values()]))
report['jointAfterXY']=float(np.mean([c['afterXY'] for c in report['channels'].values()]))
(directory/'xy_effectiveness.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
print(json.dumps(report,indent=2))
