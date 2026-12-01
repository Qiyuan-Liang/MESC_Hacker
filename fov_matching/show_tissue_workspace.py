"""Review completed tissue direction captures and prepare a bounded live run.

Mandatory: Do not modify ANY existing MES program, code, or installation file.
Opening renders cached data only. Live button needs a separate current explicit
run clearance; no driver is loaded until that approved button is clicked.
"""
from pathlib import Path
import argparse
import json
import os
import sys

root=Path(__file__).resolve().parents[1];sys.path.insert(0,str(root));sys.path.insert(0,str(root/'mesc_hacker_femtoapi/src'))
p=argparse.ArgumentParser();p.add_argument('--screenshot');p.add_argument('--export-only',action='store_true');p.add_argument('--run-directory');a=p.parse_args()
if a.export_only:os.environ['QT_QPA_PLATFORM']='offscreen'
import numpy as np
from PySide6.QtWidgets import QApplication
from PySide6.QtGui import QFont,QFontDatabase
from mesc_reader_app.qt_setup import configure_light_theme
from mesc_reader_app.window import STYLE
from mesc_reader_app.matching_window import FovMatchDialog
from fov_motion.live_factory import native_test_reference

app=QApplication([]);QFontDatabase.addApplicationFont('C:/Windows/Fonts/arial.ttf');app.setFont(QFont('Arial',10))
configure_light_theme(app);app.setStyleSheet(STYLE)
folder=root/'fov_motion/runtime/spleen_direction_20261113_b'
completed=sorted((root/'fov_motion/runtime').glob('match_run_*/result.json'),key=lambda f:f.stat().st_mtime,reverse=True)
run=Path(a.run_directory).resolve() if a.run_directory else next((f.parent for f in completed if (f.parent/'last_overlay.npz').is_file()),None)
if run is not None and not run.is_relative_to(root/'fov_motion/runtime'):raise ValueError('Only private project run reports may be reviewed')
result=json.loads((run/'result.json').read_text()) if run else None
reference_record=Path(result['inputManifest']) if result else folder/'baseline_result.json'
record=json.loads(reference_record.read_text());reference_id=record['result']['id']
ref=native_test_reference(reference_id,reference_record)
d=FovMatchDialog(reference_handle='capture:'+reference_id,reference_title='Captured spleen tissue reference',channel_names=ref['channels'])
d.reference_label.setText('Reference: captured spleen tissue · request '+reference_id[:12]+(' · Z '+str(record['zUm'])+' µm' if 'zUm' in record else ''))
d.reference_label.setToolTip('Exact native capture request: '+reference_id)
d.display_mode='live'
current=np.load(folder/'orientation3.npy',allow_pickle=False).transpose(2,1,0)
vp=json.loads((folder/'orientation3_result.json').read_text())['viewport']
d.banner.setText('RECORDED TISSUE TEST REVIEW · Match FOV has not started · No controllers connected')
d.report_hardware_event(dict(action='overlay',reference=ref['pixels'],current=current,channels=ref['channels'],
    pixel_size_xy_um=ref['pixel_size_xy_um'],origin_xy_um=vp['translationUm'][:2]))
d.connection_status.setText('Last checks: MES stopped; objective −16966.5 µm; AO 0 µm. Stage ch2 +0.212 µm from test origin. No current attachment.')
d.summary.setText('Native capture layout verified against MES screenshot: X × Y × channel; display positive Y upward.\n'
    'Gray: captured tissue; cyan contours: captured reference. No display warp is applied.')
d.status.setText('DIRECTION TESTS REVIEWED — first ±20 µm Match FOV run awaits current travel/acquisition clearance.')
d.history_plot.setTitle('XYZ residuals — no Match FOV run yet')
d.profile_plot.setTitle('No Match FOV Z stack acquired yet')
d.channel_checks['UG'].setChecked(False)
d.log_action('Objective and AO ±1 µm tests completed. Stage direction responses verified; stage ch2 has a one-count return offset.')
d.log_action('New live plan: objective Z ±20 µm at 4 µm steps; halve both after each accepted peak; XY stays within approved ±2 µm bounds.')

# A completed live report is reviewable without reconnecting or replaying actions.
if run is not None:
    d.activity_log.clear()
    for line in (run/'events.jsonl').read_text().splitlines():d.report_hardware_event(json.loads(line))
    if (run/'depth_profiles.jsonl').is_file():
        for line in (run/'depth_profiles.jsonl').read_text().splitlines():d.report_hardware_event(json.loads(line))
    with np.load(run/'last_overlay.npz',allow_pickle=False) as saved:
        d.report_hardware_event(dict(action='overlay',**{k:saved[k].tolist() if k in ('channels','pixel_size_xy_um','shiftYX_px','origin_xy_um') else saved[k] for k in saved.files}))
    d.live_finished(result)
    d.history_plot.setTitle('Measured XYZ residual per iteration')
    d.banner.setText('FINISHED SUPERVISED TRIAL REPORT · '+result['state']+' · No controllers connected by this review')
    native=result.get('nativeFocusFinal',{})
    d.connection_status.setText('Recorded final MES state: '+str(native.get('state'))+'; Objective '+str(native.get('objectiveUm'))+
        ' µm; AO '+str(native.get('fastZUm'))+' µm. '+('Owner reconciliation required.' if result.get('requiresHardwareReconciliation') else 'Control connections released.'))
    d.reference_label.setToolTip('Reference '+reference_id+'; report: '+str(run))
d.show();app.processEvents();d.render_images();app.processEvents()
if a.screenshot:d.grab().save(a.screenshot)
if a.export_only:d.close()
else:raise SystemExit(app.exec())
