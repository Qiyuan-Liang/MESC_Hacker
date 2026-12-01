"""Offline specimen-test review of saved passive state; never authorizes actuation.
Mandatory: Do not modify ANY existing MES program, code, or installation file.
No MES/API/serial connection, constructor, cleanup, scan or physical motion.
"""
import json,sys
from pathlib import Path
import numpy as np
from scipy.spatial.transform import Rotation
root=Path(__file__).resolve().parents[1];sys.path[:0]=[str(root),str(root/'mesc_hacker_femtoapi/src')]
from fov_motion.geometry_preflight import require_supported_reference,ReferenceGeometryRequired
from mesc_reader_app.reader import index_file,load_unit

def main():
    folder=root/'control_v5/runtime/sample_readiness_5b5c819635664602a73c899d9ec92602'
    native=json.loads((folder/'report.json').read_text())
    final=json.loads((root/'control_v5/runtime/pattern_import_audit_e4e9b8feaa6940a4a34dd868ed48be74/report.json').read_text())
    sources=json.loads((root/'control_v5/runtime/pattern_import_audit_22257d02180e4a8face02a214fcfb671/sources.json').read_text())
    v=native['rasterViewport'];vr=Rotation.from_quat(np.asarray(v['rotationWXYZ'])[[1,2,3,0]]);tr=np.asarray(v['translationUm']).reshape(3)
    patterns=[]
    for i,p in enumerate(final['collection']['patterns'],1):
        entry=dict(nativePattern=i,scanMode=p['scanMode'])
        if p['scanMode']==3:
            c=np.asarray(p['centerPoints'],float).reshape(3,-1).T;h=p['edgeSize']/2
            offsets=Rotation.from_quat(p['rotation']).apply([[-h,-h,0],[h,-h,0],[h,h,0],[-h,h,0]])
            corners=(c[:,None,:]+offsets[None,:,:]).reshape(-1,3);local=vr.inv().apply(corners-tr)
            margin=2*max(p['pixelSizeX'],p['pixelSizeY']);z=corners[:,2]-native['focus']['objectiveUm']
            clearance=min(local[:,0].min(),v['widthUm']-local[:,0].max(),local[:,1].min(),v['heightUm']-local[:,1].max())
            entry.update(roiCount=len(c),xyzMinUm=corners.min(axis=0).tolist(),xyzMaxUm=corners.max(axis=0).tolist(),
                viewportClearanceUm=float(clearance),requiredMarginUm=margin,objectiveRelativeZRangeUm=[float(z.min()),float(z.max())],
                insideConservativeConfigurationEnvelope=bool(clearance>=margin and max(abs(z))<=1000-margin),
                pixelGrid=[p['edgeSize']/p['pixelSizeX'],p['edgeSize']/p['pixelSizeY']],compiledScanVerified=False)
        else:entry.update(insideConservativeConfigurationEnvelope=None,note='Mode-specific whole-trajectory bounds not certified by this Chessboard review')
        patterns.append(entry)
    sequence=[]
    for scanner in native['protocol']['scanners']:
        channel=scanner.get('pattern',{});sequence.append(dict(scanner=scanner['name'],enabled=channel.get('enabled'),timeLineObjectIdxs=channel.get('timeLineObjectIdxs')))
    refs=[]
    previews=json.loads((root/'mesc_hacker_femtoapi/runtime/reference_roi_117_d6f9771987784133bb5b88b9baf7478b/result.json').read_text())['rows']
    for s in sources:
        p=s['metadata']['MultiRoiProtocol']['scanPatterns']['patterns'][1]
        cache=Path(next(x['privatePreview'] for x in previews if x['handle']==s['handle']))
        ref=load_unit(next(x for x in index_file(cache) if x.path==s['metadata']['BaseUnitMetadata']['backgroundImagePath']))
        try:require_supported_reference(dict(rotation_xyzw=ref.viewport.rotation));issue=None
        except ReferenceGeometryRequired as e:issue=str(e)
        refs.append(dict(handle=s['handle'],comment=s['metadata']['BaseUnitMetadata']['comment'],orientationIssue=issue,
            linkedReferenceRotationXYZW=ref.viewport.rotation.tolist(),referenceExtentUm=[ref.viewport.width_um,ref.viewport.height_um],
            currentExtentUm=[v['widthUm'],v['heightUm']],fovExtentsMatch=bool(np.allclose([ref.viewport.width_um,ref.viewport.height_um],[v['widthUm'],v['heightUm']]))))
    cleanup={}
    for name in ('AORasterScanTask','AOZStackTask','Sequence','FullFrameTaskIF'):
        methods=native['classes'][name]['methods']
        cleanup[name]=[m['name'] for m in methods if m['definingClass'] not in ('handle','matlab.mixin.Copyable') and any(x in m['name'].lower() for x in ('delete','dispose','release'))]
    report=dict(currentState=native['state'],focus=native['focus'],viewport=v,mainPatternStored=native['mainPatternStored'],
        serializedMainPatternIndex=native['protocol']['mainPatternIndex'],protocolPatternChannels=sequence,
        activePatternFootprint=patterns[1],storedPatternBounds=patterns,referenceOrientationChecks=refs,
        nativeCleanupMethods=cleanup,projectRootAppdataCopies=native['projectRootAppdata'],
        lifecycleConclusion='No safe disposal contract established by public signatures. No cleanup executed. Absence of project root appdata does not prove absence of persistent/registered copies.',
        automaticMatchingReady=False,translatedRoiScanReady=False,
        nextBoundedCheck='One operator-initiated dark native Capture in AO Special scan with the verified two-ROI Pattern2, no specimen and laser/PMTs OFF; pin native task completion/new unit and compare geometry/sampling. No project task copy.',
        nativeCaptureApprovedByThisReport=False,hardwareCommandsSent=False)
    (folder/'review.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
    print(json.dumps({k:report[k] for k in ('currentState','mainPatternStored','serializedMainPatternIndex','activePatternFootprint','protocolPatternChannels','automaticMatchingReady','translatedRoiScanReady')},indent=2))
    print('Review:',folder/'review.json')

if __name__=='__main__':main()
