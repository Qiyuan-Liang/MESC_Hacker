"""Cell Map immutable volume coordinates and verified current-MES translation."""
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import uuid
import numpy as np
from scipy.spatial.transform import Rotation
from ..roi_transfer import transform_pattern,successful_match_record
from .storage import synchronize,json_value


def volume_affine(window):
    matrix=np.asarray(window.project.image_metadata.get('pixel_to_absolute_um'),float)
    if matrix.shape!=(4,4) or not np.isfinite(matrix).all() or not np.allclose(matrix[3],[0,0,0,1]):
        raise ValueError('Open a calibrated MES Z stack in Cell Map first. TIFF projects without an absolute MES frame cannot be exported to MES.')
    return matrix


def plane_reference(window,plane):
    stack=window.stack;affine=volume_affine(window)
    if stack is None or type(plane) is not int or not 0<=plane<stack.size_z:raise ValueError('Select a valid Cell Map plane.')
    spacing=np.linalg.norm(affine[:3,:3],axis=0);basis=affine[:3,:3]/spacing
    if min(spacing)<=0 or not np.allclose(basis.T@basis,np.eye(3),atol=1e-7) or not np.isclose(np.linalg.det(basis),1):
        raise ValueError('Cell Map needs an orthogonal calibrated volume frame.')
    origin=(affine@[0,0,plane,1])[:3];rotation=Rotation.from_matrix(basis).as_quat()
    metadata=window.project.image_metadata
    identity=metadata.setdefault('cell_map_volume_id',uuid.uuid4().hex)
    source=deepcopy(metadata.get('source_frame')) or dict(diskSource='Cell Map embedded volume '+identity,
        diskRevision=[identity],spaceName='Cell Map calibrated volume',scanner='embedded image coordinates')
    viewport=dict(width=float(stack.size_x*spacing[0]),height=float(stack.size_y*spacing[1]),
        geomTransTransl=origin.tolist(),geomTransRot=rotation.tolist())
    center=origin+basis@[viewport['width']/2,viewport['height']/2,0]
    pixels=np.stack([stack.plane(c,plane) for c in range(stack.size_c)]).copy()
    if not np.isfinite(pixels).all():raise ValueError('Cell Map reference pixels must be finite.')
    from ..femtoapi_transport import PROJECT_ROOT
    folder=PROJECT_ROOT/'runtime'/('cell_map_reference_'+uuid.uuid4().hex);folder.mkdir(parents=True)
    manifest=dict(viewport=viewport,sourceFrame=source,cellMapVolumeId=identity,
        referenceMeasurementPath=metadata.get('source_unit',window.project.image_path),
        selection=dict(kind='cell_map_slice',planeIndex0=plane,planeNumber1=plane+1,
                       stepUm=float(spacing[2]),planeCenterXYZ_um=center.tolist()),
        channels=[c.name for c in stack.channels],pixelSizeXY_um=spacing[:2].tolist(),readOnly=True)
    np.savez(folder/'reference.npz',pixels=pixels)
    (folder/'reference.json').write_text(json.dumps(manifest,allow_nan=False,default=json_value),encoding='utf-8')
    return dict(pixels=pixels,channels=manifest['channels'],pixel_size_xy_um=spacing[:2].tolist(),
                rotation_xyzw=rotation.tolist(),identity=manifest,inputManifest=str(folder/'reference.json'))


def main_match_fits_volume(window,record,reference_unit):
    """Only reuse a main-GUI match of this very source volume and calibrated grid."""
    metadata=window.project.image_metadata
    same_uuid=bool(metadata.get('source_uuid') and metadata['source_uuid']==getattr(reference_unit,'api_unit_uuid',None))
    revision=metadata.get('source_frame',{}).get('diskRevision')
    same_disk=(bool(revision) and not getattr(reference_unit,'api_handle',None) and metadata.get('source_unit')==getattr(reference_unit,'path',None)
        and metadata.get('source_file')==str(getattr(reference_unit,'source_file',''))
        and revision==record.get('sourceFrame',{}).get('diskRevision'))
    if not(same_uuid or same_disk):return False
    try:
        affine=volume_affine(window);old=record['evidence']['oldViewport']
        local=np.linalg.solve(affine,np.r_[old['geomTransTransl'],1])[:3]
        basis=Rotation.from_quat(old['geomTransRot']).as_matrix()
        spacing=np.linalg.norm(affine[:3,:3],axis=0)
        return bool(np.allclose(local[:2],0,atol=1e-5) and -1e-5<=local[2]<=window.stack.size_z-1+1e-5
            and np.allclose(basis,affine[:3,:3]/spacing,atol=1e-6)
            and np.isclose(old['width'],window.stack.size_x*spacing[0])
            and np.isclose(old['height'],window.stack.size_y*spacing[1]))
    except (KeyError,TypeError,ValueError,np.linalg.LinAlgError):return False


