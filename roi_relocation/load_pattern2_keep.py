"""Explicit user-requested Pattern2 load; leave verified ROIs in MES, no restore.
Mandatory: Do not modify ANY existing MES program, code, or installation file.
No acquisition, axis/laser/serial command, task copies or native-file writes.
"""
import json,sys,time,uuid,subprocess
from pathlib import Path
root=Path(__file__).resolve().parents[1];sys.path[:0]=[str(root),str(root/'mesc_hacker_femtoapi/src')]
import numpy as np
from control_v5.controller import MesController,ROOT,POWERSHELL
from roi_relocation import api
from roi_relocation.core import center,anchor_transform
HOLD=Path(__file__).with_name('PATTERN2_AUTOMATION_HOLD.json')


def call(folder,action,**parameters):
    if action=='load_keep' and HOLD.exists():raise RuntimeError('Pattern2 automation is on hold after native collateral sampling changes. Read-only reconciliation is allowed; do not replay the load.')
    child=folder/uuid.uuid4().hex;child.mkdir();q=dict(id=child.name,action=action,createdAt=time.time(),**parameters)
    (child/'request.json').write_text(json.dumps(q,allow_nan=False),encoding='utf-8')
    def quote(p):return str(p).replace("'","''")
    entry=child/'entry.m';entry.write_text('% Mandatory: Do not modify ANY existing MES program, code, or installation file.\n'+
        f"mesRoiPattern2Request = '{quote(child/'request.json')}';\nrun('{quote(ROOT/'mes_roi_pattern2.m')}');\nclear mesRoiPattern2Request;\n",encoding='utf-8')
    try:
        r=subprocess.run([str(POWERSHELL),'-NoProfile','-File',str(ROOT/'automation_call.ps1'),'-Script',str(entry)],capture_output=True,text=True,timeout=30,encoding='utf-8',errors='replace',creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        (child/'console.txt').write_text(r.stdout+'\n'+r.stderr,encoding='utf-8');reply=json.loads((child/'reply.json').read_text(encoding='utf-8'))
        if reply['id']!=q['id']:raise ValueError('Reply identity mismatch')
    except Exception as exc:
        if action=='load_keep':HOLD.write_text(json.dumps(dict(reason='Missing verified native reply',audit=str(child))),encoding='utf-8')
        raise RuntimeError('No verified reply. No retry or automatic restoration will run.') from exc
    if action=='load_keep' and reply.get('uncertain'):
        HOLD.write_text(json.dumps(dict(reason=reply.get('error','Uncertain native write'),audit=str(child))),encoding='utf-8')
    if not reply['ok']:raise RuntimeError(json.dumps(reply))
    return reply


def main():
    folder=ROOT/'runtime'/('pattern2_keep_'+uuid.uuid4().hex);folder.mkdir()
    owner=MesController();report=dict(userInstruction='Load20ROIs to visible Pattern2 and KEEP',restorationRequested=False)
    try:
        source=api.read_rois('12,0,3');ref=api.read_anchor(source)
        if source['comment'].casefold()!='mz_puff_1' or len(source['rois'])!=20:raise ValueError('Source identity/comment/count mismatch')
        owner._claim();before=call(folder,'inspect');report['before']=before;print('INSPECT:',json.dumps(before['snapshot']),flush=True)
        s=before['snapshot'];old=center(ref['identity']['viewport'])
        new=np.asarray(s['translation']).reshape(3)+np.asarray(s['rotation'])@[s['width']/2,s['height']/2,0];new[2]=s['objectiveUm']+s['fastZUm']
        proposal=api.proposal(source,anchor_transform(old,new),dict(mode='MES_placement_mock',acceptedForCoordinateProposal=False,note='No-sample configuration placement around current focus, not biological registration'))
        (folder/'proposal.json').write_text(json.dumps(proposal,indent=2),encoding='utf-8')
        reply=call(folder,'load_keep',beforeCollection=before['collection'],beforeProtocol=before['protocol'],beforeSnapshot=s,beforeAlignment=before['alignment'],pattern=proposal['transformedLinePattern'])
        report['after']=reply;report['status']='Pattern2_20_lines_verified_and_kept'
        print('KEPT LOADED:',reply['guideCount'],'ROIs in visible Pattern',reply['visiblePattern'],flush=True)
    except Exception as exc:report.update(status='stopped_no_retry_no_restore',error=str(exc));raise
    finally:
        owner.close();(folder/'result.json').write_text(json.dumps(report,indent=2),encoding='utf-8');print('Report:',folder/'result.json',flush=True)

if __name__=='__main__':main()
