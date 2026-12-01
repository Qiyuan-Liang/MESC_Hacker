"""Offline UI review from an existing acceptance cache; no API/MES calls.
Mandatory: Do not modify ANY existing MES program, code, or installation file.
"""
import os,sys,json
from pathlib import Path
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
root=Path(__file__).resolve().parents[1];sys.path[:0]=[str(root),str(root/'mesc_hacker_femtoapi/src')]
import numpy as np
from PySide6.QtWidgets import QApplication
from PySide6.QtGui import QFont,QFontDatabase
from roi_relocation.app import RoiWindow
from roi_relocation.core import RigidTransform


def main():
    folder=Path(sys.argv[1]);data=json.loads((folder/'inputs.json').read_text());r=json.loads((folder/'result.json').read_text())
    p=np.load(folder/'inputs.npz',allow_pickle=False);ref=data['reference'];ref['pixels']=p['reference']
    q=r['quality'];z=q['registration']['interpolatedPlaneIndex0'];i=int(z);f=z-i
    current=p['current'][:,i]*(1-f)+p['current'][:,i+1]*f
    app=QApplication([]);QFontDatabase.addApplicationFont('C:/Windows/Fonts/arial.ttf');app.setFont(QFont('Arial',9));w=RoiWindow();w.source=data['source'];w.reference=ref
    w.source_combo.addItem('12,0,3 · MZ_puff_1','12,0,3');w.target_combo.addItem('12,0,0 · recorded Z stack','12,0,0')
    t=r['transform'];transform=RigidTransform(t['rotation'],t['oldAnchorXYZ_um'],t['newAnchorXYZ_um'],t['method'])
    w.accept(transform,q,dict(current=current,currentViewport=data['current']['viewport'],pitch=data['current']['pitch']))
    w.show();app.processEvents();w.grab().save(str(folder/'workbench.png'));w.close()
    print(folder/'workbench.png')

if __name__=='__main__':main()
