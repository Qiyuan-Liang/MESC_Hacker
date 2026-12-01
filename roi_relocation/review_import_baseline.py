"""Offline native/recorded pattern comparison; no MES/API connection.
Mandatory: Do not modify ANY existing MES program, code, or installation file.
"""
import json,sys
from pathlib import Path
root=Path(__file__).resolve().parents[1];sys.path.insert(0,str(root))
from roi_relocation.reconcile_pattern2 import differences

def main():
    folder=root/'control_v5/runtime/pattern_import_audit_22257d02180e4a8face02a214fcfb671'
    n=json.loads((folder/'report.json').read_text());sources=json.loads((folder/'sources.json').read_text())
    rows=[]
    for s in sources:
        m=s['metadata'];cm=m['CoordinateMap'];idx=cm['mainPatternMapIdx'];v=cm.get('coordinateMapFormatVersion',1)
        if v!=2:raise ValueError('Expected validated v2 map')
        active=cm['maps'][idx];library=m['MultiRoiProtocol']['scanPatterns'];p=library['patterns'][active['patternIdx']]
        rows.append(dict(handle=s['handle'],comment=m['BaseUnitMetadata']['comment'],unitUuid=m['BaseUnitMetadata']['uuid'],fileUuid=s['file']['uuid'],
            nativeSlot=active['patternIdx']+1,measurementRoiCount=len(active['measurementROIs']),sourcePatternCount=len(library['patterns']),
            targetMode=p['scanMode'],targetParameters={k:v for k,v in p.items() if k not in ('guideLine','centerPoints')},
            changedNativeSlots=[i+1 for i,(a,b) in enumerate(zip(n['collection']['patterns'],library['patterns'])) if a!=b],
            collectionDifference=differences(n['collection'],library)))
    result=dict(nativeBaseline=str(folder/'report.json'),sources=rows,configurationMutationsSent=False,
        nativeUIFailure='window id 65343880 no longer belongs to Mathworks.MATLAB.MATLAB.R2020b; current owner is Mathworks.MATLAB.MATLAB.R2020b',
        importContract='AOSpecialScanTask.loadPatterns(obj, scanPatternCollection) is present; constructor/source conversion semantics remain unvalidated. Protected loadPatterns(data) argument contract unknown.',
        nextStep='Native GUI Patterns-only benchmark with all device/illumination/protocol/viewport/tuning boxes unchecked, followed by exact whole-collection/focus/protocol audit. Do not guess protected function arguments.',
        nativeAutomationCommissioned=False)
    (folder/'review.json').write_text(json.dumps(result,indent=2),encoding='utf-8')
    for r in rows:print({k:r[k] for k in ('handle','comment','nativeSlot','measurementRoiCount','changedNativeSlots')})

if __name__=='__main__':main()
