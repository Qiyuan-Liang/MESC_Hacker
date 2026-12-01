"""One-shot passive native import baseline; no pattern mutation or acquisition.
Mandatory: Do not modify ANY existing MES program, code, or installation file.
No hardware getters, constructors, serial calls or callbacks. Source data is
read only through MESc's owner API; no external native-file handles are opened.
"""
import json,sys,time,uuid,subprocess
from pathlib import Path
root=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(root),str(root/'mesc_hacker_femtoapi/src')]
from control_v5.controller import MesController,ROOT,POWERSHELL
from mesc_reader_app.femtoapi_transport import ReadOnlyFemtoAPI

def main():
    folder=ROOT/'runtime'/('pattern_import_audit_'+uuid.uuid4().hex);folder.mkdir()
    owner=MesController();api=ReadOnlyFemtoAPI();result=dict(nativeMutationSent=False)
    try:
        owner._claim()
        q=dict(id=folder.name,action='inspect',createdAt=time.time())
        (folder/'request.json').write_text(json.dumps(q),encoding='utf-8')
        def quote(p):return str(p).replace("'","''")
        entry=folder/'entry.m'
        entry.write_text('% Mandatory: Do not modify ANY existing MES program, code, or installation file.\n'+
            f"mesImportAuditRequestFile = '{quote(folder/'request.json')}';\nrun('{quote(ROOT/'inspect_pattern_import.m')}');\nclear mesImportAuditRequestFile;\n",encoding='utf-8')
        r=subprocess.run([str(POWERSHELL),'-NoProfile','-File',str(ROOT/'automation_call.ps1'),'-Script',str(entry)],capture_output=True,text=True,encoding='utf-8',errors='replace',timeout=30,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        (folder/'console.txt').write_text(r.stdout+'\n'+r.stderr,encoding='utf-8')
        native=json.loads((folder/'report.json').read_text(encoding='utf-8'))
        if native['id']!=q['id'] or not native['ok']:raise ValueError(native.get('error','Native identity mismatch'))
        api.connect();catalog=api.inventory();(folder/'catalog.json').write_text(json.dumps(catalog,indent=2),encoding='utf-8')
        sources=[]
        for f in catalog:
            if '20260527_A75_ASAP7_pair' not in f['metadata'].get('path',''):continue
            for u in f['units']:
                if u['base'].get('comment') not in ('Good SS','Pair1_1'):continue
                h=u['handle'];m={k:api.unit_metadata(h,k) for k in ('BaseUnitMetadata','CoordinateMap','MultiRoiProtocol','Roi')}
                if m['BaseUnitMetadata']!=u['base'] or api.query('getFileMetadata',str(h).split(',')[0]).get('uuid')!=f['metadata']['uuid']:raise ValueError('Source identity changed')
                sources.append(dict(handle=h,file=f['metadata'],metadata=m))
        (folder/'sources.json').write_text(json.dumps(sources,indent=2),encoding='utf-8')
        result.update(passed=True,sourceCount=len(sources),taskState=native['taskState'],focus=native['focus'],hardwareMode=native['hardwareMode'])
    except Exception as exc:result.update(passed=False,error=str(exc));raise
    finally:
        owner.close();api.close();(folder/'api_audit.json').write_text(json.dumps(api.audit,indent=2),encoding='utf-8')
        (folder/'result.json').write_text(json.dumps(result,indent=2),encoding='utf-8');print('Report:',folder/'result.json',flush=True)
    print(json.dumps(result,indent=2))

if __name__=='__main__':main()
