"""Read the files/units already open in MESc, without opening native files.
Mandatory: Do not modify ANY existing MES program, code, or installation file.
"""
import json,sys,uuid
from pathlib import Path
root=Path(__file__).resolve().parents[1];sys.path[:0]=[str(root),str(root/'mesc_hacker_femtoapi/src')]
from mesc_reader_app.femtoapi_transport import ReadOnlyFemtoAPI
folder=root/'roi_relocation/runtime'/('catalog_'+uuid.uuid4().hex);folder.mkdir(parents=True)
api=ReadOnlyFemtoAPI().connect()
try:
    data=api.inventory()
    (folder/'catalog.json').write_text(json.dumps(data,indent=2),encoding='utf-8')
    for entry in data:
        print('FILE:',entry['metadata'].get('path'),'handle=',entry['metadata'].get('handle'),flush=True)
        for row in entry['units']:
            b=row['base']
            print(row['handle'],b.get('methodType'),str(b.get('comment',''))[:100],b.get('logicalDimSizes'),'active=',b.get('isBeingRecorded'),flush=True)
    print('Saved:',folder/'catalog.json',flush=True)
finally:
    api.close();(folder/'api_audit.json').write_text(json.dumps(api.audit,indent=2),encoding='utf-8')
