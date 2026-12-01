"""Read the exact COM12 Thorlabs stage for a proposed slide test; never move.
Mandatory: Do not modify ANY existing MES program, code, or installation file.
COM6/COM7 lasers untouched. Uses the existing official-SDK adapter, only the
verified MCM301 identity and channels1/2; no move/home/zero/settings command.
"""
import json,sys,uuid
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from stage_xy.controller import Controller


def main():
    folder=ROOT/'roi_relocation/runtime'/('slide_stage_'+uuid.uuid4().hex);folder.mkdir()
    stage=Controller(travel_limit_um=10)
    try:
        devices=[d for d in stage.devices() if d['serial']=='TP03852161-698754']
        if len(devices)!=1 or devices[0]['port']!='COM12':raise ValueError('Expected MCM301 on COM12; stop without remap or another port')
        stage.connect(devices[0]);snapshot=stage.snapshot()
        report=dict(device=devices[0],snapshot=snapshot,movementSent=False,illuminationOrLaserPortAccess=False,audit=str(stage.audit_path))
        (folder/'report.json').write_text(json.dumps(report,indent=2),encoding='utf-8');print(json.dumps(report,indent=2));print('Report:',folder/'report.json')
    finally:stage.close()


if __name__=='__main__':main()
