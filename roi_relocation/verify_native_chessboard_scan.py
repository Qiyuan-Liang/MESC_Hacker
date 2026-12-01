"""Read-only verification of the operator's completed native Chessboard scan.
Mandatory: Do not modify ANY existing MES program, code, or installation file.
No scan, setter, motion, cleanup, serial, save or external native-file access.
"""
import json,sys,uuid
from pathlib import Path
import numpy as np
root=Path(__file__).resolve().parents[1];sys.path[:0]=[str(root),str(root/'mesc_hacker_femtoapi/src')]
from mesc_reader_app.femtoapi_transport import ReadOnlyFemtoAPI,normalize_handle,download_recording

def main():
    native=json.loads((root/'control_v5/runtime/sample_readiness_9c9178e24fa246beb9b57048b6f7d741/report.json').read_text())
    baseline=json.loads((root/'roi_relocation/runtime/native_capture_baseline_a2009d73b4284734858443c4c849d8d5/report.json').read_text())
    mock=json.loads((root/'control_v5/runtime/chessboard_mock_86e06468ed6142b28cee25c7a2110e1e/result.json').read_text())
    folder=root/'roi_relocation/runtime'/('native_scan_verified_'+uuid.uuid4().hex);folder.mkdir();api=ReadOnlyFemtoAPI();report={}
    try:
        assert native['state']=='Stopped' and native['mode']['ao2pConfirmed'] and native['specialTask']['result']['stopReason']=='Finished'
        handle=normalize_handle(native['specialTask']['result']['unitHandle'],3)
        assert handle=='11,0,0' and not any(u['handle']==handle for f in baseline['catalog'] for u in f['units'])
        assert native['focus']['objectiveUm']==-261.9 and native['focus']['fastZUm']==0
        api.connect();file=api.query('getFileMetadata','11');assert file['uuid']==baseline['targetFile']['uuid']
        metadata={k:api.unit_metadata(handle,k) for k in ('BaseUnitMetadata','ChannelInfo','CoordinateMap','MultiRoiProtocol','Roi')}
        base=metadata['BaseUnitMetadata'];assert base['uuid']=='483ab360-5e5e-4d7d-8dd4-8694f7ed5004' and base['isBeingRecorded'] is False
        assert base['methodType']=='multiROIChessBoard' and base['logicalDimSizes']==[16,8,209] and base['displayAverage']==1
        np.testing.assert_allclose([base['pixelSizeX'][0],base['pixelSizeY'][0]],[3.5,3.5],atol=0,rtol=0)
        assert metadata['MultiRoiProtocol']['scanPatterns']==mock['reply']['collection']
        cm=metadata['CoordinateMap'];assert cm['coordinateMapFormatVersion']==2
        active=cm['maps'][cm['mainPatternMapIdx']];assert active['patternIdx']==1 and len(active['measurementROIs'])==2
        corners=np.asarray(active['contours'],float).transpose(0,2,1)
        expected=np.asarray(mock['proposal']['cornersXYZ_um'],float);np.testing.assert_allclose(corners,expected,atol=1e-8,rtol=0)
        roi_bounds=[]
        for item in active['measurementROIs']:
            size=np.asarray(item['upperRightFramePix'])-item['lowerLeftFramePix']+1
            assert size.tolist()==[8,8];roi_bounds.append(item)
        directory,manifest=download_recording(api,handle,chunk_planes=512,require_viewport=False)
        assert manifest['status']=='export_verified' and manifest['sourceUnitUuid']==base['uuid']
        shapes={}
        for ch in manifest['channels']:
            a=np.load(directory/ch['file'],allow_pickle=False);assert a.shape==(209,8,16) and np.isfinite(a).all();shapes[ch['name']]=list(a.shape)
        assert set(shapes)=={'UG','UR'}
        assert api.unit_metadata(handle,'BaseUnitMetadata')==base and api.query('getFileMetadata','11')['uuid']==file['uuid']
        report=dict(passed=True,sourceUnit=handle,sourceUuid=base['uuid'],stopReason='Finished',method=base['methodType'],
            roiCount=2,perRoiGridXY=[8,8],pixelSizeXYUm=[3.5,3.5],displayAverage=1,channelShapes=shapes,
            frameIntervalMs=base['tStepInMs'],actualDurationMs=base['measurementLengthInMsActual'],
            plannedAndRecordedCornersAgree=True,entireRecordedLibraryMatchesVerifiedMock=True,
            cornerMaximumErrorUm=float(np.max(abs(corners-expected))),coordinatesXYZUm=corners.tolist(),roiPixelBounds=roi_bounds,
            nativeState='Stopped',focus=native['focus'],alignmentDisabled=not native['alignmentEnabled'],
            operatorInitiated=True,agentAcquisitionCommandsSent=False,physicalOpticalAccuracyVerified=False,
            pixelCache=str(directory),oldSourceFileOpenedExternally=False)
        (folder/'metadata.json').write_text(json.dumps(metadata,indent=2),encoding='utf-8')
    finally:
        api.close();(folder/'api_audit.json').write_text(json.dumps(api.audit,indent=2),encoding='utf-8');(folder/'result.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
        print('Report:',folder/'result.json');print(json.dumps({k:v for k,v in report.items() if k not in ('coordinatesXYZUm','roiPixelBounds')},indent=2))

if __name__=='__main__':main()
