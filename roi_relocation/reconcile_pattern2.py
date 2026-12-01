"""Read-only reconciliation of kept Pattern2. No retry, restore or pattern setter.
Mandatory: Do not modify ANY existing MES program, code, or installation file.
"""
import json,sys
from pathlib import Path
root=Path(__file__).resolve().parents[1];sys.path[:0]=[str(root),str(root/'mesc_hacker_femtoapi/src')]
import numpy as np
from control_v5.controller import MesController,ROOT
from roi_relocation.load_pattern2_keep import call
from roi_relocation.core import coordinate_sets,encoded_xyz


def differences(a,b,path=''):
    if isinstance(a,dict) and isinstance(b,dict):
        return [r for k in sorted(set(a)|set(b)) for r in differences(a.get(k),b.get(k),path+'/'+k)]
    if isinstance(a,list) and isinstance(b,list):
        if len(a)!=len(b):return [dict(path=path,beforeLength=len(a),afterLength=len(b))]
        return [r for i,(x,y) in enumerate(zip(a,b)) for r in differences(x,y,path+'/'+str(i))]
    if a==b:return []
    return [dict(path=path,before=a,after=b)]


def main():
    original=ROOT/'runtime/pattern2_keep_9cc3260fdb454fa0b63abb6279cca831'
    before=json.loads((original/'6ac89efcba734796a7a9902d5eb80001/before.json').read_text())
    proposal=json.loads((original/'proposal.json').read_text());owner=MesController()
    folder=ROOT/'runtime'/('pattern2_reconcile_'+__import__('uuid').uuid4().hex);folder.mkdir()
    try:owner._claim();now=call(folder,'inspect')
    finally:owner.close()
    target=proposal['transformedLinePattern'];actual=now['collection']['patterns'][1]
    a=coordinate_sets(actual['guideLine']);b=coordinate_sets(target['guideLine']);assert len(a)==len(b)==20
    for x,y in zip(a,b):np.testing.assert_allclose(x,y,atol=1e-6,rtol=0)
    for field in ('pixelSize','driftLength','displayAverage','keepSampleNumberPerCycle','ribbonOrientation','scanMode'):
        assert actual[field]==target[field],field
    s=now['snapshot'];assert s['selectedPattern']==s['mainPatternStored']==2 and s['lineModeSelected']
    assert s['objectiveUm']==before['snapshot']['objectiveUm'] and s['fastZUm']==before['snapshot']['fastZUm']
    assert s['stopped'] and s['pmtOff'] and s['mode']['ao2pConfirmed']
    protocol=differences(before['protocol'],now['protocol']);assert not protocol,protocol
    other=[dict(nativeIndex=i+1,changes=differences(x,y)) for i,(x,y) in enumerate(zip(before['collection']['patterns'],now['collection']['patterns'])) if i!=1 and x!=y]
    # Keep exact collateral changes visible. Do not overwrite the failed write audit.
    result=dict(status='Pattern2_20_lines_kept_verified_by_readonly_reconciliation',writeAuditStatus='collateral_sampling_guard_triggered',
        guideCount=20,selectedVisiblePattern=2,lineModeSelected=True,pattern1IsReservedBackground=True,
        geometryPlacement='No-sample current-focus mock; not physical FOV registration',otherPatternChanges=other,
        protocolUnchanged=True,focusUnchanged=True,readback=s,restorationIssued=False,retryIssued=False,
        automationCommissioned=False,modeConversionSamplingSideEffectRequiresReview=True)
    (folder/'result.json').write_text(json.dumps(result,indent=2),encoding='utf-8')
    print(json.dumps(result,indent=2));print('Report:',folder/'result.json')

if __name__=='__main__':main()
