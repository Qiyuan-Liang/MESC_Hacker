"""Compare an operator-performed Patterns-only import with pinned source metadata.
Mandatory: Do not modify ANY existing MES program, code, or installation file.
Pure offline audit. No loader, setter, rollback, native/API or serial connection.
"""
import argparse,json,math,sys
import numpy as np
from scipy.spatial.transform import Rotation
from pathlib import Path
root=Path(__file__).resolve().parents[1];sys.path.insert(0,str(root))
from roi_relocation.reconcile_pattern2 import differences

def compare(before,after,source_handle):
    a=json.loads((before/'report.json').read_text());b=json.loads((after/'report.json').read_text())
    sources=json.loads((before/'sources.json').read_text());s=next(x for x in sources if x['handle']==source_handle)
    metadata=s['metadata'];expected=metadata['MultiRoiProtocol']['scanPatterns'];mapping=metadata['CoordinateMap'];active=mapping['maps'][mapping['mainPatternMapIdx']]
    idx=active['patternIdx'];actual=b['collection'];p=actual['patterns'][idx];ep=expected['patterns'][idx]
    diff=differences(expected,actual);protocol=differences(a['protocol'],b['protocol'])
    focus=differences(a['focus'],b['focus']);changes=differences(a['collection'],actual)
    selected=[c for c in b['controls'] if c['tag']=='popupPatternSelector']
    pmt=[c for c in b['controls'] if c['tag']=='labelPMTInfo']
    spatial_fields={'scanMode','rotation','centerPoints','guideLine','layers','zOffsets','edgeSize','lineLength','transverseSize','driftLength','ribbonOrientation'}
    spatial=[d for d in differences(ep,p) if d['path'].split('/')[1] in spatial_fields]
    sampling=[d for d in differences(ep,p) if any(k in d['path'] for k in ('pixelSize','displayAverage','keepSample','sampleNumber'))]
    dims=metadata['BaseUnitMetadata']['logicalDimSizes'];grid=None
    if ep.get('scanMode')==3 and 'edgeSize' in p and min(p.get('pixelSizeX',0),p.get('pixelSizeY',0))>0:
        x=p['edgeSize']/p['pixelSizeX'];y=p['edgeSize']/p['pixelSizeY']
        grid=dict(pixelsPerRoiX=x,pixelsPerRoiY=y,sourceFrameXY=dims[:2],sourceMeasurementRois=len(active['measurementROIs']),
            nominalPatternGridMatchesRecording=math.isclose(x*len(active['measurementROIs']),dims[0]) and math.isclose(y,dims[1]),
            compiledAcquisitionVerified=False)
    approved_state=b['taskState']=='Stopped' and b['hardwareMode']['ao2pConfirmed'] and len(pmt)==1 and pmt[0]['visible'] and pmt[0]['text']==['PMT is OFF'] and not b.get('modalFigures')
    only_rotation=all(len(d['path'].split('/'))>=4 and d['path'].split('/')[3]=='rotation' for d in diff)
    angle=float(np.degrees((Rotation.from_quat(ep['rotation']).inv()*Rotation.from_quat(p['rotation'])).magnitude()))
    corner_check=None
    if ep.get('scanMode')==3 and p.get('scanMode')==3:
        half=ep['edgeSize']/2;offset=np.asarray([[-half,-half,0],[half,-half,0],[half,half,0],[-half,half,0]])
        old=Rotation.from_quat(ep['rotation']).apply(offset);new=Rotation.from_quat(p['rotation']).apply(offset)
        centers=np.asarray(ep['centerPoints'],float).T
        recorded=np.asarray(active['contours'],float).transpose(0,2,1)
        model_error=float(np.max(np.abs(recorded-(centers[:,None,:]+old[None,:,:]))))
        corner_check=dict(recordedContourModelErrorUm=model_error,
            impliedCornerDisplacementUm=np.linalg.norm(old-new,axis=1).tolist(),
            sourceContourModelValidated=model_error<1e-6,
            note='Geometry from recorded centers/edge/rotation and imported rotation; not acquired-pixel or independent physical metrology.')
    result=dict(sourceHandle=source_handle,sourceUnitUuid=metadata['BaseUnitMetadata']['uuid'],sourceFileUuid=s['file']['uuid'],
        nativePattern=idx+1,sourceRoiCount=len(active['measurementROIs']),sourceVsImportedCollectionDifferences=diff,
        baselineVsImportedCollectionDifferences=changes,protocolDifferences=protocol,focusDifferences=focus,
        activePatternDifferences=differences(ep,p),spatialDifferences=spatial,samplingDifferences=sampling,
        nominalGrid=grid,selectedPattern=selected[0]['value'] if len(selected)==1 else None,
        stoppedAo2pPmtOff=approved_state,modalFigures=b.get('modalFigures',[]),alignmentChanged=a['alignmentEnabled']!=b['alignmentEnabled'],
        exactRecordedCollectionImported=not diff,protocolAndFocusUnchanged=not protocol and not focus,
        onlyLibraryDifferenceIsRotation=bool(diff) and only_rotation,allRecordedNonRotationFieldsPreserved=only_rotation,
        orientationDifferenceDegrees=angle,nominalChessboardCornerChange=corner_check,
        storedPmtLabelOff=len(pmt)==1 and pmt[0]['text']==['PMT is OFF'],
        selectionControlVisible=selected[0]['visible'] if len(selected)==1 else None,
        nativeSerializedLibraryValidationPassed=not diff and not protocol and not focus and b['taskState']=='Stopped' and b['hardwareMode']['ao2pConfirmed'],
        visibleUiReadinessVerified=approved_state,
        commandIssuedByAudit=False,scanStartedByAudit=False,automaticTranslatedLoaderCommissioned=False,
        note='Native serialized-library/readback evidence only; no compiled scan fidelity, safe translated dispatch or cell identity claim.')
    return result

def main():
    parser=argparse.ArgumentParser();parser.add_argument('before',type=Path);parser.add_argument('after',type=Path);parser.add_argument('--source',default='12,0,3');args=parser.parse_args()
    result=compare(args.before,args.after,args.source)
    output=args.after/'comparison.json';output.write_text(json.dumps(result,indent=2),encoding='utf-8')
    print(json.dumps({k:v for k,v in result.items() if not k.endswith('Differences')},indent=2));print('Comparison:',output)

if __name__=='__main__':main()
