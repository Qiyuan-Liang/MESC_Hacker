"""Offline channel/depth review of the stopped, exactly verified slide stacks.
Mandatory: Do not modify ANY existing MES program, code, or installation file.
No controller/API/native file handle, motion, focus, illumination or acquisition.
"""
import argparse,json,sys
from pathlib import Path
import numpy as np
ROOT=Path(__file__).resolve().parents[1];sys.path[:0]=[str(ROOT),str(ROOT/'mesc_hacker_femtoapi/src')]
from mesc_reader_app.registration import register_plane_volume


def main():
    p=argparse.ArgumentParser();p.add_argument('trial',type=Path);a=p.parse_args();report=json.loads((a.trial/'result.json').read_text())
    volumes=[]
    for item in report['stacks']:
        cache=Path(item['pixelExport']);m=json.loads((cache/'manifest.json').read_text())
        if m['sourceUnitUuid']!=item['unitUuid']:raise ValueError('Wrong source identity')
        volumes.append(np.stack([np.load(cache/c['file'],allow_pickle=False) for c in m['channels']]))
    pitch=[report['stacks'][0]['base']['pixelSizeX'][0],report['stacks'][0]['base']['pixelSizeY'][0]];z=np.arange(7)*4-12
    results={}
    for name,indices in [('UG',[0]),('UR',[1]),('joint',[0,1])]:
        fit=register_plane_volume(volumes[0][indices,3],volumes[1][indices],pitch,z,max_shift_px=[15/pitch[1],15/pitch[0]])
        results[name]=fit
    (a.trial/'stopped_fit_review.json').write_text(json.dumps(dict(results=results,hardwareCommandsSent=False),indent=2),encoding='utf-8')
    for name,r in results.items():print(json.dumps(dict(channel=name,xyUm=r['referenceCenterOffsetXY_um'],zUm=r['matchedZ_um'],bestPlane=r['bestPlaneNumber1'],zncc=r['jointZncc'],flags=r['qualityFlags'],profiles=r['channelProfiles']),indent=2))


if __name__=='__main__':main()
