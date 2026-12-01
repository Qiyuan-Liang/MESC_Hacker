"""One explicit native-owned centered AO stack; no project task copies.
Mandatory: Do not modify ANY existing MES program, code, or installation file.
User-authorized slide test only: seven planes, 4um step, +/-12um AO around fresh
focus, unchanged illumination and stationary objective/XY. No action retry,
automatic return, native callbacks replacement, serial or external MESc handle.
"""
import argparse,json,subprocess,sys,time,uuid
from pathlib import Path
import numpy as np
ROOT=Path(__file__).resolve().parents[1];sys.path[:0]=[str(ROOT),str(ROOT/'mesc_hacker_femtoapi/src')]
from control_v5.controller import MesController,POWERSHELL,ROOT as CONTROL
from mesc_reader_app.femtoapi_transport import ReadOnlyFemtoAPI,normalize_handle,download_recording


def call(action,run,plan):
    folder=run/(action+'_'+uuid.uuid4().hex);folder.mkdir()
    q=dict(id=folder.name,action=action,runId=run.name.removeprefix('centered_native_'),runFolder=str(run),createdAt=time.time(),expiresAt=plan['expiresAt'],expectedFocus=plan['expectedFocus'])
    (folder/'request.json').write_text(json.dumps(q,indent=2),encoding='utf-8')
    def quote(p):return str(p).replace("'","''")
    entry=folder/'entry.m';entry.write_text('% Mandatory: Do not modify ANY existing MES program, code, or installation file.\n'+
        f"mesNativeCenteredStackRequestFile='{quote(folder/'request.json')}';\nrun('{quote(CONTROL/'mes_native_centered_stack.m')}');\nclear mesNativeCenteredStackRequestFile;\n",encoding='utf-8')
    out=subprocess.run([str(POWERSHELL),'-NoProfile','-File',str(CONTROL/'automation_call.ps1'),'-Script',str(entry)],capture_output=True,text=True,encoding='utf-8',errors='replace',timeout=180 if action=='start' else 40,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    (folder/'console.txt').write_text(out.stdout+'\n'+out.stderr,encoding='utf-8')
    result=json.loads((folder/'reply.json').read_text(encoding='utf-8'))
    if result.get('id')!=q['id'] or result.get('ok') is not True:raise RuntimeError(result.get('error','Unverified native reply; no resend'))
    return result


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('action',choices=['configure','start','status','release']);p.add_argument('path',type=Path);a=p.parse_args()
    owner=MesController();api=ReadOnlyFemtoAPI();run=None
    try:
        owner._claim()
        if a.action=='configure':
            baseline=json.loads(a.path.read_text());
            if baseline['state']!='Stopped' or baseline['validatorIsNativeStack'] is not True or not baseline['endCallbacksEmpty']:raise ValueError('Require passive stopped native stack baseline')
            api.connect();catalog=api.inventory();session=normalize_handle(api.query('getCurrentSession'),2);file=api.query('getFileMetadata',session.split(',')[0])
            if any(u['base'].get('isBeingRecorded') is not False for f in catalog for u in f['units']):raise ValueError('A unit is recording')
            run=CONTROL/'runtime'/('centered_native_'+uuid.uuid4().hex);run.mkdir()
            plan=dict(scope='one operator-requested local slide AO stack',expectedFocus=baseline['focus'],expiresAt=time.time()+600,
                targetSession=session,targetFileUuid=file['uuid'],existingUnits=[u['handle'] for f in catalog for u in f['units']],
                expectedChannels=baseline['channels'],expectedFirstZUm=baseline['focus']['sumUm']-12,stepUm=4,layers=7,maximumAODisplacementUm=12,
                taskCopiesAllowed=False,illuminationChangesAllowed=False,physicalObjectiveOrXYMovesAllowed=False)
            (run/'plan.json').write_text(json.dumps(plan,indent=2),encoding='utf-8')
        else:
            run=a.path.resolve()
            if not run.is_relative_to(CONTROL/'runtime') or not run.name.startswith('centered_native_'):raise ValueError('Require this one-shot run folder')
            plan=json.loads((run/'plan.json').read_text())
        reply=call(a.action,run,plan)
        if a.action=='configure':(run/'configured.json').write_text(json.dumps(reply,indent=2),encoding='utf-8')
        if a.action=='status' and reply.get('finished'):
            api.connect();handle=normalize_handle(reply['unitHandle'],3);session=','.join(handle.split(',')[:2])
            if session!=plan['targetSession'] or handle in plan['existingUnits']:raise ValueError('Native result is not a new unit in the accepted session')
            file=api.query('getFileMetadata',handle.split(',')[0]);base=api.unit_metadata(handle,'BaseUnitMetadata');views=api.unit_metadata(handle,'ReferenceViewport')['viewports']
            configured=json.loads((run/'configured.json').read_text())['configured']
            if file['uuid']!=plan['targetFileUuid'] or base['isBeingRecorded'] is not False or base.get('methodType')!='zStack' or base.get('zMode')!='fast':raise ValueError('Wrong stack identity/state/actuator')
            if base['logicalDimSizes']!=[configured['nx'],configured['ny'],7] or len(views)!=1:raise ValueError('Wrong stack dimensions/viewport')
            v=views[0]
            np.testing.assert_allclose(v['geomTransTransl'],[*np.asarray(configured['firstXY']).reshape(2),plan['expectedFirstZUm']],atol=1e-6,rtol=0)
            np.testing.assert_allclose(v['geomTransRot'],[0,0,0,1],atol=1e-8,rtol=0)
            np.testing.assert_allclose([base['pixelSizeZ'][0],base['maxZ']-base['minZ']],[4,24],atol=1e-6,rtol=0)
            if base['displayAverage']!=configured['average']:raise ValueError('Averaging differs')
            directory,manifest=download_recording(api,handle)
            if [c['name'] for c in manifest['channels']]!=plan['expectedChannels']:raise ValueError('Channels differ')
            reply.update(apiVerified=True,unitUuid=base['uuid'],base=base,viewport=v,pixelExport=str(directory))
            (run/'verified.json').write_text(json.dumps(reply,indent=2),encoding='utf-8')
        print('Run:',run,flush=True);print(json.dumps(reply,indent=2),flush=True)
    finally:
        api.close();owner.close()


if __name__=='__main__':main()
