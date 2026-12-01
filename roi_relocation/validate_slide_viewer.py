"""Read-only end-to-end viewer validation on exact local specimen recordings.
Mandatory: Do not modify ANY existing MES program, code, or installation file.
Owner-API/private snapshots only; no native .mesc handle or hardware controls.
"""
import argparse,json,sys,time,uuid
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path[:0]=[str(ROOT),str(ROOT/'mesc_hacker_femtoapi/src')]
from mesc_reader_app.femtoapi_source import FemtoRepository
from mesc_reader_app.reader import read_image,traces


def main():
    p=argparse.ArgumentParser();p.add_argument('sourceReport',type=Path);a=p.parse_args()
    pins=json.loads(a.sourceReport.read_text())['rows'];repo=FemtoRepository();rows=[]
    folder=ROOT/'roi_relocation/runtime'/('slide_viewer_'+uuid.uuid4().hex);folder.mkdir()
    try:
        catalog=repo.refresh()
        for pin in pins:
            units=[u for f in catalog for u in f.units if u.api_handle==pin['handle'] and u.api_unit_uuid==pin['sourceIdentity']['unitUuid']]
            if len(units)!=1:raise ValueError('Pinned local source is missing or changed')
            unit=units[0];t0=time.perf_counter();preview=repo.preview(unit);previewSeconds=time.perf_counter()-t0
            image=read_image(preview,('UG','UR'))
            print(json.dumps(dict(handle=pin['handle'],previewRois=len(preview.measurement_rois),imageChannels=list(image),warnings=preview.warnings,privatePreview=str(preview.file)),indent=2),flush=True)
            if len(preview.measurement_rois)!=pin['roiCount'] or set(image)!={'UG','UR'}:raise ValueError('Preview geometry/image missing')
            t0=time.perf_counter();full=repo.materialize(unit);fullSeconds=time.perf_counter()-t0
            axis,signals=traces(full,('UG','UR'))
            if full.error or len(full.measurement_rois)!=pin['roiCount'] or not full.trace_capable:raise ValueError('Full viewer data unavailable')
            expected=pin['trialShapes'][0][1] if full.method==6 else pin['trialShapes'][0][0]
            if len(axis)!=expected:raise ValueError('Time axis does not match source')
            rows.append(dict(handle=pin['handle'],previewSeconds=previewSeconds,fullSeconds=fullSeconds,
                measurementRois=len(full.measurement_rois),analysisRois=len(full.rois),
                imageShapes={k:list(v.shape) for k,v in image.items()},traceShapes={k:list(v.shape) for k,v in signals.items()},
                timeSamples=len(axis),privateSnapshot=str(full.file),sourceNativeFileOpened=False))
            print(json.dumps(rows[-1],indent=2),flush=True)
    finally:
        repo.disconnect();(folder/'report.json').write_text(json.dumps(dict(rows=rows,hardwareCommandsSent=False),indent=2),encoding='utf-8');print('Report:',folder/'report.json',flush=True)


if __name__=='__main__':main()
