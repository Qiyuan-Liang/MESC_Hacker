"""Read-only historical dataset acceptance. Never imports a microscope controller.
Mandatory: Do not modify ANY existing MES program, code, or installation file.
"""
import json,sys
from pathlib import Path
import numpy as np
root=Path(__file__).resolve().parents[1];sys.path[:0]=[str(root),str(root/'mesc_hacker_femtoapi/src')]
from roi_relocation import api
from roi_relocation.core import anchor_transform,center
from roi_relocation.matching import match_anchor


def main():
    folder=api.new_folder('recorded_acceptance')
    source=api.read_rois('12,0,3');reference=api.read_anchor(source)
    assert source['comment'].casefold()=='mz_puff_1' and len(source['rois'])==20
    assert source['patternIndex0']==1
    a=center(reference['identity']['viewport']);t=anchor_transform(a,a+[10,-6,4])
    simulated=api.proposal(source,t,dict(mode='known_translation_simulation'))
    for row in simulated['rois']:
        np.testing.assert_allclose(row['deltaXYZ_um'],[10,-6,4],atol=1e-8)
        np.testing.assert_allclose(t.inverse().points(row['new']['outlineXYZ_um']),row['old']['outlineXYZ_um'],atol=1e-8)
        assert abs(row['distanceFromOldAnchorUm']-row['distanceFromNewAnchorUm'])<1e-8
    print('20 ROI translation/inverse/distance checks passed',flush=True)
    current=api.read_volume('12,0,0',progress=lambda done,total:print(f'Read image planes: {done}/{total}',flush=True))
    t,q,visual=match_anchor(reference,current)
    proposal=api.proposal(source,t,q);export=api.save_proposal(proposal)
    np.savez_compressed(folder/'inputs.npz',reference=reference['pixels'],current=current['pixels'])
    (folder/'inputs.json').write_text(json.dumps(dict(source=source,reference={k:v for k,v in reference.items() if k!='pixels'},current={k:v.tolist() if isinstance(v,np.ndarray) else v for k,v in current.items() if k!='pixels'}),indent=2),encoding='utf-8')
    report=dict(status='recorded_analysis_completed',source=source['identity'],activePatternIndex0=source['patternIndex0'],
        roiCount=20,simulationVerified=True,transform=t.as_dict(),quality=q,proposalFolder=str(export),
        microscopeActions=False,physicalCellRetrievalVerified=False)
    (folder/'result.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
    print(json.dumps(report,indent=2),flush=True);print('Report:',folder/'result.json',flush=True)

if __name__=='__main__':main()
