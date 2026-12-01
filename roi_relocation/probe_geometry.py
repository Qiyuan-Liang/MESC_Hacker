"""Read inactive scan metadata only; no scan pixels or microscope operations.
Mandatory: Do not modify ANY existing MES program, code, or installation file.
"""
import json,sys,uuid
from pathlib import Path
root=Path(__file__).resolve().parents[1];sys.path[:0]=[str(root),str(root/'mesc_hacker_femtoapi/src')]
from mesc_reader_app.femtoapi_transport import ReadOnlyFemtoAPI
folder=root/'roi_relocation/runtime'/('geometry_'+uuid.uuid4().hex);folder.mkdir(parents=True)
def summary(value,depth=0):
    if depth>3:return type(value).__name__
    if isinstance(value,dict):return {k:summary(v,depth+1) for k,v in value.items()}
    if isinstance(value,list):return dict(length=len(value),first=summary(value[0],depth+1) if value else None)
    return value
api=ReadOnlyFemtoAPI().connect()
try:
    for handle in ('12,0,3','12,0,1'):
        metadata={}
        for item in ('BaseUnitMetadata','CoordinateMap','MultiRoiProtocol','ReferenceViewport','Roi'):
            try:metadata[item]=api.unit_metadata(handle,item)
            except ValueError as exc:metadata[item]=dict(unavailable=str(exc))
        (folder/(handle.replace(',','_')+'.json')).write_text(json.dumps(metadata,indent=2),encoding='utf-8')
        print(handle,json.dumps(summary(metadata)),flush=True)
    print('Saved:',folder,flush=True)
finally:api.close()
