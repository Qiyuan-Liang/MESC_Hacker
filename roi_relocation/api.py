"""Read-only owner API inputs and private proposals; no native file handles.
Mandatory: Do not modify ANY existing MES program, code, or installation file.
"""
from pathlib import Path
from copy import deepcopy
import json,uuid
import numpy as np
from mesc_reader_app.femtoapi_transport import ReadOnlyFemtoAPI,normalize_handle,download_recording
from mesc_reader_app.match_reference import fetch_reference
from mesc_reader_app.registration_source import resolve_reference
from mesc_reader_app.femtoapi_source import method_number
from .core import active_map,roi_geometry,transform_geometry,transform_line_pattern

ROOT=Path(__file__).resolve().parents[1]
RUNTIME=ROOT/'roi_relocation/runtime'


def new_folder(prefix):
    folder=RUNTIME/(prefix+'_'+uuid.uuid4().hex);folder.mkdir(parents=True,exist_ok=False);return folder


def catalog(factory=ReadOnlyFemtoAPI):
    api=factory().connect()
    try:return api.inventory()
    finally:api.close()


def read_rois(handle,factory=ReadOnlyFemtoAPI):
    handle=normalize_handle(handle,3);api=factory().connect();folder=new_folder('source')
    try:
        file=api.query('getFileMetadata',handle.split(',')[0]);base=api.unit_metadata(handle,'BaseUnitMetadata')
        if base.get('isBeingRecorded') is not False:raise ValueError('ROI source must be inactive')
        if method_number(base.get('methodType')) not in (6,8,9,10,11):
            raise ValueError('Select a supported special scan with a recorded coordinate map')
        data={key:api.unit_metadata(handle,key) for key in ('CoordinateMap','MultiRoiProtocol')};data['BaseUnitMetadata']=base
        m,idx,index_base=active_map(data);rois=roi_geometry(data)
        protocol=data['MultiRoiProtocol']['protocol']
        pattern_idx=int(m['patternIdx']) if index_base==0 else int(protocol.get('mainPatternIndex',protocol.get('scanners',{}).get('mainPatternIndex',0)))-1
        patterns=data['MultiRoiProtocol']['scanPatterns']['patterns']
        if not 0<=pattern_idx<len(patterns):raise ValueError('Unknown recorded active pattern')
        if api.unit_metadata(handle,'BaseUnitMetadata')!=base or api.query('getFileMetadata',handle.split(',')[0]).get('uuid')!=file.get('uuid'):
            raise ValueError('ROI source identity/metadata changed while reading')
        identity=dict(handle=handle,unitUuid=base['uuid'],fileUuid=file['uuid'],filePath=file.get('path'),spaceName=base.get('spaceName'),scanner=base.get('scanner'))
        (folder/'metadata.json').write_text(json.dumps(data,indent=2),encoding='utf-8')
        linked=resolve_reference(handle,base)
        return dict(metadata=data,rois=rois,pattern=deepcopy(patterns[pattern_idx]),patternIndex0=pattern_idx,
            identity=identity,referenceHandle=linked,folder=str(folder),comment=base.get('comment',''))
    finally:
        (folder/'api_audit.json').write_text(json.dumps(getattr(api,'audit',[]),indent=2),encoding='utf-8');api.close()


def read_anchor(source,plane_index0=None,factory=ReadOnlyFemtoAPI):
    return fetch_reference(source['referenceHandle'],factory=factory,plane_index0=plane_index0)


def read_volume(handle,factory=ReadOnlyFemtoAPI,progress=None):
    handle=normalize_handle(handle,3);api=factory().connect()
    try:
        file=api.query('getFileMetadata',handle.split(',')[0]);before=api.unit_metadata(handle,'BaseUnitMetadata')
        if before.get('methodType')!='zStack':raise ValueError('This matching test requires a completed target Z stack')
        folder,manifest=download_recording(api,handle,progress)
        base=manifest['metadata']['BaseUnitMetadata'];views=manifest['metadata']['ReferenceViewport']['viewports']
        if len(views)!=1 or base['uuid']!=before['uuid']:raise ValueError('Ambiguous or changed stack identity')
        if api.query('getFileMetadata',handle.split(',')[0]).get('uuid')!=file.get('uuid'):raise ValueError('Stack file identity changed')
        pixels=np.stack([np.load(folder/c['file'],allow_pickle=False) for c in manifest['channels']])
        dz=float(base['pixelSizeZ'][0]);z=float(base['minZ'])+np.arange(pixels.shape[1])*dz
        if dz<=0 or not np.isfinite(z).all() or not np.isclose(z[-1],base['maxZ']):raise ValueError('Unknown Z coordinate calibration')
        return dict(pixels=pixels,channels=[c['name'] for c in manifest['channels']],viewport=views[0],z_um=z,
            pitch=[float(base['pixelSizeX'][0]),float(base['pixelSizeY'][0])],identity=dict(handle=handle,unitUuid=base['uuid'],fileUuid=file['uuid']),folder=str(folder))
    finally:api.close()


def proposal(source,transform,quality=None):
    changed=transform_geometry(source['metadata'],transform)
    before=source['rois'];after=roi_geometry(changed)
    rows=[]
    for a,b in zip(before,after):
        rows.append(dict(number=a['number'],old=a,new=b,deltaXYZ_um=(np.array(b['centerXYZ_um'])-a['centerXYZ_um']).tolist(),
            distanceFromOldAnchorUm=float(np.linalg.norm(np.array(a['centerXYZ_um'])-transform.old_anchor)),
            distanceFromNewAnchorUm=float(np.linalg.norm(np.array(b['centerXYZ_um'])-transform.new_anchor))))
    return dict(schema='roi-relocation-proposal-v1',units='um',source=source['identity'],sourceComment=source['comment'],
        transform=transform.as_dict(),quality=quality or {},rois=rows,transformedCoordinateMap=changed['CoordinateMap'],
        transformedLinePattern=transform_line_pattern(source['pattern'],transform) if source['pattern'].get('scanMode')==5 else None,
        stageEncoderCorrectionsApplied=False,hardwareCommandsAllowed=False,cellIdentityVerified=False)


def save_proposal(data):
    folder=new_folder('proposal');(folder/'proposal.json').write_text(json.dumps(data,indent=2,allow_nan=False),encoding='utf-8')
    import csv
    with (folder/'centers.csv').open('w',newline='',encoding='utf-8') as f:
        w=csv.writer(f);w.writerow(['roi','old_x_um','old_y_um','old_z_um','new_x_um','new_y_um','new_z_um','dx_um','dy_um','dz_um'])
        for r in data['rois']:w.writerow([r['number'],*r['old']['centerXYZ_um'],*r['new']['centerXYZ_um'],*r['deltaXYZ_um']])
    return folder
