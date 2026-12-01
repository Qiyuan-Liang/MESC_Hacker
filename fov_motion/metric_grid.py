"""Center-preserving micrometre grids for unequal FOVs; no hardware operations.
Mandatory: Do not modify ANY existing MES program, code, or installation file.
The two grid centers remain distinct anchors. Matching estimates their content
offset; source/current native origins are retained for the final XYZ transform.
"""
import numpy as np
from scipy import ndimage

def regrid_centered(images,pitch_xy,target_pitch_xy):
    a=np.asarray(images);old=np.asarray(pitch_xy,float);new=np.asarray(target_pitch_xy,float)
    if a.ndim<2 or not np.isfinite(a).all() or old.shape!=(2,) or new.shape!=(2,) or not np.isfinite([old,new]).all() or min(*old,*new)<=0:
        raise ValueError('Finite images and calibrated positive XY sampling required')
    if np.allclose(old,new,atol=1e-10,rtol=0):return a
    shape=np.asarray(a.shape[-2:]);ratio=old[::-1]/new[::-1]
    n=np.minimum(np.floor(shape*ratio+1e-9),np.floor((shape-1)*ratio+1e-9)+1).astype(int)
    if min(n)<16 or np.prod(n)>4_000_000:raise ValueError('Physical common grid must contain 16..4000000 pixels with >=16 per axis')
    y=(np.arange(n[0])-(n[0]-1)/2)/ratio[0]+(shape[0]-1)/2
    x=(np.arange(n[1])-(n[1]-1)/2)/ratio[1]+(shape[1]-1)/2
    yy,xx=np.meshgrid(y,x,indexing='ij')
    sigma=.5*np.sqrt(np.maximum((new[::-1]/old[::-1])**2-1,0))
    flat=a.reshape(-1,*a.shape[-2:]);planes=[]
    for image in flat:
        image=ndimage.gaussian_filter(image.astype(float),sigma) if np.any(sigma>0) else image.astype(float)
        planes.append(ndimage.map_coordinates(image,[yy,xx],order=1,mode='nearest'))
    return np.asarray(planes).reshape(*a.shape[:-2],*n)

def common_metric_images(reference,current,reference_pitch_xy,current_pitch_xy):
    """Use the coarser calibrated sampling in each axis, preserving each extent.

    No image stretching, synthetic padding or upsampling beyond either sensor's
    information. Leading channel/depth dimensions are left untouched.
    """
    a=np.asarray(reference_pitch_xy,float);b=np.asarray(current_pitch_xy,float)
    if a.shape!=(2,) or b.shape!=(2,) or not np.isfinite([a,b]).all() or min(*a,*b)<=0:raise ValueError('Invalid physical XY sampling')
    pitch=np.maximum(a,b)
    return regrid_centered(reference,a,pitch),regrid_centered(current,b,pitch),pitch

def display_origin(viewport,shape_yx,pitch_xy):
    """Native current XYZ frame; centered-grid crop does not move the viewport."""
    pitch=np.asarray(pitch_xy,float);h,w=shape_yx
    center=np.asarray(viewport['translationUm']).reshape(3)[:2]+np.asarray([viewport['widthUm'],viewport['heightUm']])/2
    return (center-np.asarray([w,h])*pitch/2).tolist()
