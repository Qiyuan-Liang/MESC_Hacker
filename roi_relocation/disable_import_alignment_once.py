"""Reviewed single alignment-flag change for native Patterns-only validation.
Mandatory: Do not modify ANY existing MES program, code, or installation file.
No loader, motion, acquisition, illumination, serial, task copying or rollback.
"""
import json,sys,time,uuid,subprocess
from pathlib import Path
root=Path(__file__).resolve().parents[1];sys.path.insert(0,str(root))
from control_v5.controller import MesController,ROOT,POWERSHELL

def main():
    expected=ROOT/'runtime/pattern_import_audit_706a853e432d49a49b364dd6ce2bcda5/report.json'
    folder=ROOT/'runtime'/('import_alignment_off_'+uuid.uuid4().hex);folder.mkdir()
    q=dict(id=folder.name,action='disable_alignment_once',createdAt=time.time(),expected=json.loads(expected.read_text()))
    (folder/'request.json').write_text(json.dumps(q),encoding='utf-8')
    def quote(p):return str(p).replace("'","''")
    entry=folder/'entry.m';entry.write_text('% Mandatory: Do not modify ANY existing MES program, code, or installation file.\n'+
        f"mesImportAlignmentRequestFile = '{quote(folder/'request.json')}';\nrun('{quote(ROOT/'disable_pattern_import_alignment.m')}');\nclear mesImportAlignmentRequestFile;\n",encoding='utf-8')
    owner=MesController()
    try:
        owner._claim()
        out=subprocess.run([str(POWERSHELL),'-NoProfile','-File',str(ROOT/'automation_call.ps1'),'-Script',str(entry)],capture_output=True,text=True,encoding='utf-8',errors='replace',timeout=30,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        (folder/'console.txt').write_text(out.stdout+'\n'+out.stderr,encoding='utf-8')
        r=json.loads((folder/'reply.json').read_text(encoding='utf-8'))
        if r['id']!=q['id'] or not r['ok']:raise ValueError(r)
        print(json.dumps(r,indent=2))
    finally:owner.close();print('Audit:',folder,flush=True)

if __name__=='__main__':main()
