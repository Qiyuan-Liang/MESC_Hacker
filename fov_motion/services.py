"""Trusted Match FOV service assembly; no implicit connection or driver loading.

Mandatory: Do not modify ANY existing MES program, code, or installation file.
Call only with already owned/calibrated drivers and current accepted clearance.
Recorded image manifests alone cannot populate these services or authorize motion.
"""
import numpy as np

from .match_engine import MatchSettings,run_match
from .metric_grid import common_metric_images,display_origin
from mesc_reader_app.registration import register_plane_pair
from .z_search import select_best_plane


def assemble_services(rig,reference):
    """reference: pixels CYX, pixel_size_xy_um, channels, inputManifest, rotations_verified.

    Does not connect. It does not mark a draft calibration valid or create a grant.
    AO XY remains unavailable until a separate native viewport-offset contract is
    validated. Objective and AO Z use the same owner with explicit per-call axes.
    """
    def supports(routes):
        return routes.get('xy')=='thorlabs' and routes.get('z') in rig.clearance.get('validated_z_routes',[])

    def run(settings,routes,cancel,report,options):
        if not supports(routes):raise RuntimeError('Selected actuator route is unvalidated; no fallback')
        if reference.get('rotations_verified') is not True:raise RuntimeError('Reference/current viewport orientation has not been verified')
        if not all(rig.readiness().values()):raise RuntimeError('Live calibration/current clearance/profile gate is closed')
        if settings.initial_z_half_range_um>rig.clearance['z_limit_um']:raise RuntimeError('Selected Z search exceeds the currently approved tissue envelope')
        wanted=options.get('channels',['UG'])
        if len(wanted)!=1:raise ValueError('Select exactly one alignment channel')
        if any(n not in reference['channels'] for n in wanted):raise ValueError('Alignment channel is absent from reference')
        ref_indices=[reference['channels'].index(n) for n in wanted]
        ref_image=np.asarray(reference['pixels'])[ref_indices]
        methods=options.get('registration') or {}
        xy_method=methods.get('xy_method','zncc')
        rig.z_axis=routes['z'];rig.cancel=cancel;rig.report=report
        report(dict(action='connections_ready',connections='MES: owned, profile pinned | Thorlabs: owned | Z: '+rig.z_axis))
        def pair_inputs(frame):
            if any(n not in frame['channels'] for n in wanted):raise ValueError('Acquisition channels changed or selected channel unavailable')
            indices=[frame['channels'].index(n) for n in wanted]
            current=np.asarray(frame['pixels'])[indices]
            return common_metric_images(ref_image,current,reference['pixel_size_xy_um'],frame['pixel_size_xy_um'])
        def measure_pair(ref,frame):
            resized,current,pitch=pair_inputs(frame)
            bound=np.maximum([2*settings.tolerance_um/pitch[1],2*settings.tolerance_um/pitch[0]],5.)
            measurements=[register_plane_pair(a,b,bound,settings.minimum_overlap,options.get('preprocessing'),
                xy_method=xy_method) for a,b in zip(resized,current)]
            shifts=np.asarray([m['rawArrayShiftAxis0Axis1_px'] for m in measurements])
            xy=np.asarray([m['referenceCenterOffsetYX_px'] for m in measurements])[:,::-1]*pitch
            valid=all(m['zncc']>.5 and not m['atSearchBoundary'] and (m['xyPeakMargin'] is None or m['xyPeakMargin']>=.01) for m in measurements) and np.max(np.ptp(xy,axis=0))<=settings.tolerance_um
            origin=display_origin(frame['viewport'],current.shape[-2:],pitch)
            report(dict(action='overlay',reference=resized,current=current,channels=wanted,pixel_size_xy_um=pitch.tolist(),shiftYX_px=shifts.mean(axis=0).tolist(),origin_xy_um=origin))
            return dict(valid=bool(valid),residual_xy_um=xy.mean(axis=0).tolist())
        ref_context=dict(reference,measure_pair=measure_pair,tolerance_um=settings.tolerance_um)
        last_stack={}
        def iteration_report(event):
            if event['action']=='fresh_verification':return # Coordinator retains evidence, no extra GUI line.
            report(event)
        def matcher(ref,stack):
            from mesc_reader_app.registration import register_plane_volume
            if any(n not in stack['channels'] for n in wanted):raise ValueError('Selected channel is absent from stack')
            indices=[stack['channels'].index(n) for n in wanted]
            current=np.asarray(stack['pixels'])[indices]
            resized,current,pitch=common_metric_images(ref_image,current,reference['pixel_size_xy_um'],stack['pixel_size_xy_um'])
            bounds=np.maximum([settings.y_limit_um/pitch[1],settings.x_limit_um/pitch[0]],3.)
            result=register_plane_volume(resized,current,pitch,stack['z_um'],max_shift_px=bounds,
                minimum_overlap=settings.minimum_overlap,preprocessing=options.get('preprocessing'),**methods)
            result=select_best_plane(result,settings.tolerance_um)
            rig.last_axial_supported=result['axialLocalizationSupported']
            z=result['interpolatedPlaneIndex0'];i=int(np.floor(z));f=z-i
            plane=current[:,i]*(1-f)+current[:,min(i+1,current.shape[1]-1)]*f
            origin=display_origin(stack['viewport'],current.shape[-2:],pitch)
            report(dict(action='overlay',reference=resized,current=plane,channels=wanted,pixel_size_xy_um=pitch.tolist(),shiftYX_px=result['shiftReferenceToStackYX_px'],origin_xy_um=origin))
            report(dict(action='depth_profile',result=result,originZ_um=rig.clearance['sum_z_origin_um']))
            last_stack.update(reference=resized,current=current[:,-1],channels=wanted,pixel_size_xy_um=pitch.tolist(),
                origin_xy_um=origin,plane_z_um=float(stack['z_um'][-1]))
            classification=result['axialPeakAssessment']['classification']
            if result['qualityFlags']:
                classification=('ambiguous_xy_correspondence' if any('XY' in flag for flag in result['qualityFlags'])
                                else 'weak_image_correspondence')
            return dict(peak_valid=not result['qualityFlags'],reason='; '.join(result['qualityFlags']),
                classification=classification,
                next_z_step_scale=result['nextZStepScale'],
                residual_xyz_um=[*result['referenceCenterOffsetXY_um'],result['zOffsetFromStackCenter_um']],jointZncc=result['jointZncc'])
        native_image_bounds=np.abs(rig.matrix)@np.asarray(rig.clearance['stage_limits_um'])
        limits=(min(settings.x_limit_um,float(native_image_bounds[0])),min(settings.y_limit_um,float(native_image_bounds[1])),
                min(settings.z_limit_um,float(rig.clearance['z_limit_um'])))
        plan=MatchSettings(settings.initial_z_half_range_um,settings.initial_z_step_um,settings.max_iterations,settings.tolerance_um,limits)
        result=run_match(rig,ref_context,matcher,plan,iteration_report,cancel)
        if result['state']=='stopped_no_peak' and last_stack:report(dict(action='overlay',**last_stack))
        result.update(selectedActuators=routes,channels=wanted,preprocessing=options.get('preprocessing'),
            registration=dict(xy_method=xy_method,z_metric=methods.get('z_metric','zncc')),
            startingZPlan=dict(stepUm=settings.initial_z_step_um,planeCount=settings.initial_z_plane_count,halfRangeUm=settings.initial_z_half_range_um,spanUm=2*settings.initial_z_half_range_um),
            inputManifest=reference.get('inputManifest'),captures=rig.capture_history,
            externalMoveRecoveries=getattr(rig,'external_restart_count',0),
            unattendedOperationValidated=False,independentPhysicalAccuracyVerified=False)
        return result
    return dict(supports=supports,run=run)
