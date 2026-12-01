"""Compare independent combined-offset data against constant-power axis fits.
Mandatory: Do not modify ANY existing MES program, code, or installation file.
Owner API metadata reads/private saved pixels only; no control, power, ROI writes
or automatic calibration promotion. Time separation remains an explicit caveat.
"""
import argparse,json,sys
from pathlib import Path
import numpy as np
ROOT=Path(__file__).resolve().parents[1];sys.path[:0]=[str(ROOT),str(ROOT/'mesc_hacker_femtoapi/src')]
from mesc_reader_app.femtoapi_transport import ReadOnlyFemtoAPI
from mesc_reader_app.registration import register_plane_volume


def pixels(record):
    cache=Path(record['pixelExport']);manifest=json.loads((cache/'manifest.json').read_text())
    if manifest['sourceUnitUuid']!=record['unitUuid']:raise ValueError('Cached unit identity changed')
    return np.stack([np.load(cache/c['file'],allow_pickle=False) for c in manifest['channels']])


def main():
    p=argparse.ArgumentParser();p.add_argument('calibration',type=Path);p.add_argument('offsetTrial',type=Path);a=p.parse_args()
    cal=json.loads((a.calibration/'result.json').read_text());old=json.loads((a.offsetTrial/'result.json').read_text())
    if cal['state']!='isolated_axis_calibration_measured_and_returned':raise ValueError('Completed calibration required')
    baseline=cal['stacks'][0];offset=old['stacks'][1];api=ReadOnlyFemtoAPI().connect()
    try:
        recorded={}
        for item in (baseline,offset):
            b=api.unit_metadata(item['unit'],'BaseUnitMetadata')
            if b['uuid']!=item['unitUuid'] or b['isBeingRecorded'] is not False:raise ValueError('Recording changed')
            devices=api.unit_metadata(item['unit'],'Device');power=[x['position'] for x in devices['devices'] if x['name']=='AO']
            if power!=[10]:raise ValueError('Comparison requires recorded power10 in both units')
            recorded[item['unit']]=dict(base=b,devices=devices)
    finally:api.close()
    reference=pixels(baseline)[:,3];volume=pixels(offset);pitch=[baseline['base']['pixelSizeX'][0],baseline['base']['pixelSizeY'][0]];z=np.arange(7)*4-12
    fit=register_plane_volume(reference,volume,pitch,z,max_shift_px=[15/pitch[1],15/pitch[0]])
    start=cal['returnedTestStart'];end=offset['beforeStage'];travel=np.array([end[str(i)]['position_um']-start[str(i)]['position_um'] for i in (1,2)])
    matrix=np.asarray(cal['draftCalibration']['imageShiftPerActuatorUm']);predicted=matrix@travel;observed=np.asarray(fit['referenceCenterOffsetXY_um'])
    delta_seconds=recorded[offset['unit']]['base']['measurementDatePosix']-recorded[baseline['unit']]['base']['measurementDatePosix']
    report=dict(referenceUnit=baseline['unit'],combinedOffsetUnit=offset['unit'],actualStageDeltaUm=travel.tolist(),
        predictedFeatureXYUm=predicted.tolist(),observedFeatureXYUm=observed.tolist(),errorUm=float(np.linalg.norm(predicted-observed)),
        match=fit,powerMatchedAt10=True,measurementTimeDifferenceSeconds=delta_seconds,
        independentCombinedOffsetNotUsedInFit=True,freshPairedHoldout=False,automaticCalibrationPromoted=False,
        note='Matched recorded power, different acquisition times; drift/time confounding is not excluded. No hardware action or calibration promotion.')
    (a.calibration/'matched_power_holdout.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
    (a.calibration/'holdout_recorded_metadata.json').write_text(json.dumps(recorded,indent=2),encoding='utf-8')
    print(json.dumps({k:v for k,v in report.items() if k!='match'},indent=2));print('ZNCC',fit['jointZncc'],'Z',fit['matchedZ_um'],'flags',fit['qualityFlags'])


if __name__=='__main__':main()
