"""Offline native-frame direction diagnostics; no hardware dependencies.

Mandatory: Do not modify ANY existing MES program, code, or installation file.
Raw-array axes are explicitly distinct from display X/Y until orientation is
verified. Diagnostic JSON is owned by this module and never enables actuation.
"""
from pathlib import Path
import json
import sys

import numpy as np
from scipy import ndimage,optimize

ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'mesc_hacker_femtoapi/src'))
from mesc_reader_app.registration import LinearZNCC,preprocess,phase_translation


def translation(reference,current,max_shift_px=5):
    ref=preprocess(reference);cur=preprocess(current)
    engine=LinearZNCC(ref,cur.shape,max_shift_px)
    scores=engine.scores(cur);peak=np.unravel_index(np.argmax(scores),scores.shape)
    initial=np.array([engine.ys[peak[0]],engine.xs[peak[1]]],float)
    yy,xx=np.mgrid[10:cur.shape[0]-10,10:cur.shape[1]-10]
    fixed=cur[10:-10,10:-10].ravel().astype(float);fixed-=fixed.mean()
    def score(shift):
        warped=ndimage.map_coordinates(ref,[yy-shift[0],xx-shift[1]],order=1,mode='constant').ravel().astype(float)
        warped-=warped.mean();denom=np.linalg.norm(warped)*np.linalg.norm(fixed)
        return float(warped@fixed/denom) if denom else -1.
    fit=optimize.minimize(lambda x:-score(x),initial,method='Powell',bounds=[(s-.9,s+.9) for s in initial],options=dict(xtol=.005))
    shift=fit.x if fit.success else initial
    return dict(rawArrayShiftAxis0Axis1_px=shift.tolist(),zncc=score(shift),phaseCorrelationRawShift=phase_translation(cur,ref))


def analyze(folder):
    folder=Path(folder);base=np.load(folder/'baseline.npy',allow_pickle=False)
    result=dict(nativePixelShape=list(base.shape),nativeOrientationVerified=False,
                hardwareCommandAllowed=False,measurements={})
    for name in ('xy1_plus','xy1_minus','xy2_plus','xy2_minus','xy1_extended_plus','xy1_extended_minus',
                 'xy2_extended_plus','xy2_extended_minus','objective_plus','objective_minus','ao_plus','ao_minus'):
        path=folder/(name+'.npy')
        if not path.exists():continue
        data=np.load(path,allow_pickle=False)
        if data.shape!=base.shape:raise ValueError('Capture shape changed')
        result['measurements'][name]=[translation(base[:,:,c],data[:,:,c]) for c in range(base.shape[2])]
    if all((folder/(name+'.npy')).exists() for name in ('objective_plus','objective_minus','ao_plus','ao_minus')):
        z={name:np.load(folder/(name+'.npy'),allow_pickle=False) for name in ('objective_plus','objective_minus','ao_plus','ao_minus')}
        result['zCrossComparisons']={}
        for obj in ('objective_plus','objective_minus'):
            for ao in ('ao_plus','ao_minus'):
                result['zCrossComparisons'][obj+'__'+ao]=[translation(z[obj][:,:,c],z[ao][:,:,c])['zncc'] for c in range(base.shape[2])]
    (folder/'direction_analysis.json').write_text(json.dumps(result,indent=2,allow_nan=False),encoding='utf-8')
    print(json.dumps(result,indent=2));return result


if __name__=='__main__':analyze(sys.argv[1])
