"""Mandatory: Do not modify ANY existing MES program, code, or installation file.
Independent channel/crop checks from private cached arrays only.
"""
import json
from pathlib import Path
import sys
ROOT=Path(__file__).resolve().parent.parent
sys.path.insert(0,str(ROOT/'mesc_hacker_femtoapi/src'))
from mesc_reader_app.matching_window import load_cached_pair
from mesc_reader_app.registration import register_plane_volume
import numpy as np

directory=ROOT/'mesc_hacker_femtoapi/runtime/fov_inputs_b9ed07a4188d45d08c3c9a69f4485bbb'
r,v,inputs,baseline,_=load_cached_pair(directory)
z=np.asarray(baseline['zPositions_um'])
reports={}
for name,reference,stack in [('UG',r[:1],v[:1]),('UR',r[1:2],v[1:2]),('central_crop',r[:,64:-64,64:-64],v[:,:,64:-64,64:-64])]:
    result=register_plane_volume(reference,stack,inputs['pixelSizeXY_um'],z)
    reports[name]={k:result[k] for k in ['shiftReferenceToStackYX_px','zOffsetFromStackCenter_um','jointZncc','qualityFlags']}
    print(name,reports[name],flush=True)
(directory/'robustness.json').write_text(json.dumps(reports,indent=2),encoding='utf-8')
