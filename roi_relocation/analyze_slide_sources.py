"""Offline ROI sampling checks and image-only comparison of pinned slide exports.
Mandatory: Do not modify ANY existing MES program, code, or installation file.
No API/MES/serial connection, native-file access, acquisition or movement.
"""
import argparse
import json
from pathlib import Path
import sys
import numpy as np
from scipy.spatial.transform import Rotation

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/'mesc_hacker_femtoapi/src')]
from mesc_reader_app.registration import register_plane_pair
from mesc_reader_app.femtoapi_source import method_number
from fov_motion.metric_grid import common_metric_images


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('folder',type=Path);args=parser.parse_args()
    folder=args.folder.resolve()
    if not folder.is_relative_to(ROOT/'roi_relocation/runtime'):raise ValueError('Use private saved evidence only')
    rows=json.loads((folder/'report.json').read_text(encoding='utf-8'))['rows'];results=[]
    for row in rows:
        source=Path(row['trialExport']);manifest=json.loads((source/'manifest.json').read_text())
        if manifest['sourceUnitUuid']!=row['sourceIdentity']['unitUuid'] or manifest['status']!='export_verified':raise ValueError('Wrong source export')
        traces=[];rectangles=[];coverage=np.zeros(tuple(row['trialShapes'][0][-2:]),bool) if method_number(row['method'])==8 else np.zeros(row['trialShapes'][0][-1],bool)
        for roi in row['rois']:
            rect=roi['measurementPixels'];x0,y0=rect['lowerLeftFramePix'];x1,y1=rect['upperRightFramePix']
            if min(x0,y0)<0 or x1<x0 or y1<y0:raise ValueError('Invalid ROI sampling rectangle')
            rectangles.append([x1-x0+1,y1-y0+1])
            if method_number(row['method'])==6:
                if y0!=0 or y1!=0 or x1>=coverage.shape[0] or coverage[x0:x1+1].any():raise ValueError('Unknown Line frame map')
                coverage[x0:x1+1]=True
            else:
                if y1>=coverage.shape[0] or x1>=coverage.shape[1] or coverage[y0:y1+1,x0:x1+1].any():raise ValueError('Overlapping/outside packed Chessboard ROI')
                coverage[y0:y1+1,x0:x1+1]=True
        for channel in manifest['channels']:
            volume=np.load(source/channel['file'],allow_pickle=False);values=[]
            for roi in row['rois']:
                x0,y0=roi['measurementPixels']['lowerLeftFramePix'];x1,y1=roi['measurementPixels']['upperRightFramePix']
                signal=volume[0,:,x0:x1+1].mean(axis=1) if method_number(row['method'])==6 else volume[:,y0:y1+1,x0:x1+1].mean(axis=(1,2))
                values.append(signal)
            traces.append(np.stack(values))
        traces=np.stack(traces);np.savez(folder/(row['handle'].replace(',','_')+'_roi_traces.npz'),rawMean=traces,channels=[c['name'] for c in manifest['channels']])
        results.append(dict(handle=row['handle'],mode=row['method'],roiCount=row['roiCount'],packedPixelCoverage=float(coverage.mean()),
            roiGridXY=rectangles,rawMeanTraceShape=list(traces.shape),
            patternTiltDegrees=float(np.rad2deg(Rotation.from_quat(row['pattern']['rotation']).magnitude())),
            roiZOffsetFromReferenceUm=(np.asarray(row['roiZRangeUm'])-row['viewport']['geomTransTransl'][2]).tolist(),
            roiPositionsAreThreeDimensional=True,scanMetadataAndArrayLayoutConsistent=True))
    a,b=rows
    ref=np.load(folder/(a['handle'].replace(',','_')+'_reference.npz'),allow_pickle=False)['pixels']
    cur=np.load(folder/(b['handle'].replace(',','_')+'_reference.npz'),allow_pickle=False)['pixels']
    if a['channels']!=b['channels']:raise ValueError('Compare channel identities explicitly')
    ref,cur,pitch=common_metric_images(ref,cur,a['pitchXYUm'],b['pitchXYUm'])
    matches=[]
    for name,r,c in zip(a['channels'],ref,cur):
        m=register_plane_pair(r,c,max_shift_px=10)
        matches.append(dict(channel=name,zncc=m['zncc'],centerOffsetXYUm=(np.asarray(m['referenceCenterOffsetYX_px'])[::-1]*pitch).tolist(),
                            atSearchBoundary=m['atSearchBoundary'],xyPeakMargin=m['xyPeakMargin']))
    report=dict(sampling=results,betweenRecordedReferences=matches,hardwareCommandsSent=False,
        zShiftEstimated=False,physicalRelocationVerified=False,
        note='Two same-plane recorded references cannot establish axial shift. XY comparison is image-only, not a live hardware match.')
    (folder/'analysis.json').write_text(json.dumps(report,indent=2,allow_nan=False),encoding='utf-8');print(json.dumps(report,indent=2))


if __name__=='__main__':main()
