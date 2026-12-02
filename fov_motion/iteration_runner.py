"""Bounded iteration sequencing with typed, quiescent external-move recovery.

Mandatory: Do not modify ANY existing MES program, code, or installation file.
No driver imports, unknown-command retries, rollback or envelope recentering.
"""
import numpy as np
from .recovery import ExternalActuatorChange
from .z_grid import plan_steps,next_step


def run_iterations(rig,reference,matcher,settings,report=None,cancel=None):
    settings.validate();events=[];history=[]
    plane_count=int(round(2*settings.initial_half_range_um/settings.initial_step_um))+1
    plan_steps(settings.initial_step_um,plane_count,settings.max_iterations,rig.z_resolution_um)
    def emit(action,**data):
        event=dict(action=action,**data);events.append(event)
        if report:report(event)
    def check_cancel():
        if cancel is not None and cancel.is_set():raise RuntimeError('Cancellation requested; no further command')
    def recover(change):
        check_cancel()
        if not callable(getattr(rig,'recover_external_change',None)):raise RuntimeError('External-move recovery is not available for this rig')
        return np.asarray(rig.recover_external_change(change),float)
    ready=rig.readiness()
    if not ready.get('calibration_valid') or not ready.get('operating_clearance_valid') or not ready.get('profile_pinned'):
        raise RuntimeError('Physical Match FOV requires current clearance, validated optical calibration and pinned acquisition profile')
    try:origin=np.asarray(rig.position_xyz_um(),float)
    except ExternalActuatorChange as change:origin=recover(change)
    limits=np.asarray(settings.limits_xyz_um,float)
    if origin.shape!=(3,) or not np.isfinite(origin).all():raise ValueError('Unknown accepted starting position')
    center=origin.copy();half=settings.initial_half_range_um;step=settings.initial_step_um
    def check_target(target):
        if target.shape!=(3,) or not np.isfinite(target).all() or np.any(abs(target-origin)>limits+1e-8):raise RuntimeError('Proposed pose exceeds original cumulative XYZ envelope')
    iteration=1;attempt=1;restarts=0;edge_retry_used=False
    try:
        while iteration<=settings.max_iterations:
            try:
                check_cancel();check_target(center+[0,0,half]);check_target(center-[0,0,half])
                emit('acquiring_stack',iteration=iteration,attempt=attempt,center_xyz_um=center.tolist(),z_half_range_um=half,z_step_um=step,z_plane_count=int(round(2*half/step))+1)
                stack=rig.acquire_stack(center.tolist(),half,step)
                check_cancel();emit('matching_images',iteration=iteration)
                match=matcher(reference,stack)
                if not match.get('peak_valid'):
                    reason=match.get('reason','No reliable interior peak')
                    edge=match.get('edge_recenter_z_um')
                    if edge is not None and match.get('classification')=='peak_at_search_edge':
                        if not np.isfinite(edge) or not np.isclose(abs(edge-center[2]),half,rtol=0,atol=1e-7):
                            raise ValueError('Retry focus must be a measured edge plane')
                        if edge_retry_used:
                            reason='The one same-step Z retry still reached a search edge.'
                        elif iteration==settings.max_iterations:
                            reason='A same-step Z retry needs one more iteration within the configured maximum.'
                        elif abs(edge-origin[2])+half>limits[2]+1e-8:
                            reason='The recentered Z stack would exceed the original Z movement limit.'
                        else:
                            check_cancel()
                            blocked=rig.recenter_stack_block(edge,half,step)
                            if blocked is None:
                                emit('recentering_edge_z',iteration=iteration,attempt=attempt,edge_z_um=edge,
                                    from_z_um=float(center[2]),z_half_range_um=half,z_step_um=step,jointZncc=match.get('jointZncc'))
                                check_cancel();rig.focus_to_once(edge);check_cancel()
                                observed=np.asarray(rig.position_xyz_um(),float);check_target(observed)
                                if abs(observed[2]-edge)>rig.z_resolution_um+1e-8:
                                    raise RuntimeError('Focus readback differs from the measured edge plane')
                                center=observed;center[2]=edge
                                edge_retry_used=True;iteration+=1;attempt=1
                                continue
                            reason=blocked
                    candidate=dict(jointZncc=match.get('jointZncc'),
                        candidate_z_residual_um=(match['residual_xyz_um'][2] if match.get('residual_xyz_um') is not None else None))
                    emit('stopped_no_peak',iteration=iteration,reason=reason,classification=match.get('classification'),**candidate)
                    return dict(state='stopped_no_peak',stopClassification=match.get('classification'),stopReason=reason,
                        stoppedCandidate=candidate,
                        iterations=history,events=events,hardwareConvergenceVerified=False,externalRestarts=restarts)
                residual=np.asarray(match['residual_xyz_um'],float)
                if residual.shape!=(3,) or not np.isfinite(residual).all():raise ValueError('Invalid matcher residual')
                scale=match.get('next_z_step_scale',.5)
                if scale not in (.5,1.):raise ValueError('Z search must halve or retain its step')
                target=center+residual
                z_within_tolerance=abs(residual[2])<=settings.tolerance_um+1e-8
                if z_within_tolerance:target[2]=center[2]
                if hasattr(rig,'accepted_stack_z_residual_um'):
                    rig.accepted_stack_z_residual_um=float(residual[2])
                z_only=np.asarray(rig.position_xyz_um(),float);z_only[2]=target[2];check_target(z_only)
                row=dict(iteration=iteration,attempt=attempt,search_center_xyz_um=center.tolist(),residual_xyz_um=residual.tolist(),target_xyz_um=target.tolist(),z_half_range_um=half,z_step_um=step,jointZncc=match.get('jointZncc'),
                    peakClassification=match.get('classification'),nextZStepScale=scale)
                history.append(row);emit('peak_found',**row)
                check_cancel();emit('z_within_tolerance' if z_within_tolerance else 'focusing_matched_plane',target_z_um=float(target[2]))
                rig.focus_to_once(float(target[2]));check_cancel()
                if np.any(abs(target[:2]-origin[:2])>limits[:2]+1e-8):
                    observed=np.asarray(rig.position_xyz_um(),float);check_target(observed)
                    emit('stopped_xy_limit_z_parked',requested_target_xyz_um=target.tolist(),actual_xyz_um=observed.tolist())
                    return dict(state='z_matched_xy_limit',iterations=history,events=events,final_xyz_um=observed.tolist(),finalMatchedTargetXYZ_um=target.tolist(),hardwareConvergenceVerified=False,externalRestarts=restarts)
                moved_xy=bool(np.any(abs(residual[:2])>settings.tolerance_um))
                if moved_xy:emit('correcting_xy',delta_xy_um=residual[:2].tolist());rig.move_xy_image_delta_once(*residual[:2])
                observed=np.asarray(rig.position_xyz_um(),float);check_target(observed)
                if abs(observed[2]-target[2])>rig.z_resolution_um+1e-8:raise RuntimeError('Focus readback differs from matched target')
                emit('verifying_fresh_frame',target_xyz_um=target.tolist())
                verification=rig.verify_frame(reference,rig.capture_frame(),target.tolist())
                emit('fresh_verification',iteration=iteration,verification=verification)
                # Native Z readback only proves placement at the requested focus.
                # A large image-derived Z correction still needs a new stack,
                # just as an XY correction needs another measured iteration.
                verification['last_stack_z_residual_um']=float(residual[2])
                verification['xyz_tolerance_um']=settings.tolerance_um
                if not moved_xy and z_within_tolerance and verification.get('valid') and np.all(abs(np.asarray(verification['residual_xyz_um']))<=settings.tolerance_um):
                    emit('matched',actual_xyz_um=observed.tolist(),verification=verification)
                    return dict(state='matched',iterations=history,events=events,final_xyz_um=observed.tolist(),finalMatchedTargetXYZ_um=target.tolist(),hardwareConvergenceVerified=True,externalRestarts=restarts)
                if iteration==settings.max_iterations:break
                center=observed;step=next_step(step,plane_count,rig.z_resolution_um,scale)
                half=(plane_count-1)*step/2;iteration+=1;attempt=1
                if half>limits[2]-abs(center[2]-origin[2]):raise RuntimeError('Not enough original Z travel to preserve requested plane count')
            except ExternalActuatorChange as change:
                emit('iteration_discarded_external_move',iteration=iteration,attempt=attempt,reason=str(change),before=change.before,after=change.after)
                history[:]=[row for row in history if row['iteration']!=iteration]
                if restarts>=settings.max_external_restarts:raise RuntimeError('External-move restart limit reached')
                observed=recover(change);check_target(observed)
                # Reacquire the same Z search, not a tiny window at the accidentally
                # displaced focus. XY uses actual readback. No blind return action.
                center[:2]=observed[:2];restarts+=1;attempt+=1
                check_target(center+[0,0,half]);check_target(center-[0,0,half])
                emit('restarting_iteration',iteration=iteration,attempt=attempt,center_xyz_um=center.tolist(),z_half_range_um=half,z_step_um=step,original_limits_unchanged=True)
        emit('iteration_limit',final_position_xyz_um=rig.position_xyz_um())
        return dict(state='iteration_limit',iterations=history,events=events,hardwareConvergenceVerified=False,externalRestarts=restarts)
    except Exception as exc:emit('stopped_error_no_retry',reason=str(exc));raise
