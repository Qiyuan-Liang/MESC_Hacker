"""Preview privately exported native pixels offline; never a fresh-capture receipt.
Mandatory: Do not modify ANY existing MES program, code, or installation file.
No MES/API/serial connection, native file access, acquisition or motion.
"""
import argparse
import json
import os
from pathlib import Path

os.environ['QT_QPA_PLATFORM'] = 'offscreen'
import numpy as np
from scipy.io import loadmat
import pyqtgraph as pg
from PySide6.QtCore import QRectF
from PySide6.QtGui import QFont, QFontDatabase
from PySide6.QtWidgets import QApplication


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder', type=Path)
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    folder = args.folder.resolve()
    if not folder.is_relative_to(root / 'control_v5/runtime'):
        raise ValueError('Only private exported evidence is supported')
    report = json.loads((folder / 'report.json').read_text(encoding='utf-8'))
    mat = loadmat(folder / 'cached.mat', simplify_cells=True)
    pixels = np.asarray(mat['pixels'])
    if pixels.ndim == 2:
        pixels = pixels[:, :, None]
    vp = mat['viewport']
    if pixels.shape[:2] != (vp['pixelNumberX'], vp['pixelNumberY']) or vp['axisOrder'] != '312':
        raise ValueError('Unsupported native image layout')
    if not np.allclose(np.asarray(vp['rotationQuaternion']).reshape(4), [1, 0, 0, 0]):
        raise ValueError('This physical XY preview requires axis-aligned images')
    images = pixels.transpose(2, 1, 0)
    channels = np.asarray(mat['channelNames']).reshape(-1).tolist()
    origin = np.asarray(vp['translationUm']).reshape(3)
    extent = [origin[0], origin[0] + vp['widthUm'], origin[1], origin[1] + vp['heightUm']]
    app = QApplication.instance() or QApplication([])
    QFontDatabase.addApplicationFont('C:/Windows/Fonts/arial.ttf')
    app.setFont(QFont('Arial', 10))
    widget = pg.GraphicsLayoutWidget()
    widget.setBackground('w')
    widget.resize(640 * len(images), 670)
    widget.addLabel('Stored background inspection only — no new capture; freshness unverified', col=0, colspan=len(images), color='#334455')
    stats = []
    for column, (image, name) in enumerate(zip(images, channels)):
        lo, hi = np.percentile(image, [1, 99.5])
        plot = widget.addPlot(row=1, col=column, title=f'{name} | native scan Z {origin[2]:.2f} µm')
        plot.setLabel('bottom', 'MES scan X (µm)')
        plot.setLabel('left', 'MES scan Y (µm)')
        plot.setAspectLocked(True)
        item = pg.ImageItem(image.T, levels=(lo, max(hi, lo + 1e-12)))
        plot.addItem(item)
        item.setRect(QRectF(extent[0], extent[2], vp['widthUm'], vp['heightUm']))
        stats.append(dict(channel=name, minimum=float(image.min()), maximum=float(image.max()),
                          p01=float(lo), p995=float(hi), standardDeviation=float(image.std())))
    output = folder / 'preview.png'
    widget.show()
    app.processEvents()
    if not widget.grab().save(str(output)):
        raise OSError('Could not save preview')
    widget.close()
    summary = dict(source=str(folder), freshAcquisitionVerified=False, stopReason=report['stopReason'],
                   viewport=report['viewport'], channels=stats, hardwareCommandsSent=False)
    (folder / 'preview_summary.json').write_text(json.dumps(summary, indent=2), encoding='utf-8')
    print(json.dumps(summary, indent=2))
    print('Preview:', output)


if __name__ == '__main__':
    main()
