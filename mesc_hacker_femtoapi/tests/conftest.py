# Mandatory: Do not modify ANY existing MES program, code, or installation file.
import json
from pathlib import Path

import h5py
import numpy as np
import pytest


@pytest.fixture
def fixture_file(tmp_path):
    path = tmp_path/'small.mesc'
    with h5py.File(path, 'w') as f:
        bg = f.create_group('MSession_1/MUnit_0')
        bg.attrs.update(MethodType=1, ImageRole=1, XDim=20, YDim=20, ZDim=1, TStepInMs=100.)
        bg.attrs['ReferenceViewportJSON'] = json.dumps({'viewports': [{'width':20, 'height':20, 'geomTransTransl':[10,20,30], 'geomTransRot':[0,0,0,1]}]})
        for i, name in enumerate(['UG','UR']):
            bg.create_dataset(f'Channel_{i}', data=np.ones((1,20,20), dtype=np.uint16)*100)
            bg.attrs[f'Channel_{i}_Name'] = name
        u = f.create_group('MSession_0/MUnit_2')
        u.attrs.update(MethodType=6, ImageRole=0, XDim=5, YDim=7, ZDim=1, T0InMs=2., TStepInMs=.5,
                       Comment='A:test', BackgroundImagePath='/MSession_1/MUnit_0', LabelingOriginTransl=[10.,20.,30.])
        for i, name in enumerate(['UG','UR']):
            u.create_dataset(f'Channel_{i}', data=np.arange(35,dtype=np.uint16).reshape(1,7,5)+i*100)
            u.attrs[f'Channel_{i}_Name'] = name
            u.attrs[f'Channel_{i}_Conversion_ConversionLinearScale'] = 2.
            u.attrs[f'Channel_{i}_Conversion_ConversionLinearOffset'] = -10.
        u.attrs['CoordinateMapJSON'] = json.dumps({'mainPatternMapIdx':1,'maps':[{
            'measurementROIs':[{'lowerLeftFramePix':[1,1],'upperRightFramePix':[2,1]}, {'lowerLeftFramePix':[3,1],'upperRightFramePix':[5,1]}],
            'driftEndPoints':[[[10,12],[20,20],[30,30]],[[13,17],[21,21],[30,30]]]}]})
        u.attrs['MultiROIProtocolJSON'] = json.dumps({'protocol':{'scanners':{'mainPatternIndex':1}},'scanPatterns':{'patterns':[{'pixelSize':1}]}})
    return path


@pytest.fixture
def real_file():
    path = Path(__file__).resolve().parents[1]/'sample_data/Test_MESC.mesc'
    if not path.exists():
        pytest.skip('Optional local sample recording is not present')
    return path