def current_match(window,allow_main=True):
    if getattr(window,'cell_match_record',None):return window.cell_match_record
    owner=getattr(window,'mesc_owner',None)
    record=getattr(owner,'roi_match_record',None)
    reference=getattr(getattr(owner,'matching_dialog',None),'reference_unit',None)
    if allow_main and record and reference and main_match_fits_volume(window,record,reference):return record
    return None


def current_to_volume(window,points):
    record=current_match(window)
    if record is None:return np.asarray(points,float)
    matrix=np.asarray(record['matrix'],float)
    points=np.asarray(points,float)
    return (points-matrix[:3,3])@matrix[:3,:3]


def exported_cells(window):
    synchronize(window.project)
    groups={g.group_id for g in window.project.groups if g.export_enabled}
    cells=[c for c in window.project.cells if c.group_id in groups]
    if not cells:raise ValueError('Check Export for a group containing cells in Cell Map.')
    return cells


def chessboard_proposal(window,template,slot,record=None):
    return cell_pattern_proposal(window,template,slot,'chessboard',record)


def line_proposal(window,template,slot,record=None):
    return cell_pattern_proposal(window,template,slot,'line',record)


def cell_pattern_proposal(window,template,slot,kind,record=None):
    record=deepcopy(record or current_match(window,allow_main=False))
    if not record or not(record.get('finalFocus') or {}).get('matlabPid'):
        raise ValueError('Run Match FOV in this Cell Map before Export to MES.')
    if type(slot) is not int or not 2<=slot<=16:raise ValueError('Select MES Pattern 2 through Pattern 16.')
    mode={'chessboard':3,'line':5}.get(kind)
    if mode is None or template.get('scanMode')!=mode or template.get('keepSampleNumberPerCycle') is not False:
        raise ValueError('Select an existing fixed-pixel '+('Line' if kind=='line' else 'Chessboard')+' sampling profile in MES. No sampling parameters are guessed.')
    cells=exported_cells(window)
    if kind=='line':
        cells=[c for c in cells if c.roi_kind=='line']
        if not cells:raise ValueError('No Line ROIs in groups checked Export. Draw a Line or choose Chessboard centers.')
    points=np.array([[c.physical_x,c.physical_y,c.physical_z] for c in cells],float)
    if not np.isfinite(points).all():raise ValueError('Cells need calibrated absolute MES coordinates.')
    original=deepcopy(template)
    if kind=='line':original['guideLine']=[np.asarray(c.anchors_um,float).T.tolist() for c in cells]
    else:original['centerPoints']=points.T.tolist()
    translated=transform_pattern(original,record['matrix'])
    proposal=dict(schema='translated-roi-preview-v1',sourceFrame=deepcopy(record['sourceFrame']),matchRecord=record,
        originalPattern=original,translatedPattern=translated,destinationSlot=slot,nativeWriteAllowed=True,
        cellIds=[c.cell_id for c in cells],roiKind=kind,parametersPreservedExceptGeometry=True)
    proposal['cellMapSelectionHash']=selection_hash(window)
    return proposal


def selection_hash(window):
    cells=exported_cells(window)
    return hashlib.sha256(json.dumps([dict(id=c.cell_id,group=c.group_id,kind=c.roi_kind,
                                     anchors=c.anchors,anchors_um=c.anchors_um,xyz=[c.physical_x,c.physical_y,c.physical_z])
                                     for c in cells],sort_keys=True,allow_nan=False).encode()).hexdigest()
