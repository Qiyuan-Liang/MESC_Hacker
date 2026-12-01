# Mandatory: Do not modify ANY existing MES program, code, or installation file.
"""Generate reproducible PNG/Windows ICO assets from the editable SVG.

Run: uv run python packaging/generate_icons.py
On macOS this also generates ICNS using Apple's iconutil.
"""
from pathlib import Path
import struct
import subprocess
import sys
import tempfile

from PySide6.QtCore import QByteArray, QBuffer, QIODevice, Qt
from PySide6.QtGui import QImage, QPainter
from PySide6.QtSvg import QSvgRenderer

ASSETS=Path(__file__).resolve().parents[1]/'src/mesc_reader_app/assets'


def png(size):
    renderer=QSvgRenderer(str(ASSETS/'smile.svg'))
    if not renderer.isValid(): raise ValueError('Invalid SVG icon')
    image=QImage(size,size,QImage.Format.Format_ARGB32)
    image.fill(Qt.GlobalColor.transparent)
    painter=QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    renderer.render(painter);painter.end()
    data=QByteArray();buffer=QBuffer(data)
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    if not image.save(buffer,'PNG'): raise RuntimeError('PNG encoder unavailable')
    return bytes(data)


def main():
    (ASSETS/'smile.png').write_bytes(png(512))
    sizes=(16,24,32,48,64,128,256)
    images=[png(size) for size in sizes]
    directory=bytearray(struct.pack('<HHH',0,1,len(images)))
    offset=6+16*len(images)
    for size,data in zip(sizes,images):
        directory.extend(struct.pack('<BBBBHHII',size%256,size%256,0,0,1,32,len(data),offset))
        offset+=len(data)
    (ASSETS/'smile.ico').write_bytes(bytes(directory)+b''.join(images))
    if sys.platform=='darwin':
        with tempfile.TemporaryDirectory(prefix='mesc-icon-') as folder:
            iconset=Path(folder)/'smile.iconset';iconset.mkdir()
            for size in (16,32,128,256,512):
                for scale in (1,2):
                    suffix='@2x' if scale==2 else ''
                    (iconset/f'icon_{size}x{size}{suffix}.png').write_bytes(png(size*scale))
            subprocess.run(['/usr/bin/iconutil','-c','icns',str(iconset),'-o',str(ASSETS/'smile.icns')],check=True)
    print(f'Icons generated in {ASSETS}')


if __name__=='__main__': main()
