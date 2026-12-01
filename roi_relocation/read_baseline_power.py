"""Read acquisition power metadata for the exact completed pending baseline.
Mandatory: Do not modify ANY existing MES program, code, or installation file.
Owner API reads/private metadata copies only; no hardware or native-file writes.
"""
import json,sys,uuid
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'mesc_hacker_femtoapi/src'))
from mesc_reader_app.femtoapi_transport import ReadOnlyFemtoAPI


def main():
    api=ReadOnlyFemtoAPI().connect();folder=ROOT/'roi_relocation/runtime'/('baseline_power_'+uuid.uuid4().hex);folder.mkdir()
    try:
        base=api.unit_metadata('11,0,0','BaseUnitMetadata');file=api.query('getFileMetadata','11')
        if base['uuid']!='84464f90-51d7-499b-ab6d-48d6e54cd21c' or file['uuid']!='ccb5273d-6069-4605-a4a5-b2689ed3b3a6' or base['isBeingRecorded'] is not False:raise ValueError('Exact completed baseline identity changed')
        data=dict(BaseUnitMetadata=base,FileMetadata=file)
        for key in ('Device','AoSettings','FullFrameParams'):
            try:data[key]=api.unit_metadata('11,0,0',key)
            except ValueError as e:data[key]=dict(unavailable=str(e))
        if api.unit_metadata('11,0,0','BaseUnitMetadata')!=base:raise ValueError('Metadata changed during read')
        (folder/'metadata.json').write_text(json.dumps(data,indent=2),encoding='utf-8');print('Report:',folder/'metadata.json')
        print(json.dumps({k:v for k,v in data.items() if k not in ('BaseUnitMetadata','FileMetadata')},indent=2))
    finally:api.close()


if __name__=='__main__':main()
