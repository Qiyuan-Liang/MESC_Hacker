"""Lazy wiring to the separate, scoped microscope integration component.

Mandatory: Do not modify ANY existing MES program, code, or installation file.
Assembly imports no hardware driver and issues no connection/movement/capture.
Only an explicit live-run click with current accepted clearance can open owners.
"""
from pathlib import Path
import sys


def services_for(reference_handle,identities=None,reference_plane_index0=None,reference_loader=None):
    root=Path(__file__).resolve().parents[3]
    if not (root/'fov_motion/live_factory.py').is_file():return None
    if str(root) not in sys.path:sys.path.insert(0,str(root))
    from fov_motion.live_factory import lazy_services
    kwargs = dict(operator_managed=not reference_handle.startswith('capture:'),
                  reference_plane_index0=reference_plane_index0)
    if reference_loader is not None:
        kwargs['reference_loader'] = reference_loader
    return lazy_services(reference_handle, identities, **kwargs)
