"""Rigid coordinate transforms for recorded ROIs. Distances are micrometers.
Mandatory: Do not modify ANY existing MES program, code, or installation file.
No device/controller imports, actuation, native setter or file access.
"""
from dataclasses import dataclass
from copy import deepcopy
import numpy as np
from scipy.spatial.transform import Rotation


def xyz(value):
    a=np.asarray(value,float)
    if a.shape[-1:]!=(3,) or not np.isfinite(a).all():raise ValueError('Require finite XYZ coordinates in micrometers')
    return a


@dataclass(frozen=True)
class RigidTransform:
    rotation:np.ndarray
    old_anchor:np.ndarray
    new_anchor:np.ndarray
    method:str='anchor_translation'

    def __post_init__(self):
        r=np.array(self.rotation,float,copy=True);a=np.array(self.old_anchor,float,copy=True);b=np.array(self.new_anchor,float,copy=True)
        if r.shape!=(3,3) or a.shape!=(3,) or b.shape!=(3,) or not np.isfinite(r).all() or not np.isfinite([a,b]).all():raise ValueError('Invalid transform dimensions')
        if not np.allclose(r.T@r,np.eye(3),atol=1e-8) or not np.isclose(np.linalg.det(r),1,atol=1e-8):raise ValueError('Require a proper rigid rotation; scaling/reflection are not allowed')
        for key,value in (('rotation',r),('old_anchor',a),('new_anchor',b)):
            value.setflags(write=False);object.__setattr__(self,key,value)

    def points(self,value):return (xyz(value)-self.old_anchor)@self.rotation.T+self.new_anchor
    def vectors(self,value):return xyz(value)@self.rotation.T
    def inverse(self):return RigidTransform(self.rotation.T,self.new_anchor,self.old_anchor,self.method+'_inverse')
    def as_dict(self):
        matrix=np.eye(4);matrix[:3,:3]=self.rotation;matrix[:3,3]=self.new_anchor-self.rotation@self.old_anchor
        return dict(schema='roi-rigid-transform-v1',units='um',direction='old_MES_scan_XYZ_to_current_MES_scan_XYZ',
            method=self.method,rotation=self.rotation.tolist(),oldAnchorXYZ_um=self.old_anchor.tolist(),newAnchorXYZ_um=self.new_anchor.tolist(),
            homogeneousMatrix=matrix.tolist(),hardwareCommandsAllowed=False,cellIdentityVerified=False)


def anchor_transform(old_anchor,new_anchor,rotation=None):
    return RigidTransform(np.eye(3) if rotation is None else rotation,old_anchor,new_anchor)


def fit_landmarks(old,new,tolerance_um=1.):
    if not np.isfinite(tolerance_um) or tolerance_um<=0:raise ValueError('Positive finite landmark tolerance required')
    a=xyz(old);b=xyz(new)
    if a.ndim!=2 or a.shape!=b.shape or len(a)<3:raise ValueError('At least 3 paired 3D landmarks are required')
    ac=a.mean(axis=0);bc=b.mean(axis=0);x=a-ac;y=b-bc
    if np.linalg.matrix_rank(x,tol=1e-7)<2 or np.linalg.matrix_rank(y,tol=1e-7)<2:raise ValueError('Landmarks must not be collinear')
    u,_,vt=np.linalg.svd(x.T@y);d=np.eye(3);d[-1,-1]=np.linalg.det(vt.T@u.T)
    transform=RigidTransform(vt.T@d@u.T,ac,bc,'paired_landmarks_rigid')
    residual=np.linalg.norm(transform.points(a)-b,axis=1)
    # Leave-one-out measures generalization only when the remaining fit is identifiable.
    held=[]
    if len(a)>=4:
        for i in range(len(a)):
            mask=np.arange(len(a))!=i
            try:t,_=fit_landmarks(a[mask],b[mask],tolerance_um) if len(a)==4 else _fit_without_holdout(a[mask],b[mask])
            except ValueError:continue
            held.append(float(np.linalg.norm(t.points(a[i])-b[i])))
    diagnostics=dict(residualsUm=residual.tolist(),rmsUm=float(np.sqrt(np.mean(residual**2))),maxUm=float(residual.max()),
        heldOutResidualsUm=held,withinTolerance=bool(residual.max()<=tolerance_um and (not held or max(held)<=tolerance_um)),
        independentCellIdentityVerified=False)
    return transform,diagnostics


def _fit_without_holdout(a,b):
    # Exactly three non-collinear pairs produce the same Kabsch fit without recursion.
    ac=a.mean(axis=0);bc=b.mean(axis=0);x=a-ac;y=b-bc
    if np.linalg.matrix_rank(x,tol=1e-7)<2 or np.linalg.matrix_rank(y,tol=1e-7)<2:raise ValueError('Collinear landmarks')
    u,_,vt=np.linalg.svd(x.T@y);d=np.eye(3);d[-1,-1]=np.linalg.det(vt.T@u.T)
    return RigidTransform(vt.T@d@u.T,ac,bc,'paired_landmarks_rigid'),{}


