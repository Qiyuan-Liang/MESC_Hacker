"""Read/verify the original pending stack; no repeated start or hardware owner.
Mandatory: Do not modify ANY existing MES program, code, or installation file.
Owner API reads and project bookkeeping only. A verified terminal result can
release the project pointer/interlock; native tasks, settings and callbacks stay.
"""
import argparse,json,subprocess,sys,time,uuid
from pathlib import Path
import numpy as np
ROOT=Path(__file__).resolve().parents[1];sys.path[:0]=[str(ROOT),str(ROOT/'mesc_hacker_femtoapi/src')]
from control_v5.controller import ROOT as CONTROL,POWERSHELL
from mesc_reader_app.femtoapi_transport import ReadOnlyFemtoAPI,normalize_handle,download_recording


def native_read(run,action,unit=None):
    folder=run/(action+'_'+uuid.uuid4().hex);folder.mkdir()
    q=dict(id=folder.name,runId=run.name.removeprefix('centered_native_'),action=action,createdAt=time.time(),expectedUnit=unit)
    (folder/'request.json').write_text(json.dumps(q,indent=2),encoding='utf-8')
    def quote(p):return str(p).replace("'","''")
    script=folder/'entry.m';script.write_text('% Mandatory: Do not modify ANY existing MES program, code, or installation file.\n'+
        f"mesReconcileNativeStackRequestFile='{quote(folder/'request.json')}';\nrun('{quote(CONTROL/'reconcile_native_stack.m')}');\nclear mesReconcileNativeStackRequestFile;\n",encoding='utf-8')
    out=subprocess.run([str(POWERSHELL),'-NoProfile','-File',str(CONTROL/'automation_call.ps1'),'-Script',str(script)],capture_output=True,text=True,encoding='utf-8',errors='replace',timeout=30,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    (folder/'console.txt').write_text(out.stdout+'\n'+out.stderr,encoding='utf-8')
    result=json.loads((folder/'report.json').read_text(encoding='utf-8'))
    if result.get('id')!=q['id'] or not result.get('ok'):raise RuntimeError(result.get('error','Unverified read'))
    return result


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--accept-operator-power10',action='store_true');args=parser.parse_args()
    marker=CONTROL/'runtime/NATIVE_START_UNRESOLVED.json';pending=json.loads(marker.read_text());run=ROOT/pending['nativeRun'];plan=json.loads((run/'plan.json').read_text())
    start=json.loads((run/pending['startRequest']/'reply.json').read_text());configured=json.loads((run/'configured.json').read_text())['configured']
    if start.get('id')!=pending['startRequest'] or start.get('accepted') is not True or start.get('startAttempted') is not True:raise ValueError('No exact original accepted-start receipt')
    native=native_read(run,'read')
    accepted_power_change=args.accept_operator_power10 and native.get('terminalIdentityConfirmed') is True and native.get('onlyOperatorAO15To10') is True
    if native.get('canReconcileFinished') is not True and not accepted_power_change:raise ValueError('Original terminal result or accepted profile differs: '+json.dumps(native))
    api=ReadOnlyFemtoAPI().connect()
    try:
        handle=normalize_handle(native['unitHandle'],3);session=','.join(handle.split(',')[:2]);catalog=api.inventory()
        fresh=[u['handle'] for f in catalog for u in f['units'] if u['handle'].startswith(plan['targetSession']+',') and u['handle'] not in plan['existingUnits']]
        if session!=plan['targetSession'] or fresh!=[handle] or any(u['base'].get('isBeingRecorded') is not False for f in catalog for u in f['units']):raise ValueError('Ambiguous new unit or active measurement')
        file=api.query('getFileMetadata',session.split(',')[0]);base=api.unit_metadata(handle,'BaseUnitMetadata');views=api.unit_metadata(handle,'ReferenceViewport')['viewports']
        if file['uuid']!=plan['targetFileUuid'] or base.get('zMode')!='fast' or base['logicalDimSizes']!=[configured['nx'],configured['ny'],7] or len(views)!=1:raise ValueError('Wrong result file/geometry/actuator')
        if base['displayAverage']!=configured['average'] or base['frameLoop']!=configured['average']:raise ValueError('Averaging changed')
        np.testing.assert_allclose(views[0]['geomTransTransl'],[*np.asarray(configured['firstXY']).reshape(2),plan['expectedFirstZUm']],atol=1e-6,rtol=0)
        np.testing.assert_allclose([base['pixelSizeZ'][0],base['maxZ']-base['minZ']],[4,24],atol=1e-7,rtol=0)
        cache,manifest=download_recording(api,handle)
        recordedDevices=api.unit_metadata(handle,'Device')['devices']
        recordedAO=[d['position'] for d in recordedDevices if d['name']=='AO']
        if recordedAO!=[15]:raise ValueError('Recorded baseline power differs from the verified original AO15 plan')
        if manifest['sourceUnitUuid']!=base['uuid'] or [c['name'] for c in manifest['channels']]!=plan['expectedChannels']:raise ValueError('Pixel unit/channel identity changed')
        if api.unit_metadata(handle,'BaseUnitMetadata')!=base or api.query('getFileMetadata',session.split(',')[0])['uuid']!=file['uuid']:raise ValueError('Source changed')
        result=dict(native,finished=True,apiVerified=True,unitUuid=base['uuid'],base=base,viewport=views[0],pixelExport=str(cache),originalStartRequest=pending['startRequest'],startReplayed=False,recordedAOPower=15,operatorApprovedCurrentAOPower=10 if accepted_power_change else 15)
        (run/'verified.json').write_text(json.dumps(result,indent=2),encoding='utf-8')
        released=native_read(run,'release_reference_operator_power10' if accepted_power_change else 'release_reference',native['unitHandle'])
        pending.update(resolved=True,resolution='Original accepted stack Finished and unique pixels verified; exact operator-approved Z-stack AO15to10 change only; library/held focus unchanged',resolutionEvidence=str(run/'verified.json'),operatorExplanation='Use 10; reuse baseline. Z-stack power is independent of Live Lasers and PMTs.',resolvedAtUnix=time.time(),projectReferenceReleased=released['projectReferenceReleased'],recordedBaselineAOPower=15,currentApprovedStackAOPower=10,remainingPlanes=14)
        marker.write_text(json.dumps(pending,indent=2),encoding='utf-8')
        print(json.dumps(dict(unit=handle,unitUuid=base['uuid'],native=native,pixelExport=str(cache),planesConsumed=pending['planesConsumed'],startReplayed=False,interlockResolved=True),indent=2))
    finally:api.close()


if __name__=='__main__':main()
