"""Match saved local slide anchors into a verified native AO stack offline.
Mandatory: Do not modify ANY existing MES program, code, or installation file.
No connection, native pattern write, stage/focus action or acquisition. Output
is a coordinate proposal, never a physical-convergence or cell-identity claim.
"""
import argparse,json,sys,uuid
from pathlib import Path
import numpy as np
from copy import deepcopy
ROOT=Path(__file__).resolve().parents[1];sys.path[:0]=[str(ROOT),str(ROOT/'mesc_hacker_femtoapi/src')]
from roi_relocation.matching import match_anchor
from roi_relocation.core import transform_geometry,roi_geometry,anchor_transform
from mesc_reader_app.roi_transfer import transform_pattern


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('sourceFolder',type=Path);p.add_argument('verifiedStack',type=Path);a=p.parse_args()
    rows=json.loads((a.sourceFolder/'report.json').read_text())['rows'];stack=json.loads(a.verifiedStack.read_text());cache=Path(stack['pixelExport']);manifest=json.loads((cache/'manifest.json').read_text())
    if not stack.get('apiVerified') or not stack.get('finished') or manifest['sourceUnitUuid']!=stack['unitUuid']:raise ValueError('Exact Finished/API-verified stack required')
    current=dict(pixels=np.stack([np.load(cache/c['file'],allow_pickle=False) for c in manifest['channels']]),
        channels=[c['name'] for c in manifest['channels']],viewport=stack['viewport'],
        z_um=stack['base']['minZ']+np.arange(7)*stack['base']['pixelSizeZ'][0],
        pitch=[stack['base']['pixelSizeX'][0],stack['base']['pixelSizeY'][0]],identity=dict(handle=','.join(map(str,stack['unitHandle'])),unitUuid=stack['unitUuid']))
    folder=ROOT/'roi_relocation/runtime'/('slide_match_'+uuid.uuid4().hex);folder.mkdir();results=[]
    # These references are pixel-identical; analyze once and explicitly reuse
    # only after confirming both the arrays and physical geometry are identical.
    first=rows[0];pixels=np.load(a.sourceFolder/(first['handle'].replace(',','_')+'_reference.npz'),allow_pickle=False)['pixels']
    reference=dict(pixels=pixels,channels=first['channels'],pixel_size_xy_um=first['pitchXYUm'],identity=first['referenceIdentity'])
    t,quality,visual=match_anchor(reference,current,channels=['UG','UR'],max_shift_um=20)
    for row in rows:
        other=np.load(a.sourceFolder/(row['handle'].replace(',','_')+'_reference.npz'),allow_pickle=False)['pixels']
        if not np.array_equal(other,pixels) or row['viewport']!=first['viewport'] or row['pitchXYUm']!=first['pitchXYUm']:raise ValueError('Cannot reuse match across different local anchors')
        metadata=json.loads((Path(row['sourceFolder'])/'metadata.json').read_text());changed=transform_geometry(metadata,t);matrix=t.as_dict()['homogeneousMatrix']
        after=roi_geometry(changed);pattern=transform_pattern(row['pattern'],matrix)
        preserved={k:v for k,v in row['pattern'].items() if k not in ('guideLine','centerPoints','rotation')}
        if preserved!={k:v for k,v in pattern.items() if k not in ('guideLine','centerPoints','rotation')}:raise ValueError('Sampling parameter changed')
        delta=np.asarray(t.as_dict()['homogeneousMatrix'])[:3,3]
        for before,now in zip(row['rois'],after):np.testing.assert_allclose(np.asarray(now['outlineXYZ_um'])-before['outlineXYZ_um'],np.broadcast_to(delta,np.asarray(now['outlineXYZ_um']).shape),atol=1e-8,rtol=0)
        result=dict(sourceHandle=row['handle'],sourceIdentity=row['sourceIdentity'],transform=t.as_dict(),quality=quality,
            originalPattern=row['pattern'],translatedPattern=pattern,translatedRois=after,
            samplingParametersPreserved=True,nativeWriteAllowed=False,physicalConvergenceVerified=False)
        results.append(result)
        (folder/(row['handle'].replace(',','_')+'_proposal.json')).write_text(json.dumps(result,indent=2),encoding='utf-8')
    summary=dict(sourceHandles=[r['handle'] for r in rows],targetUnit=current['identity'],transform=t.as_dict(),quality=quality,
        nativeCurrentFocus=stack['focus'],physicalConvergenceVerified=False,hardwareCommandsSent=False)
    (folder/'result.json').write_text(json.dumps(summary,indent=2),encoding='utf-8')
    np.savez(folder/'comparison.npz',**{k:visual[k] for k in ('reference','current')})
    from roi_relocation.inspect_slide_recordings import plot
    shown=[]
    for row,result in zip(rows,results):
        item=deepcopy(row);item['rois']=result['translatedRois'];item['viewport']=deepcopy(current['viewport'])
        item['viewport']['geomTransTransl'][2]=float(t.new_anchor[2])
        np.savez(folder/(row['handle'].replace(',','_')+'_reference.npz'),pixels=visual['current'])
        shown.append(item)
    plot(shown,folder,heading='COARSE coordinate proposals on interpolated current plane — XY projection; no ROI loaded or focus correction')
    print('Report:',folder/'result.json');print(json.dumps(dict(transform=t.as_dict(),acceptedForProposal=quality['acceptedForCoordinateProposal'],flags=quality['flags'],registration=quality['registration']),indent=2))


if __name__=='__main__':main()