def center(viewport,depth_um=0.):
    return np.asarray(viewport['geomTransTransl'],float)+Rotation.from_quat(viewport['geomTransRot']).apply([viewport['width']/2,viewport['height']/2,depth_um])


def from_registration(old_viewport,current_viewport,result,current_min_z=0.):
    old_rotation=Rotation.from_quat(old_viewport['geomTransRot']);current_rotation=Rotation.from_quat(current_viewport['geomTransRot'])
    if (old_rotation.inv()*current_rotation).magnitude()>1e-6:raise ValueError('Image matcher currently requires parallel, equally oriented scan planes; use paired 3D landmarks for rotation')
    offset=np.array([*result['referenceCenterOffsetXY_um'],result['matchedZ_um']-current_min_z])
    return anchor_transform(center(old_viewport),center(current_viewport)+current_rotation.apply(offset))


def encoded_xyz(value):
    a=np.asarray(value,float)
    if a.ndim!=2 or a.shape[0]!=3 or a.shape[1]<1 or not np.isfinite(a).all():raise ValueError('Require recorded 3xN XYZ geometry')
    return a.T


def active_map(metadata):
    m=metadata['CoordinateMap'];version=m.get('coordinateMapFormatVersion',1)
    if version not in (1,2):raise ValueError('Unsupported coordinate map version')
    base=1 if version==1 else 0;idx=int(m['mainPatternMapIdx'])-base;maps=m['maps']
    if not isinstance(maps,list) or not 0<=idx<len(maps):raise ValueError('Unknown active coordinate map')
    for section in m.get('sections',[]):
        values=np.asarray(section.get('mapIdxs',[idx+base])).reshape(-1)
        if np.any(values-base!=idx):raise ValueError('Time-varying scan patterns require explicit per-section relocation')
    return maps[idx],idx,base


def coordinate_sets(value):
    try:a=np.asarray(value,float)
    except ValueError:return [np.asarray(v,float) for v in value]
    if a.ndim==2 and a.shape[0]==3:return [a]
    if a.ndim==3 and a.shape[1]==3:return list(a)
    # Ragged line lengths are permitted, but every segment is explicitly 3xN.
    return [np.asarray(v,float) for v in value]


def roi_geometry(metadata):
    m,idx,base=active_map(metadata);key='driftEndPoints' if 'driftEndPoints' in m else 'contours'
    sets=coordinate_sets(m[key]);bounds=m['measurementROIs'];bounds=bounds if isinstance(bounds,list) else [bounds]
    if len(sets)!=len(bounds):raise ValueError('ROI geometry/count mismatch')
    layers=encoded_xyz(m['layerOffsetVectors']) if 'layerOffsetVectors' in m else np.zeros((1,3))
    output=[]
    for i,(geometry,rect) in enumerate(zip(sets,bounds),1):
        outline=encoded_xyz(geometry);points=(outline[None]+layers[:,None]).reshape(-1,3)
        output.append(dict(number=i,kind='line' if key=='driftEndPoints' else 'contour',outlineXYZ_um=outline.tolist(),
            layerOffsetsXYZ_um=layers.tolist(),centerXYZ_um=points.mean(axis=0).tolist(),boundsXYZ_um=[points.min(axis=0).tolist(),points.max(axis=0).tolist()],measurementPixels=rect))
    return output


def transform_geometry(metadata,transform):
    out=deepcopy(metadata);m,idx,_=active_map(out)
    for key in ('driftEndPoints','contours'):
        if key in m:
            old=m[key];sets=coordinate_sets(old);values=[transform.points(encoded_xyz(v)).T.tolist() for v in sets]
            m[key]=values[0] if np.asarray(old,dtype=object).ndim==2 and len(sets)==1 else values
    if 'layerOffsetVectors' in m:m['layerOffsetVectors']=transform.vectors(encoded_xyz(m['layerOffsetVectors'])).T.tolist()
    return out


def transform_line_pattern(pattern,transform):
    if pattern.get('scanMode')!=5 or 'guideLine' not in pattern:raise ValueError('The first native loader supports Line patterns only')
    out=deepcopy(pattern)
    out['guideLine']=[transform.points(encoded_xyz(v)).T.tolist() for v in coordinate_sets(pattern['guideLine'])]
    out['rotation']=(Rotation.from_matrix(transform.rotation)*Rotation.from_quat(pattern['rotation'])).as_quat().tolist()
    return out
