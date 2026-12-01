"""Unequal-FOV scientific checks in micrometres, with no hardware imports.
Mandatory: Do not modify ANY existing MES program, code, or installation file.
"""
import numpy as np
import pytest
from fov_motion.metric_grid import common_metric_images,display_origin
from mesc_reader_app.registration import register_plane_pair,register_plane_volume

rng=np.random.default_rng(529)
k=rng.uniform(-.45,.45,(32,3));phase=rng.uniform(0,2*np.pi,32)

def image(shape,pitch,center=(0,0),translation=(0,0),z=0):
    h,w=shape;px,py=pitch
    y=(np.arange(h)-(h-1)/2)*py+center[1]-translation[1]
    x=(np.arange(w)-(w-1)/2)*px+center[0]-translation[0]
    yy,xx=np.meshgrid(y,x,indexing='ij')
    return sum(np.cos(a*xx+b*yy+c*z+p) for (a,b,c),p in zip(k,phase))

@pytest.mark.parametrize('ref_shape,ref_pitch,cur_shape,cur_pitch',[
    ((500,500),(.8,.8),(448,448),(.3306878307,.3306878307)),
    ((448,448),(.3306878307,.3306878307),(500,500),(.8,.8)),
    ((180,220),(.7,.9),(240,160),(1.,.6)),
])
def test_different_extents_and_anisotropic_pixels_preserve_absolute_anchor(ref_shape,ref_pitch,cur_shape,cur_pitch):
    old_anchor=np.asarray([5000.,-20000.]);current_anchor=old_anchor+[19.,-13.]
    movement=np.asarray([7.25,-4.5])
    ref=image(ref_shape,ref_pitch,old_anchor)
    cur=2.7*image(cur_shape,cur_pitch,current_anchor,movement)+15
    r,c,pitch=common_metric_images(ref[None],cur[None],ref_pitch,cur_pitch)
    result=register_plane_pair(r[0],c[0],max_shift_px=[60/pitch[1],60/pitch[0]],minimum_overlap=.6)
    residual=np.asarray(result['referenceCenterOffsetYX_px'])[::-1]*pitch
    # Transform the old anchoring center into the current native coordinate frame.
    np.testing.assert_allclose(current_anchor+residual,old_anchor+movement,atol=.25,rtol=0)
    assert result['zncc']>.9 and result['overlapFraction']>=.6

def test_variable_fov_z_stack_recovers_known_xyz():
    ref=image((240,240),(1.,1.))[None]
    z=np.arange(-12,13,4);true_z=1.15;shift=[5.2,-3.4]
    volume=np.asarray([image((180,180),(.5,.5),translation=shift,z=float(v-true_z)) for v in z])[None]
    r,v,pitch=common_metric_images(ref,volume,[1,1],[.5,.5])
    result=register_plane_volume(r,v,pitch,z,max_shift_px=[15,15],minimum_overlap=.6)
    np.testing.assert_allclose(result['referenceCenterOffsetXY_um'],shift,atol=.35)
    assert abs(result['matchedZ_um']-true_z)<.65 and result['jointZncc']>.9

def test_centered_grid_origin_preserves_world_extent_and_no_padding():
    r,c,p=common_metric_images(np.ones((1,100,100)),np.ones((1,180,180)),[1,1],[.4,.4])
    assert r.shape[-2:]!=(c.shape[-2:]) and np.isfinite(c).all()
    origin=display_origin(dict(translationUm=[500,-300,10],widthUm=72,heightUm=72),c.shape[-2:],p)
    np.testing.assert_allclose(np.asarray(origin)+np.asarray(c.shape[-2:][::-1])*p/2,[536,-264])

def test_flat_images_cannot_produce_a_motion_estimate():
    r,c,p=common_metric_images(np.ones((1,100,100)),np.ones((1,50,50)),[1,1],[1,1])
    with pytest.raises(ValueError,match='overlap/variance'):register_plane_pair(r[0],c[0])


def test_repeated_spatial_patterns_are_reported_as_ambiguous():
    yy,xx=np.indices((160,160));current=np.sin(xx*np.pi/4)+np.cos(yy*np.pi/4)
    reference=current[48:112,48:112]
    m=register_plane_pair(reference,current,max_shift_px=30)
    assert m['xyPeakMargin'] is not None and m['xyPeakMargin']<.01
    volume=np.stack([current+q*np.sin(xx*.31+yy*.17) for q in (1,.5,0,.5,1)])[None]
    r=register_plane_volume(reference[None],volume,[1,1],np.arange(5),max_shift_px=30)
    assert 'Competing XY matches' in r['qualityFlags']


def test_services_converge_with_unequal_fov_without_hardware():
    from fov_motion.services import assemble_services
    from mesc_reader_app.alignment_preview import PreviewSettings
    import threading
    truth=np.asarray([4.2,-3.4,1.2]);ref=image((240,240),(1.,1.))[None]
    class Rig:
        z_resolution_um=.1
        def __init__(self):
            self.pos=np.zeros(3);self.matrix=np.eye(2);self.clearance=dict(validated_z_routes=['objective'],z_limit_um=40,stage_limits_um=[40,40],sum_z_origin_um=0)
            self.capture_history=[];self.external_restart_count=0;self.last_axial_supported=None
        def readiness(self):return dict(calibration_valid=True,operating_clearance_valid=True,profile_pinned=True)
        def position_xyz_um(self):return self.pos.tolist()
        def viewport(self):return dict(widthUm=90,heightUm=90,translationUm=[-45,-45,self.pos[2]])
        def acquire_stack(self,center,half,step):
            z=np.arange(center[2]-half,center[2]+half+step/2,step);self.last_step=step
            data=np.asarray([image((180,180),(.5,.5),self.pos[:2],truth[:2],v-truth[2]) for v in z])[None]
            self.pos[2]=z[-1]
            return dict(pixels=data,z_um=z,pixel_size_xy_um=[.5,.5],channels=['UR'],viewport=self.viewport())
        def move_xy_image_delta_once(self,x,y):self.pos[:2]+=[x,y]
        def focus_to_once(self,z):self.pos[2]=round(z*10)/10
        def capture_frame(self):return dict(pixels=image((180,180),(.5,.5),self.pos[:2],truth[:2],self.pos[2]-truth[2])[None],channels=['UR'],pixel_size_xy_um=[.5,.5],viewport=self.viewport())
        def verify_frame(self,reference,frame,target):
            m=reference['measure_pair'](reference,frame)
            return dict(valid=m['valid'] and self.last_step<=2 and self.last_axial_supported,residual_xyz_um=[*m['residual_xy_um'],self.pos[2]-target[2]])
    rig=Rig();services=assemble_services(rig,dict(pixels=ref,pixel_size_xy_um=[1,1],channels=['UR'],rotations_verified=True))
    result=services['run'](PreviewSettings(x_limit_um=40,y_limit_um=40,z_limit_um=40),dict(xy='thorlabs',z='objective'),threading.Event(),lambda event:None,dict(channels=['UR']))
    assert result['state']=='matched' and result['hardwareConvergenceVerified'], [
        (r['z_step_um'],r['residual_xyz_um'],r.get('peakClassification')) for r in result['iterations']]
    np.testing.assert_allclose(result['final_xyz_um'],truth,atol=1.) # Requested tolerance; no sub-tolerance Z chasing.
