"""Prepare an operator-initiated Match FOV intent without opening any driver.

Mandatory: Do not modify ANY existing MES program, code, or installation file.
Configuration supplies measured calibration only, never old specimen permission,
reference IDs or positions. A deliberate GUI Run reads/pins fresh native state.
All new plans, intents, profiles and reports remain private project artifacts.
"""
from pathlib import Path
from .z_grid import plan_steps
import json
import time
import uuid
import numpy as np

ROOT=Path(__file__).resolve().parents[1]
CONFIG=ROOT/'fov_motion/operator_config.json'


def calibration_file():
    config=json.loads(CONFIG.read_text())
    path=(ROOT/'fov_motion'/config['calibrationFile']).resolve()
    if not path.is_relative_to(ROOT/'fov_motion/runtime') or not path.is_file():raise ValueError('A verified project XY calibration is required')
    return path


def intent(settings,reference,routes,options):
    if options.get('operator_initiated') is not True:raise ValueError('Start live Match FOV with a deliberate GUI Run')
    settings.validate()
    grid_steps=plan_steps(settings.initial_z_step_um,settings.initial_z_plane_count,settings.max_iterations)
    if routes.get('xy')!='thorlabs' or routes.get('z') not in ('objective','ao'):raise ValueError('Selected actuator route is unavailable; no fallback')
    if not options.get('channels'):raise ValueError('Select at least one alignment channel')
    acquisition=options.get('acquisition','live')
    if acquisition not in ('live','native'):raise ValueError('Choose Live sampling or native Z-stack')
    if settings.initial_z_half_range_um>min(settings.z_limit_um,200):raise ValueError('Calculated Z range exceeds the maximum permitted displacement')
    if 2*settings.initial_z_half_range_um>100:raise ValueError('Match FOV supports Z spans <=100 um; reduce the step or plane count')
    if acquisition=='native' and settings.initial_z_step_um>4:
        raise ValueError('Native Z-stack supports steps up to 4 µm. Choose Live sampling for steps up to 10 µm; bounded focus increments remain unchanged.')
    count=1+settings.max_iterations*(settings.initial_z_plane_count+1)
    if count>61:raise ValueError(f'This plan needs up to {count} captures; limit is 61. Reduce planes or maximum iterations.')
    budget=min(61,count+2*(settings.initial_z_plane_count+1))
    path=calibration_file();model=json.loads(path.read_text())
    if model.get('longerDirectionCheckPassed') is not True or model.get('directionValidated') is not True or model.get('nativeOrientation')!='XY':
        raise ValueError('Verified native orientation and longer XY direction calibration are required')
    if not np.isfinite(model['pairedHeldOutErrorUm']) or model['pairedHeldOutErrorUm']>settings.tolerance_um:raise ValueError('Tolerance is tighter than the measured direction-check error')
    return dict(id=uuid.uuid4().hex,scope='supervised_match_fov',approved=True,operator_initiated=True,
        expires_at=time.time()+1800,operator_axis_limit_um=200,reference=reference,calibration_file=str(path),
        stage_usb_serial=model['stage_usb_serial'],stage_models=model['stage_models'],stage_limits_um=[200,200],
        max_xy_step_um=5,stage_resolution_um=.21162635803222656,z_limit_um=min(settings.z_limit_um,200),max_z_step_um=4,
        capture_budget=budget,planned_capture_budget=count,max_external_restarts=2,stack_acquisition='native_owned_stack' if acquisition=='native' else 'native_live',require_ao2p=True,maximum_iterations=settings.max_iterations,initial_z_plane_count=settings.initial_z_plane_count,
        initial_z_step_um=settings.initial_z_step_um,initial_z_half_range_um=settings.initial_z_half_range_um,
        alignment_channels=list(options['channels']),tolerance_um=settings.tolerance_um,planned_z_steps_um=grid_steps,
        allowed_z_routes=[routes['z']],allow_direction_model_for_supervised_test=True,
        note='Explicit operator GUI Run. Fresh stopped pose and native profile are read before any movement. First accepted dialog origins remain fixed across subsequent runs; no illumination changes or uncertain retries.')
