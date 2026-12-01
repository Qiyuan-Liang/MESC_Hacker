"""Real Match FOV GUI using the current explicitly accepted finite run plan.

Mandatory: Do not modify ANY existing MES program, code, or installation file.
Opening renders private cached images only. A deliberate Run click, or explicit
--start-trial for commissioning, invokes the same scoped services as the main app.
No automatic connection, movement, illumination change or command replay on open.
"""
from pathlib import Path
import argparse
import json
import os
import sys

ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT));sys.path.insert(0,str(ROOT/'mesc_hacker_femtoapi/src'))
p=argparse.ArgumentParser();p.add_argument('--start-trial',action='store_true');p.add_argument('--offscreen',action='store_true');p.add_argument('--screenshot');p.add_argument('--exit-after-run',action='store_true');a=p.parse_args()
if a.offscreen:os.environ['QT_QPA_PLATFORM']='offscreen'
if a.exit_after_run and not a.start_trial:p.error('--exit-after-run needs an explicit --start-trial')

import numpy as np
from scipy.io import loadmat
from PySide6.QtCore import QTimer
from PySide6.QtGui import QFont,QFontDatabase
from PySide6.QtWidgets import QApplication
from mesc_reader_app.qt_setup import configure_light_theme
from mesc_reader_app.window import STYLE
from mesc_reader_app.matching_window import FovMatchDialog
from fov_motion.live_factory import CLEARANCE,read_clearance,native_test_reference

if a.start_trial:read_clearance(allow_successful_run=True)
c=json.loads(CLEARANCE.read_text());reference_id=c['reference'].split(':',1)[1]
ref=native_test_reference(reference_id,c.get('reference_record_file'))
app=QApplication([]);QFontDatabase.addApplicationFont('C:/Windows/Fonts/arial.ttf');app.setFont(QFont('Arial',10));configure_light_theme(app);app.setStyleSheet(STYLE)
d=FovMatchDialog(reference_handle=c['reference'],reference_title='Captured tissue reference for this supervised trial',channel_names=ref['channels'])
d.display_mode='live'
d.banner.setText('SUPERVISED MATCH FOV · Current finite plan · Opening has sent no hardware command')
d.connection_status.setText('Controllers not attached. Existing scope: maximum 200 µm displacement from pinned original axis positions; unchanged illumination.')
d.status.setText('READY FOR DELIBERATE RUN — reference and current scope will be rechecked before movement.')
d.reference_label.setToolTip('Exact capture reference: '+reference_id)
for name,check in d.channel_checks.items():check.setChecked(name in c['alignment_channels'])
current=ref['pixels'];origin=[-250.,-250.]
if c.get('current_preview_record_file'):
    preview=Path(c['current_preview_record_file']).resolve()
    if not preview.is_relative_to(ROOT/'fov_motion/runtime'):raise ValueError('Only a private current-image receipt may seed the view')
    record=json.loads(preview.read_text());image_file=Path(record['imageFile']).resolve()
    if not image_file.is_relative_to(ROOT/'control_v5/runtime'):raise ValueError('Unexpected cached image source')
    mat=loadmat(image_file,simplify_cells=True,mat_dtype=True);current=np.asarray(mat['pixels']).transpose(2,1,0);origin=np.asarray(mat['viewport']['translationUm']).reshape(3)[:2].tolist()
elif c.get('relocation_preparation'):
    prep=Path(c['relocation_preparation']).resolve()
    if not prep.is_relative_to(ROOT/'fov_motion/runtime'):raise ValueError('Only a private relocation receipt may seed the view')
    record=json.loads((prep/'displaced_reference_record.json').read_text());image_file=Path(record['imageFile']).resolve()
    if not image_file.is_relative_to(ROOT/'control_v5/runtime'):raise ValueError('Unexpected cached image source')
    mat=loadmat(image_file,simplify_cells=True,mat_dtype=True);current=np.asarray(mat['pixels']).transpose(2,1,0);origin=np.asarray(mat['viewport']['translationUm']).reshape(3)[:2].tolist()
d.report_hardware_event(dict(action='overlay',reference=ref['pixels'],current=current,channels=ref['channels'],pixel_size_xy_um=ref['pixel_size_xy_um'],origin_xy_um=origin))
d.summary.setText('Gray: cached current tissue. Cyan: captured reference contours. No display warp. Run acquires NEW frames and finishes at the matched focus plane.')

def log_event(event):
    if event.get('action') not in ('overlay','depth_profile'):print(json.dumps(event),flush=True)
d.hardware_event.connect(log_event)

def finish():
    if a.screenshot:d.grab().save(a.screenshot)
    print('GUI_RESULT',json.dumps(d.live_result) if d.live_result else 'no successful result; inspect the immutable run error',flush=True)
    if a.exit_after_run:
        if d.close():app.quit()
        else:print('Owner unresolved; GUI remains available for reconciliation',flush=True)

def start():
    d.run_live_match()
    if d.job:completion_timer.start()
    else:print('No run started:',d.status.text(),flush=True);finish()

completion_timer=QTimer(d);completion_timer.setInterval(200)
def check_finished():
    if d.job is None:
        completion_timer.stop();finish()
completion_timer.timeout.connect(check_finished)

d.show()
if a.start_trial:QTimer.singleShot(0,start)
raise SystemExit(app.exec())
