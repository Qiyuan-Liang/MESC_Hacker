"""One approved four-move focus/cache comparison, no retries or acquisition.
Mandatory: Do not modify ANY existing MES program, code, or installation file.
"""
import json,sys,time,uuid,subprocess
from pathlib import Path
root=Path(__file__).resolve().parents[1];sys.path.insert(0,str(root))
from control_v5.controller import MesController,ROOT,POWERSHELL

def main():
    folder=ROOT/'runtime'/('focus_validation_'+uuid.uuid4().hex);folder.mkdir();owner=MesController();reports=[]
    def call(action,**args):
        sub=folder/uuid.uuid4().hex;sub.mkdir();q=dict(id=sub.name,createdAt=time.time(),action=action,**args)
        (sub/'request.json').write_text(json.dumps(q),encoding='utf-8')
        def quote(p):return str(p).replace("'","''")
        entry=sub/'entry.m';entry.write_text('% Mandatory: Do not modify ANY existing MES program, code, or installation file.\n'+f"mesFocusTrialRequest='{quote(sub/'request.json')}';\nrun('{quote(ROOT/'validate_cached_focus_v2.m')}');\nclear mesFocusTrialRequest;",encoding='utf-8')
        p=subprocess.run([str(POWERSHELL),'-NoProfile','-File',str(ROOT/'automation_call.ps1'),'-Script',str(entry)],capture_output=True,text=True,timeout=20,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        (sub/'console.txt').write_text(p.stdout+p.stderr,encoding='utf-8');r=json.loads((sub/'reply.json').read_text());reports.append(r)
        if r['id']!=q['id'] or not r['ok']:raise RuntimeError(str(r))
        print(json.dumps(r),flush=True);return r
    try:
        owner._claim();before=call('begin')
        # Current negative objective has room for +1; never move beyond native max0.
        direction=1 if before['snapshot']['gui'][0]<-1 else -1
        for axis,delta in ((1,direction),(1,-direction),(2,1),(2,-1)):call('move',axis=axis,delta=delta)
    finally:
        owner.close();(folder/'result.json').write_text(json.dumps(reports,indent=2),encoding='utf-8');print('Report:',folder/'result.json',flush=True)

if __name__=='__main__':main()
