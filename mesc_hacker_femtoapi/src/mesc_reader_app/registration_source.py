"""Read-only registration inputs, including special-scan linked reference planes.

Mandatory: Do not modify ANY existing MES program, code, or installation file.
Only owner-API image/metadata reads; never open native MESc files externally.
"""
import json
from pathlib import Path
import re
import uuid

import numpy as np
from scipy.spatial.transform import Rotation

from .femtoapi_transport import ReadOnlyFemtoAPI, download_recording, normalize_handle, PROJECT_ROOT


def resolve_reference(handle, base):
    file_id=normalize_handle(handle,3).split(',')[0]
    path=base.get('backgroundImagePath')
    index=base.get('backgroundImageIdx')
    if path:
        match=re.fullmatch(r'/MSession_([0-9]+)/MUnit_([0-9]+)',path)
        if not match:raise ValueError('Unknown linked reference path syntax')
        parsed=[int(n) for n in match.groups()]
        if index is not None and index!=parsed:raise ValueError('Linked reference path/index mismatch')
        return normalize_handle([int(file_id),*parsed],3)
    if base.get('methodType')=='timeSeries' and base.get('logicalDimSizes',[0,0,0])[-1:]==[1]:
        return handle
    raise ValueError('Select a scan with a linked reference image, or a single-frame image')


def fetch_pair(reference_handle, stack_handle, progress=None, factory=ReadOnlyFemtoAPI, expected=None):
    reference_handle=normalize_handle(reference_handle,3);stack_handle=normalize_handle(stack_handle,3)
    api=factory().connect()
    root=PROJECT_ROOT/'runtime'/('fov_inputs_'+uuid.uuid4().hex);root.mkdir(parents=True)
    record=dict(referenceMeasurementHandle=reference_handle,stackHandle=stack_handle,
                readOnly=True,hardwareCommandsSent=False)
    def update(percent,text):
        if progress:progress(percent,text)
    try:
        files={h.split(',')[0]:api.query('getFileMetadata',h.split(',')[0]) for h in (reference_handle,stack_handle)}
        base=api.unit_metadata(reference_handle,'BaseUnitMetadata')
        stack_before=api.unit_metadata(stack_handle,'BaseUnitMetadata')
        for handle,b in ((reference_handle,base),(stack_handle,stack_before)):
            pinned=(expected or {}).get(handle,{})
            if pinned.get('unitUuid') and pinned['unitUuid']!=b.get('uuid'):
                raise ValueError('Recording identity changed; refresh FemtoAPI and reselect the input')
            if pinned.get('fileUuid') and pinned['fileUuid']!=files[handle.split(',')[0]].get('uuid'):
                raise ValueError('File identity changed; refresh FemtoAPI before matching')
        if base.get('isBeingRecorded') is not False:raise ValueError('Reference measurement is active or unknown')
        image_handle=resolve_reference(reference_handle,base)
        record.update(referenceMeasurementMetadata=base,referenceImageHandle=image_handle,fileMetadata=files)
        update(0,'Reading the exact stack through FemtoAPI')
        sd,sm=download_recording(api,stack_handle,lambda n,total:update(int(80*n/total),'Reading stack channel planes: %d/%d'%(n,total)))
        rd,rm=download_recording(api,image_handle,lambda n,total:update(80+int(10*n/total),'Reading linked reference image'))
        sb=sm['metadata']['BaseUnitMetadata'];rb=rm['metadata']['BaseUnitMetadata']
        if sb.get('uuid')!=stack_before.get('uuid'):raise ValueError('Stack identity changed during input loading')
        if sb.get('methodType')!='zStack' or sb['logicalDimSizes'][2]<3:raise ValueError('Target must be a completed Z stack')
        if rb.get('methodType')!='timeSeries' or rb['logicalDimSizes'][2]!=1:raise ValueError('Linked reference is not a single full-frame image')
        svs=sm['metadata']['ReferenceViewport']['viewports'];rvs=rm['metadata']['ReferenceViewport']['viewports']
        if len(svs)!=1 or len(rvs)!=1:raise ValueError('Multiple viewports require a dedicated geometry adapter')
        sv,rv=svs[0],rvs[0]
        rotation=Rotation.from_quat(sv['geomTransRot']);ref_rotation=Rotation.from_quat(rv['geomTransRot'])
        if (rotation.inv()*ref_rotation).magnitude()>1e-6:raise ValueError('Reference/stack rotations differ; translation-only adapter cannot be used')
        pitches=[]
        for b,v in ((sb,sv),(rb,rv)):
            pitch=np.array([b['pixelSizeX'][0],b['pixelSizeY'][0]],float)
            if not np.isfinite(pitch).all() or np.any(pitch<=0):raise ValueError('Unknown spatial calibration')
            if not np.allclose(pitch*np.array(b['logicalDimSizes'][:2]),[v['width'],v['height']],rtol=1e-6):
                raise ValueError('Pixel pitch/viewport size are inconsistent')
            pitches.append(pitch)
        if not np.allclose(*pitches,rtol=1e-6):raise ValueError('Different pixel sizes need a verified resampling adapter')
        sc={c['name']:c for c in sm['channels']};rc={c['name']:c for c in rm['channels']}
        names=[n for n in sc if n in rc]
        if not names:raise ValueError('No shared channel names')
        stack=np.stack([np.load(sd/sc[n]['file'],allow_pickle=False) for n in names])
        reference=np.stack([np.load(rd/rc[n]['file'],allow_pickle=False)[0] for n in names])
        dz=float(sb['pixelSizeZ'][0]);z=float(sb['minZ'])+np.arange(stack.shape[1])*dz
        if not np.isfinite(dz) or dz<=0 or abs(z[-1]-sb['maxZ'])>1e-5:raise ValueError('Stack depth calibration is inconsistent')
        stack_center=np.asarray(sv['geomTransTransl'])+rotation.apply([sv['width']/2,sv['height']/2,(z[-1]-z[0])/2])
        ref_center=np.asarray(rv['geomTransTransl'])+ref_rotation.apply([rv['width']/2,rv['height']/2,0])
        after=api.unit_metadata(reference_handle,'BaseUnitMetadata')
        if after.get('uuid')!=base.get('uuid') or resolve_reference(reference_handle,after)!=image_handle:
            raise ValueError('Reference measurement/linked image identity changed')
        for handle,info in files.items():
            if api.query('getFileMetadata',handle).get('uuid')!=info.get('uuid'):raise ValueError('Source file identity changed')
        record.update(channels=names,stackExport=str(sd),referenceExport=str(rd),
            stackMetadata=sm['metadata'],referenceMetadata=rm['metadata'],pixelSizeXY_um=pitches[0].tolist(),
            nominalReferenceCenterMinusStackCenterXYZ_um=(ref_center-stack_center).tolist(),
            stackCenterXYZ_um=stack_center.tolist(),referenceCenterXYZ_um=ref_center.tolist())
        update(100,'Read-only images verified')
        (root/'inputs.json').write_text(json.dumps(record,indent=2),encoding='utf-8')
        return reference,stack,z,record,root
    finally:
        (root/'api_audit.json').write_text(json.dumps(api.audit,indent=2),encoding='utf-8')
        api.close()
