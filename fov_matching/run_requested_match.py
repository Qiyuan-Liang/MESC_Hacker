"""Mandatory: Do not modify ANY existing MES program, code, or installation file.
Read-only analysis of the user's selected measurement/reference versus stack.
"""
import json
from pathlib import Path
import sys
import time

ROOT=Path(__file__).resolve().parent.parent
sys.path.insert(0,str(ROOT/'mesc_hacker_femtoapi/src'))
from mesc_reader_app.registration_source import fetch_pair
from mesc_reader_app.registration import register_plane_volume

def progress(n,text):
    print(f'{n}% {text}',flush=True)

reference,stack,z,inputs,directory=fetch_pair('12,0,3','12,0,0',progress)
print('IMAGE INPUTS READY',reference.shape,stack.shape,directory,flush=True)
start=time.monotonic()
result=register_plane_volume(reference,stack,pixel_size_xy=inputs['pixelSizeXY_um'],z_positions_um=z,
    progress=lambda n,total: print(f'Matching plane {n}/{total}',flush=True) if n%5==0 else None)
result.update(inputManifest=str(directory/'inputs.json'),channels=inputs['channels'],
              runtimeSeconds=time.monotonic()-start,readOnly=True,
              referenceMeasurementHandle=inputs['referenceMeasurementHandle'],
              referenceImageHandle=inputs['referenceImageHandle'],stackHandle=inputs['stackHandle'],
              nominalReferenceCenterMinusStackCenterXYZ_um=inputs['nominalReferenceCenterMinusStackCenterXYZ_um'])
(directory/'result.json').write_text(json.dumps(result,indent=2,allow_nan=False),encoding='utf-8')
print('RESULT',directory/'result.json',flush=True)
print(json.dumps({k:v for k,v in result.items() if k not in ['znccProfile','perPlaneOptimizedZncc','perPlaneShiftYX_px','channelProfiles','zPositions_um']},indent=2),flush=True)
