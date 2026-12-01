"""Rigid ROI transfer proposals, no native configuration or hardware imports.
Mandatory: Do not modify ANY existing MES program, code, or installation file.
"""
from copy import deepcopy
import h5py
import json,time,uuid
import numpy as np
from scipy.spatial.transform import Rotation
from .femtoapi_transport import ReadOnlyFemtoAPI,normalize_handle
from .reader import active_scan_pattern, attributes, decode


def roi_load_guidance(error, scan_mode):
    """Translate a native load rejection into the operator's next action."""
    mode = {3: 'Chessboard', 5: 'Line'}.get(scan_mode, 'recorded')
    code = error.split(': ', 1)[0]
    if code == 'MatchedROI:Reconcile':
        return ('Previous ROI load still needs review',
                'MES is in a different state from the saved load audit. Check Pattern 2 and the other patterns in MES before applying another ROI load.')
    if any(text in error for text in ('No verified MES reply', 'needs reconciliation')) or code == 'MatchedROI:Readback':
        return ('Check ROI load in MES',
                'In MES, stop Live or recording. Choose the ROI load again for a read-only check of the previous write. The details identify the audit if the check cannot verify the outcome.')
    if code in {'MatchedROI:Profile', 'MatchedROI:Mode', 'MatchedROI:Geometry', 'MatchedROI:NativePrepare'}:
        return ('Recorded pattern could not be prepared',
                f'Check that the exported {mode} pattern contains its recorded absolute coordinates, orientation and sampling. The details show which native check failed.')
    if code == 'MatchedROI:Bounds':
        return ('ROI exceeds the AO scan range',
                'The details show the failing axis, footprint and calibrated AO limits. ROIs may lie outside the displayed FOV. For a Z limit, bring the Objective closer to the ROI depth; for X/Y, use a reachable reference or ROI layout.')
    if code == 'MatchedROI:ScanEnvelope':
        return ('Could not read AO scan limits',
                'Keep MES stopped in AO 2P mode and check the selected objective/calibration. The details identify the native limit query that failed.')
    if code in {'MatchedROI:Dialog', 'MatchedROI:Readiness', 'MatchedROI:NoMES'}:
        return ('Prepare MES for ROI loading',
                'Close any open Load parameters dialog with Cancel, stop Live or recording, and select AO 2P mode. If MES was restarted, run Match FOV again before loading.')
    if code.startswith('MESFocus:') or code in {'MatchedROI:Focus', 'MatchedROI:Viewport'}:
        return ('Check focus readback in MES',
                'Let the microscope settle and check its Objective and FastZ readouts in MES before loading again.')
    if code == 'MatchedROI:Expired':
        return ('Load request expired', 'Retry loading once MES is responsive.')
    if 'Z-control window owns' in error:
        return ('Release the microscope controls',
                'Close the other project Z control window after its operation ends, then retry.')
    return ('MES ROI load could not finish',
            'Check MES for an active acquisition or open dialog and review the details below before trying again.')

def native_load_block(record, pattern):
    if not (record.get('finalFocus') or {}).get('matlabPid'):
        return 'Match FOV must record the MES session.'
    if pattern.get('scanMode') not in (3, 5):
        return 'Native geometry loading supports Chessboard and Line. Export is available for this pattern.'
    return None


def frame_key(base,file_uuid):
    return dict(fileUuid=file_uuid,spaceName=base.get('spaceName'),scanner=base.get('scanner'))


def successful_match_record(result):
    if result.get('state')!='matched' or result.get('hardwareConvergenceVerified') is not True or result.get('requiresHardwareReconciliation'):
        raise ValueError('Require a successful reconciled live Match FOV')
    e=result['roiRelocationEvidence'];old=e['oldViewport'];new=e['currentViewport']
    r=Rotation.from_quat(old['geomTransRot']);cur=Rotation.from_quat(np.asarray(new['rotationQuaternion'])[[1,2,3,0]])
    # Each viewport supplies its own physical anchor. The transfer below is
    # a translation in the recorded XYZ space, not a change of view axes.
    a=np.asarray(old['geomTransTransl'])+r.apply([old['width']/2,old['height']/2,0])
    # Native captured viewport includes the actual Z. Never add stage displacement.
    b=np.asarray(new['translationUm']).reshape(3)+cur.apply([new['widthUm']/2,new['heightUm']/2,0])
    b+=cur.apply([*e['referenceOffsetXY_um'],0])
    if a.shape != (3,) or b.shape != (3,) or not np.isfinite([a, b]).all():
        raise ValueError('Invalid matched anchor coordinates')
    matrix=np.eye(4);matrix[:3,3]=b-a
    frame=e['sourceFrame']
    if not all(frame.get(k) for k in ('spaceName','scanner')) or not (
            frame.get('fileUuid') or (frame.get('diskSource') and frame.get('diskRevision'))):
        raise ValueError('Missing old recording coordinate-frame identity')
    return dict(id=uuid.uuid4().hex,createdAt=time.time(),sourceFrame=deepcopy(frame),matrix=matrix.tolist(),
        oldAnchorXYZ_um=a.tolist(),currentAnchorXYZ_um=b.tolist(),evidence=deepcopy(e),runDirectory=result.get('runDirectory'),
        finalFocus=deepcopy(result.get('nativeFocusFinal')), finalStageCounts=deepcopy(result.get('rawStageFinalCounts')),
        convention='old MES scan XYZ to current native MES scan XYZ in um',rotationEstimated=False)


