"""Read-only MESc target/unit baseline for a proposed operator-native dark capture.
Mandatory: Do not modify ANY existing MES program, code, or installation file.
No hardware connection, acquisition, file opening/saving, or metadata writes.
"""
import json,sys,uuid
from pathlib import Path
root=Path(__file__).resolve().parents[1];sys.path.insert(0,str(root/'mesc_hacker_femtoapi/src'))
from mesc_reader_app.femtoapi_transport import ReadOnlyFemtoAPI,normalize_handle

def main():
    api=ReadOnlyFemtoAPI();folder=root/'roi_relocation/runtime'/('native_capture_baseline_'+uuid.uuid4().hex);folder.mkdir()
    try:
        api.connect();session=normalize_handle(api.query('getCurrentSession'),2);catalog=api.inventory()
        target=api.query('getFileMetadata',session.split(',')[0])
        report=dict(currentSession=session,targetFile=target,catalog=catalog,activeUnits=[u['handle'] for f in catalog for u in f['units'] if u['base'].get('isBeingRecorded') is not False],acquisitionRequested=False)
        (folder/'report.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
        print(json.dumps(dict(session=session,targetPath=target.get('path'),activeUnits=report['activeUnits']),indent=2));print('Baseline:',folder/'report.json')
    finally:
        api.close();(folder/'api_audit.json').write_text(json.dumps(api.audit,indent=2),encoding='utf-8')

if __name__=='__main__':main()
