"""Prepare a reviewed one-shot restoration after passive state reconciliation.
Mandatory: Do not modify ANY existing MES program, code, or installation file.
This file performs no MATLAB/API operation. Recovery execution needs operator approval.
"""
import json,sys,uuid
from pathlib import Path
root=Path(__file__).resolve().parents[1]


def main():
    backup=root/'control_v5/runtime/roi_config_1bab8ff3a92f4170a02e38de9e10df3e/95825da8de484b0e89d155f3bee6d7fc/before.json'
    state=root/'control_v5/runtime/roi_state_d4743bd7e4e8484fa3e940cf005ae88b/state.json'
    before=json.loads(backup.read_text());now=json.loads(state.read_text());a=before['collection'];b=now['collection']
    assert a['patterns'][1:]==b['patterns'][1:],'Another pattern changed: recovery preparation refused'
    old=a['patterns'][0];current=b['patterns'][0]
    changed=[key for key in old if old[key]!=current[key]]
    assert set(changed)=={'guideLine','keepSampleNumberPerCycle','pixelSize','driftLength'}
    assert old['displayAverage']==current['displayAverage']==1
    assert now['hardwareMode']['ao2pConfirmed'] and all(x['value']==0 for x in now['focus'])
    folder=root/'control_v5/runtime'/('roi_recovery_'+uuid.uuid4().hex);folder.mkdir()
    plan=dict(scope='Explicit operator-reviewed restoration, no scan/motion/laser/port action',
        backup=str(backup),reconciledState=str(state),changedFields=changed,
        oldGuideCount=len(old['guideLine']),loadedGuideCount=len(current['guideLine']),
        expectedCollection=b,originalCollection=a,expectedAlignment=now['alignmentEnabled'],originalAlignment=before['alignment'],
        expectedObjectiveUm=0,expectedFastZUm=0,displayAverageSetterForbidden=True)
    (folder/'plan.json').write_text(json.dumps(plan,indent=2),encoding='utf-8')
    entry="% Mandatory: Do not modify ANY existing MES program, code, or installation file.\n"
    entry+=f"mesRoiRecoveryPlan = '{str(folder/'plan.json').replace(chr(39),chr(39)*2)}';\n"
    entry+=f"run('{str(root/'control_v5/restore_reviewed_roi_config.m').replace(chr(39),chr(39)*2)}');\nclear mesRoiRecoveryPlan;\n"
    (folder/'entry.m').write_text(entry,encoding='utf-8');print(folder)

if __name__=='__main__':main()