def transform_pattern(pattern,matrix):
    m=np.asarray(matrix,float)
    if m.shape!=(4,4) or not np.isfinite(m).all() or not np.allclose(m[3],[0,0,0,1]) or not np.allclose(m[:3,:3].T@m[:3,:3],np.eye(3),atol=1e-8) or not np.isclose(np.linalg.det(m[:3,:3]),1):
        raise ValueError('A proper finite rigid4x4 transform is required')
    out=deepcopy(pattern);changed=False
    def points(v):
        a=np.asarray(v,float);single=a.shape==(3,)
        if single:a=a[:,None]
        if a.ndim!=2 or a.shape[0]!=3 or not np.isfinite(a).all():raise ValueError('Unknown recorded XYZ geometry')
        b=m[:3,:3]@a+m[:3,3,None];return b[:,0].tolist() if single else b.tolist()
    if 'centerPoints' in out:out['centerPoints']=points(out['centerPoints']);changed=True
    if 'guideLine' in out:
        value=out['guideLine']
        try:a=np.asarray(value,float)
        except ValueError:a=None
        single=a is not None and a.ndim==2 and a.shape[0]==3
        out['guideLine']=points(value) if single else [points(v) for v in value];changed=True
    if not changed:raise ValueError('Unsupported pattern geometry; no guessed conversion')
    if 'rotation' in out and not np.array_equal(m[:3,:3], np.eye(3)):
        out['rotation']=(Rotation.from_matrix(m[:3,:3])*Rotation.from_quat(out['rotation'])).as_quat().tolist()
    return out


def pattern_proposal(coordinate, protocol, record, **source):
    _, _, index, original = active_scan_pattern(coordinate, protocol, record['sourceFrame']['scanner'])
    blocked = native_load_block(record, original)
    return dict(schema='translated-roi-preview-v1', sourceFrame=deepcopy(record['sourceFrame']),
                matchRecord=deepcopy(record), recordedPatternIndex0=index, originalPattern=original,
                translatedPattern=transform_pattern(original, record['matrix']),
                parametersPreservedExceptGeometry=True, nativeWriteAllowed=blocked is None,
                blockReason=blocked, **source)


def read_disk_proposal(unit, record):
    from .match_reference import disk_signature, disk_source_frame

    signature = disk_signature(unit.file)
    if (unit.source_read_only or record['sourceFrame'].get('diskRevision') != list(signature)):
        raise ValueError('The disk source changed or differs from the matched recording')
    with h5py.File(unit.file, 'r') as file:
        attrs = attributes(file[unit.path])
        frame = disk_source_frame(attrs, unit.source_file or unit.file, signature)
        if frame != record['sourceFrame']:
            raise ValueError('Selected recording belongs to a different coordinate frame. Match that frame first.')
        if int(attrs['MethodType']) not in range(5, 13) or bool(attrs.get('IsBeingRecorded', False)):
            raise ValueError('Select a completed special scan')
        proposal = pattern_proposal(decode(attrs['CoordinateMapJSON']),
                                    decode(attrs['MultiROIProtocolJSON']), record, sourcePath=unit.path)
    if disk_signature(unit.file) != signature:
        raise ValueError('Disk source changed during ROI retrieval')
    return proposal


def read_proposal(handle,expected_uuid,record,factory=ReadOnlyFemtoAPI):
    handle=normalize_handle(handle,3);api=factory().connect()
    try:
        base=api.unit_metadata(handle,'BaseUnitMetadata');file=api.query('getFileMetadata',handle.split(',')[0])
        if base.get('uuid')!=expected_uuid or base.get('isBeingRecorded') is not False:raise ValueError('Source changed or is recording')
        if frame_key(base,file['uuid'])!=record['sourceFrame']:raise ValueError('Selected recording belongs to a different coordinate frame. Match that frame first.')
        from .femtoapi_source import method_number
        if method_number(base['methodType']) not in range(5,13):raise ValueError('Select a special scan')
        coordinate=api.unit_metadata(handle,'CoordinateMap');protocol=api.unit_metadata(handle,'MultiRoiProtocol')
        if api.unit_metadata(handle,'BaseUnitMetadata')!=base or api.query('getFileMetadata',handle.split(',')[0])['uuid']!=file['uuid']:raise ValueError('Source changed during read')
        return pattern_proposal(coordinate, protocol, record, sourceHandle=handle, unitUuid=base['uuid'])
    finally:api.close()
