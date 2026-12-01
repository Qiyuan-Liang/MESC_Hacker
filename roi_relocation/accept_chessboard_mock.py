"""Explicit current no-specimen two-ROI translation acceptance; keep verified load.
Mandatory: Do not modify ANY existing MES program, code, or installation file.
No task construction/copy/delete, physical motion, scan, illumination or serial.
This is a configuration mock, not a tissue Match FOV or a released generic loader.
"""
import json,sys,time,uuid,subprocess
from pathlib import Path
root=Path(__file__).resolve().parents[1];sys.path[:0]=[str(root),str(root/'mesc_hacker_femtoapi/src')]
from roi_relocation.mes_config import MesPlacementReader
from roi_relocation.chessboard_mock import prepare
from control_v5.controller import ROOT,POWERSHELL
from mesc_reader_app.femtoapi_transport import ReadOnlyFemtoAPI

def main():
    expected=json.loads((ROOT/'runtime/pattern_import_audit_7bc722d0aeb043648d6b74f40b978d1b/report.json').read_text())
    folder=ROOT/'runtime'/('chessboard_mock_'+uuid.uuid4().hex);folder.mkdir()
    reader=MesPlacementReader();api=ReadOnlyFemtoAPI();result=dict(status='not_dispatched')
    try:
        placement=reader.inspect()['snapshot'];api.connect()
        base=api.unit_metadata('12,0,3','BaseUnitMetadata');file=api.query('getFileMetadata','12')
        if base['uuid']!='45f7fb67-1898-49f7-968e-dac391058dfd' or file['uuid']!='59bb0081-55db-47f0-afdc-f632943b86c6' or base['isBeingRecorded'] is not False:raise ValueError('Source identity/state changed')
        source=api.unit_metadata('12,0,3','MultiRoiProtocol')['scanPatterns']
        if source!=expected['collection']:raise ValueError('Reviewed exact-import profile no longer matches source')
        proposal=prepare(source['patterns'][1],placement)
        q=dict(id=folder.name,action='two_center_translation_mock',createdAt=time.time(),expected=expected,proposal=proposal)
        (folder/'request.json').write_text(json.dumps(q,allow_nan=False,indent=2),encoding='utf-8')
        def quote(p):return str(p).replace("'","''")
        entry=folder/'entry.m';entry.write_text('% Mandatory: Do not modify ANY existing MES program, code, or installation file.\n'+
            f"mesChessboardMockRequestFile = '{quote(folder/'request.json')}';\nrun('{quote(ROOT/'validate_chessboard_translation.m')}');\nclear mesChessboardMockRequestFile;\n",encoding='utf-8')
        out=subprocess.run([str(POWERSHELL),'-NoProfile','-File',str(ROOT/'automation_call.ps1'),'-Script',str(entry)],capture_output=True,text=True,encoding='utf-8',errors='replace',timeout=30,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        (folder/'console.txt').write_text(out.stdout+'\n'+out.stderr,encoding='utf-8')
        reply=json.loads((folder/'reply.json').read_text(encoding='utf-8'))
        if reply['id']!=q['id']:raise ValueError('Reply identity mismatch')
        result.update(status='verified_and_kept' if reply['ok'] else 'stopped_no_retry_no_restore',reply=reply,proposal=proposal)
        if not reply['ok']:raise ValueError(reply['error'])
        print(json.dumps({k:v for k,v in reply.items() if k!='collection'},indent=2))
    except Exception as exc:result['error']=str(exc);raise
    finally:
        reader.close();api.close();(folder/'result.json').write_text(json.dumps(result,indent=2),encoding='utf-8');print('Report:',folder/'result.json',flush=True)

if __name__=='__main__':main()
