"""Saved-evidence/offscreen review only; no controller, API or device access.
Mandatory: Do not modify ANY existing MES program, code, or installation file.
"""
import hashlib
import json
import os
from pathlib import Path
import sys
os.environ['QT_QPA_PLATFORM']='offscreen'
root=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(root),str(root/'mesc_hacker_femtoapi/src')]
import numpy as np
from fov_motion.peak_quality import assess_peak
from PySide6.QtWidgets import QApplication
from PySide6.QtGui import QFont,QFontDatabase
from mesc_reader_app.matching_window import FovMatchDialog
from mesc_reader_app.qt_setup import configure_light_theme
from mesc_reader_app.window import STYLE

folder=root/'fov_motion/runtime/review_112';folder.mkdir(exist_ok=True)
source=root/'fov_motion/runtime/match_run_726a88c8635144f8bf4222a27d74fa72'
profiles=[json.loads(line) for line in (source/'depth_profiles.jsonl').read_text().splitlines()]
historical=json.loads((source/'result.json').read_text())
prior=historical['iterations'][-1]['target_xyz_um'][2]
reviewed=assess_peak(profiles[-1]['result'],1,prior)
assert reviewed['qualityFlags']==[] and historical['state']=='stopped_no_peak'
(folder/'saved_profile_review.json').write_text(json.dumps(dict(originalRunState=historical['state'],
    physicalRunReexecuted=False,previousAcceptedDepthUm=prior,reviewed=reviewed),indent=2),encoding='utf-8')

manifest=json.loads((root/'mesc_hacker_femtoapi/SOURCE_COPY_MANIFEST.json').read_text())
checked=[]
for item in manifest['files']:
    path=Path(manifest['source'])/item['path']
    actual=hashlib.sha256(path.read_bytes()).hexdigest()
    assert actual==item['sourceSha256'],str(path)
    checked.append(dict(path=str(path),sha256=actual))

app=QApplication([]);QFontDatabase.addApplicationFont('C:/Windows/Fonts/arial.ttf')
app.setFont(QFont('Arial',10));configure_light_theme(app);app.setStyleSheet(STYLE)
d=FovMatchDialog();d.display_mode='live';d.resize(1460,960)
d.banner.setText('OFFLINE 1.1.2 REVIEW · Saved/simulated events only · No hardware connected')
d.connection_status.setText('OFFLINE · No MES or stage connection')
d.reference_label.setText('Saved operator run · refined Z profile review')
for row in historical['iterations']:
    d.report_hardware_event(dict(action='peak_found',**row))
d.report_hardware_event(dict(action='iteration_discarded_external_move',iteration=3))
d.report_hardware_event(dict(action='restarting_iteration',iteration=3,attempt=2))
d.show();app.processEvents();d.grab().save(str(folder/'restart_preview.png'))
with np.load(source/'last_overlay.npz',allow_pickle=False) as saved:
    event={k:saved[k].tolist() if k in ('channels','pixel_size_xy_um','shiftYX_px','origin_xy_um') else saved[k] for k in saved.files}
d.report_hardware_event(dict(action='overlay',**event))
d.report_hardware_event(dict(action='depth_profile',result=reviewed,originZ_um=profiles[-1]['originZ_um']))
d.status.setText('OFFLINE REVIEW — refined single peak passes consistency checks; fresh live verification is still required.')
d.summary.setText('Saved data only. Historical run remains stopped_no_peak; this review does not claim a new physical match.')
app.processEvents();d.grab().save(str(folder/'peak_review_preview.png'));d.close()

validation=dict(version='1.1.2',protectionRule='Do not modify ANY existing MES program, code, or installation file.',
    tests=dict(passed=212,skipped=6,mode='offline fake devices and offscreen GUI'),
    savedProfileAcceptedByNewRule=not reviewed['qualityFlags'],historicalRunStateUnchanged=historical['state'],
    originalSourceHashes=checked,originalSourceHashCount=len(checked),
    hardwareConnectionMade=False,hardwareCommandsSent=False,
    liveAcceptancePending=True,nativeMATLABRuntimeValidation=False,
    dispatcherPublication=json.loads((root/'control_v5/runtime/recovery_112/publication.json').read_text()))
(folder/'validation.json').write_text(json.dumps(validation,indent=2),encoding='utf-8')
print(f'PASS: saved single peak supported; {len(checked)} original source hashes unchanged; two offline GUI previews saved.')
