"""Read pinned local slide recordings and preview their geometry offline.
Mandatory: Do not modify ANY existing MES program, code, or installation file.
Owner-API reads/private exports only. No MES control, ROI setters, native file
handles, task copies, scanning, illumination, serial or motion commands.
"""
import argparse
import json
import os
from pathlib import Path
import sys
import uuid

os.environ['QT_QPA_PLATFORM'] = 'offscreen'
ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'mesc_hacker_femtoapi/src')]
import numpy as np
import pyqtgraph as pg
from PySide6.QtCore import QRectF
from PySide6.QtGui import QFont, QFontDatabase
from PySide6.QtWidgets import QApplication
from scipy.spatial.transform import Rotation
from roi_relocation import api as inputs
from mesc_reader_app.femtoapi_transport import ReadOnlyFemtoAPI, download_recording


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('catalog', type=Path)
    parser.add_argument('handles', nargs='+')
    args = parser.parse_args()
    baseline = json.loads(args.catalog.read_text(encoding='utf-8'))
    pins = {u['handle']: (f['metadata'],u['base']) for f in baseline['catalog'] for u in f['units']}
    if baseline['activeUnits']:
        raise ValueError('An active recording was present in the pinned inventory')
    folder = ROOT/'roi_relocation/runtime'/('slide_sources_'+uuid.uuid4().hex)
    folder.mkdir()
    reader = ReadOnlyFemtoAPI().connect()
    rows = []
    try:
        for handle in args.handles:
            file, base = pins[handle]
            source = inputs.read_rois(handle)
            if source['identity']['fileUuid'] != file['uuid'] or source['identity']['unitUuid'] != base['uuid']:
                raise ValueError('Local source identity changed')
            if source['metadata']['BaseUnitMetadata'] != base:
                raise ValueError('Local source metadata changed')
            reference = inputs.read_anchor(source)
            if reference['identity']['fileUuid'] != file['uuid']:
                raise ValueError('Reference file identity differs')
            vp = reference['identity']['viewport']
            if Rotation.from_quat(vp['geomTransRot']).magnitude() > 1e-6:
                raise ValueError('Local optical preview requires an axis-aligned reference')
            directory, manifest = download_recording(reader, handle, chunk_planes=4096, require_viewport=False)
            arrays = [np.load(directory/c['file'],allow_pickle=False) for c in manifest['channels']]
            if manifest['sourceUnitUuid'] != base['uuid'] or reader.unit_metadata(handle,'BaseUnitMetadata') != base:
                raise ValueError('Trial identity changed while reading')
            if reader.query('getFileMetadata',handle.split(',')[0])['uuid'] != file['uuid']:
                raise ValueError('File identity changed while reading')
            np.savez(folder/(handle.replace(',','_')+'_reference.npz'),pixels=reference['pixels'])
            z = [p[2] for roi in source['rois'] for p in roi['outlineXYZ_um']]
            row = dict(handle=handle, sourceIdentity=source['identity'], referenceIdentity=reference['identity'],
                method=base['methodType'], nativePattern=source['patternIndex0']+1, pattern=source['pattern'],
                roiCount=len(source['rois']), rois=source['rois'], viewport=vp,
                pitchXYUm=reference['pixel_size_xy_um'], channels=reference['channels'],
                roiZRangeUm=[min(z),max(z)], trialExport=str(directory), trialShapes=[list(a.shape) for a in arrays],
                durationMs=base.get('measurementLengthInMsActual'), sourceFolder=source['folder'],
                samplingAndGeometryRead=True, hardwareCommandsSent=False, relocationVerified=False)
            rows.append(row)
            print(json.dumps({k:row[k] for k in ('handle','method','nativePattern','roiCount','roiZRangeUm','trialShapes','durationMs')},indent=2),flush=True)
        plot(rows,folder)
    finally:
        reader.close()
        (folder/'api_audit.json').write_text(json.dumps(reader.audit,indent=2),encoding='utf-8')
        (folder/'report.json').write_text(json.dumps(dict(rows=rows,hardwareCommandsSent=False,physicalRelocationVerified=False),indent=2),encoding='utf-8')
        print('Report:',folder/'report.json',flush=True)


def plot(rows,folder,heading='XY projection of recorded 3D ROIs on their own reference — no relocation or hardware commands'):
    app = QApplication.instance() or QApplication([])
    QFontDatabase.addApplicationFont('C:/Windows/Fonts/arial.ttf');app.setFont(QFont('Arial',10))
    widget = pg.GraphicsLayoutWidget();widget.setBackground('w');widget.resize(700*len(rows),760)
    widget.addLabel(heading,col=0,colspan=len(rows),color='#334455')
    for column,row in enumerate(rows):
        data=np.load(folder/(row['handle'].replace(',','_')+'_reference.npz'),allow_pickle=False)['pixels']
        channel='UR' if 'UR' in row['channels'] else row['channels'][0]
        image=data[row['channels'].index(channel)];lo,hi=np.percentile(image,[1,99.5]);vp=row['viewport'];origin=vp['geomTransTransl']
        p=widget.addPlot(row=1,col=column,title=f"{row['handle']} | {row['method']} | {row['roiCount']} ROIs | {channel}")
        p.setAspectLocked(True);p.setLabel('bottom','MES scan X (um)');p.setLabel('left','MES scan Y (um)')
        item=pg.ImageItem(image.T,levels=(lo,max(hi,lo+1e-12)));p.addItem(item);item.setRect(QRectF(origin[0],origin[1],vp['width'],vp['height']))
        for roi in row['rois']:
            points=np.asarray(roi['outlineXYZ_um']);closed=np.vstack([points,points[0]]) if roi['kind']=='contour' else points
            p.plot(closed[:,0],closed[:,1],pen=pg.mkPen('#00ffff',width=2))
            label=pg.TextItem(str(roi['number']),color='#ffff00',anchor=(0,.5));label.setPos(*roi['centerXYZ_um'][:2]);p.addItem(label)
    widget.show();app.processEvents()
    if not widget.grab().save(str(folder/'roi_overlays.png')):raise OSError('Cannot save overlay')
    widget.close()


if __name__ == '__main__':
    main()
