"""Explicit CLI using the SAME lazy services as the Match FOV GUI.

Mandatory: Do not modify ANY existing MES program, code, or installation file.
Requires a separately current, approved, single-use run clearance. This script
never writes approval, restores a grant, changes illumination or retries a run.
"""
from pathlib import Path
import json
import sys
import threading

root=Path(__file__).resolve().parents[1];sys.path.insert(0,str(root));sys.path.insert(0,str(root/'mesc_hacker_femtoapi/src'))
from fov_motion.live_factory import lazy_services,CLEARANCE
from mesc_reader_app.alignment_preview import PreviewSettings


def main():
    c=json.loads(CLEARANCE.read_text());services=lazy_services(c['reference'])
    planes=c.get('initial_z_plane_count',int(round(2*c['initial_z_half_range_um']/c['initial_z_step_um']))+1)
    settings=PreviewSettings(initial_z_plane_count=planes,initial_z_step_um=c['initial_z_step_um'],
        max_iterations=c['maximum_iterations'],tolerance_um=c['tolerance_um'])
    def report(event):
        if event['action'] not in ('overlay','depth_profile'):print(json.dumps(event),flush=True)
    result=services['run'](settings,dict(xy='thorlabs',z='objective'),threading.Event(),report,
        dict(channels=c['alignment_channels'],preprocessing=dict(mode='bandpass',smoothSigmaPx=.8,backgroundSigmaPx=16,clipPercentiles=[.2,99.8],localNormalize=False)))
    print(json.dumps(result,indent=2),flush=True)


if __name__=='__main__':main()
