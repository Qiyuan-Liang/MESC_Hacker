"""Read-only timing comparison, requiring current operator approval.

Mandatory: Do not modify ANY existing MES program, code, or installation file.
Pins the reserved COM12 controller. No motion, settings setter or other port probe.
"""
import json
from pathlib import Path
import statistics
import time
import uuid

from controller import Controller


def main():
    controller=Controller()
    output=Path(__file__).resolve().parent/'runtime'/('readout_benchmark_'+uuid.uuid4().hex+'.json')
    report=dict(motionCommandsSent=False,readings=[])
    try:
        devices=[d for d in controller.devices() if d['serial']=='TP03852161-698754' and d['port']=='COM12']
        if len(devices)!=1:raise RuntimeError('Expected COM12 MCM301 identity absent/ambiguous')
        before=controller.connect(devices[0]);report['before']=before
        for _ in range(3):
            row={}
            for name,query in [('full',controller.snapshot),('pose',controller.pose_snapshot)]:
                start=time.perf_counter();state=query();row[name+'Seconds']=time.perf_counter()-start
                if any(state[i]['encoder']!=before[i]['encoder'] or state[i]['model']!=before[i]['model'] or
                       state[i]['pnp'] or state[i]['enabled']!=1 or state[i]['status']&0x2FF for i in (1,2)):
                    raise RuntimeError('Stage pose/health changed during read-only benchmark')
            report['readings'].append(row)
        report['after']=controller.snapshot()
        report['medianSeconds']={name:statistics.median(r[name+'Seconds'] for r in report['readings']) for name in ('full','pose')}
        report['status']='passed'
    except Exception as exc:
        report.update(status='stopped_error_no_retry',error=str(exc));raise
    finally:
        controller.close();report['stageReleased']=controller.h<0
        output.write_text(json.dumps(report,indent=2),encoding='utf-8');print(output,flush=True)
    print(json.dumps(report['medianSeconds']),flush=True)


if __name__=='__main__':main()
