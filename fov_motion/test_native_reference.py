"""Exact native reference identity tests using synthetic private MAT files only.

Mandatory: Do not modify ANY existing MES program, code, or installation file.
No hardware connection, native recording, movement or acquisition.
"""
import json
import numpy as np
import pytest
from scipy.io import savemat
from fov_motion import native_reference as source


def test_reference_receipt_binds_task_id_path_completion_and_native_xy_layout(tmp_path,monkeypatch):
    monkeypatch.setattr(source,'ROOT',tmp_path)
    task='a'*32;op=tmp_path/'control_v5/runtime'/('operation_'+task);op.mkdir(parents=True)
    vp=dict(widthUm=8,heightUm=6,pixelNumberX=4,pixelNumberY=3,rotationQuaternion=[1,0,0,0])
    raw=np.arange(24).reshape(4,3,2)
    savemat(op/'capture.mat',dict(pixels=raw,viewport=vp,channelNames=['UG','UR']))
    folder=tmp_path/'fov_motion/runtime';folder.mkdir(parents=True)
    path=folder/'reference.json';r=dict(imageFile=str(op/'capture.mat'),result=dict(id=task,finished=True,error='',imageFile=str(op/'capture.mat')))
    path.write_text(json.dumps(r))
    ref=source.read_reference(path,task)
    np.testing.assert_array_equal(ref['pixels'],raw.transpose(2,1,0))
    assert ref['pixel_size_xy_um']==[2,2]
    with pytest.raises(ValueError,match='identity'):source.read_reference(path,'b'*32)
    r['result']['finished']=False;path.write_text(json.dumps(r))
    with pytest.raises(ValueError,match='completed'):source.read_reference(path,task)
