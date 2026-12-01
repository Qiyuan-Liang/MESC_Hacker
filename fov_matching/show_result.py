"""Mandatory: Do not modify ANY existing MES program, code, or installation file.
Display/export already cached registration results. No API or hardware access.
"""
from pathlib import Path
import argparse
import os
import sys
import time

p=argparse.ArgumentParser();p.add_argument('directory');p.add_argument('--export-only',action='store_true')
p.add_argument('--run-preview',action='store_true');p.add_argument('--screenshot');a=p.parse_args()
if a.export_only:os.environ['QT_QPA_PLATFORM']='offscreen'
root=Path(__file__).resolve().parent.parent
sys.path.insert(0,str(root/'mesc_hacker_femtoapi/src'))
from mesc_reader_app.qt_setup import configure_light_theme
from PySide6.QtWidgets import QApplication
from PySide6.QtGui import QFont, QFontDatabase
from mesc_reader_app.window import STYLE
from mesc_reader_app.matching_window import FovMatchDialog,load_cached_pair
app=QApplication([])
font_path=Path('C:/Windows/Fonts/arial.ttf')
if font_path.exists():QFontDatabase.addApplicationFont(str(font_path))
app.setFont(QFont('Arial',10))
configure_light_theme(app);app.setStyleSheet(STYLE)
data=load_cached_pair(a.directory);inputs=data[2]
ref=inputs['referenceMeasurementHandle'];stack=inputs['stackHandle']
identities={ref:dict(unitUuid=inputs['referenceMeasurementMetadata']['uuid'],fileUuid=inputs['fileMetadata'][ref.split(',')[0]]['uuid']),
            stack:dict(unitUuid=inputs['stackMetadata']['BaseUnitMetadata']['uuid'],fileUuid=inputs['fileMetadata'][stack.split(',')[0]]['uuid'])}
d=FovMatchDialog(reference_handle=ref,reference_title=inputs['referenceMeasurementMetadata'].get('comment',''),
    stack_options=[(stack,'Z stack')],identities=identities)
d.show_result(data);d.show();app.processEvents();d.render_images();app.processEvents()
if a.run_preview:
    d.run_match();deadline=time.monotonic()+120
    while d.job is not None and time.monotonic()<deadline:
        app.processEvents();time.sleep(.02)
    if d.job is not None:raise RuntimeError('Offline preview exceeded acceptance deadline')
    if not d.data[3].get('preview'):raise RuntimeError(d.status.text())
    print('Preview:',d.data[3]['stopReason'],'iterations:',len(d.data[3]['iterations']))
if a.screenshot:
    app.processEvents()
    if not d.grab().save(a.screenshot):raise RuntimeError('Could not save screenshot')
if a.export_only:
    print(d.export_report());d.close()
else:raise SystemExit(app.exec())
