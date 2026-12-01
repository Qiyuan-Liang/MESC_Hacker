"""Explicit configuration-only test: inspect, load 20 source lines, verify, restore.
Mandatory: Do not modify ANY existing MES program, code, or installation file.
No task copies, acquisition, position/laser/serial command or native file write.
"""
import json,sys,uuid
from pathlib import Path
import numpy as np
root=Path(__file__).resolve().parents[1];sys.path[:0]=[str(root),str(root/'mesc_hacker_femtoapi/src')]
from roi_relocation import api
from roi_relocation.core import center,anchor_transform
from roi_relocation.mes_config import MesPatternConfig

def main():
    folder=api.new_folder('mes_load_acceptance');source=api.read_rois('12,0,3');reference=api.read_anchor(source)
    mes=MesPatternConfig();report=dict(scope='User-approved no-specimen, laser/PMT-off configuration-only test',source=source['identity'],acquisitionStarted=False)
    try:
        before=mes.inspect();report['inspect']=before;print('INSPECT:',json.dumps(before['snapshot']),flush=True)
        s=before['snapshot'];old=center(reference['identity']['viewport'])
        new=np.asarray(s['translation']).reshape(3)+np.asarray(s['rotation'])@[s['width']/2,s['height']/2,0]
        new[2]=s['objectiveUm']+s['fastZUm']
        transform=anchor_transform(old,new);proposal=api.proposal(source,transform,dict(mode='MES_placement_mock',acceptedForCoordinateProposal=False))
        (folder/'proposal.json').write_text(json.dumps(proposal,indent=2),encoding='utf-8')
        report['loaded']=mes.load(proposal['transformedLinePattern']);print('LOADED:',report['loaded']['guideCount'],'ROIs',flush=True)
        report['restored']=mes.restore();print('RESTORED: exact original collection',flush=True)
        report['status']='load_readback_restore_verified'
    except Exception as exc:
        report.update(status='stopped_error_no_retry',error=str(exc));print('STOPPED:',str(exc),flush=True);raise
    finally:
        if not mes.unknown:
            try:report['closed']=mes.close()
            except Exception as exc:report['closeError']=str(exc)
        (folder/'result.json').write_text(json.dumps(report,indent=2),encoding='utf-8');print('Report:',folder/'result.json',flush=True)

if __name__=='__main__':main()
