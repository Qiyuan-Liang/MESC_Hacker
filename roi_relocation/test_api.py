"""Offline source identity and native scan-name compatibility checks.
Mandatory: Do not modify ANY existing MES program, code, or installation file.
No MES/API/hardware connection; all metadata below comes from a fake reader.
"""
from copy import deepcopy

import pytest
from roi_relocation import api


class FakeReader:
    def __init__(self, method='multiROIChessBoard', active=False):
        self.base = dict(uuid='local-unit', isBeingRecorded=active, methodType=method,
                         comment='Slide_ROI_test', backgroundImagePath='/MSession_1/MUnit_2',
                         backgroundImageIdx=[1,2], scanner='AO1', spaceName='space1')
        self.closed = False
        self.audit = []

    def connect(self):
        return self

    def close(self):
        self.closed = True

    def query(self, method, handle):
        assert method == 'getFileMetadata'
        return dict(uuid='local-file', path='local-test.mesc')

    def unit_metadata(self, handle, key):
        assert handle == '11,0,1'
        values = dict(BaseUnitMetadata=self.base,
            CoordinateMap=dict(coordinateMapFormatVersion=2, mainPatternMapIdx=0,
                maps=[dict(patternIdx=2, contours=[[[1,2,2,1],[3,3,4,4],[-100]*4]],
                           measurementROIs=[dict(lowerLeftFramePix=[0,0],upperRightFramePix=[7,7])])]),
            MultiRoiProtocol=dict(protocol=dict(mainPatternIndex=2),
                                 scanPatterns=dict(patterns=[{}, {}, dict(scanMode=3, edgeSize=28)])))
        return deepcopy(values[key])


@pytest.mark.parametrize('name',['multiROIChessBoard','multiROIChessboard','multiROIChessboardScan',8])
def test_native_chessboard_names_preserve_pattern_and_reference_identity(tmp_path,monkeypatch,name):
    monkeypatch.setattr(api,'RUNTIME',tmp_path)
    reader=FakeReader(name)
    result=api.read_rois('11,0,1',factory=lambda:reader)
    assert result['identity']['unitUuid']=='local-unit'
    assert result['referenceHandle']=='11,1,2'
    assert result['patternIndex0']==2
    assert result['pattern']['edgeSize']==28
    assert result['rois'][0]['centerXYZ_um']==[1.5,3.5,-100]
    assert reader.closed


@pytest.mark.parametrize('method,active,message',[('timeSeries',False,'supported special scan'),('multiROIChessBoard',True,'inactive')])
def test_refuses_nonspatial_or_active_sources(tmp_path,monkeypatch,method,active,message):
    monkeypatch.setattr(api,'RUNTIME',tmp_path)
    reader=FakeReader(method,active)
    with pytest.raises(ValueError,match=message):
        api.read_rois('11,0,1',factory=lambda:reader)
    assert reader.closed
