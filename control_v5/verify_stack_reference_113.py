"""Read-only acceptance of selected slices from the two completed mock stacks.
Mandatory: Do not modify ANY existing MES program, code, or installation file.
No microscope connection, movement, acquisition or native recording file handle.
"""
import json,sys
from pathlib import Path
import numpy as np
root=Path(__file__).resolve().parents[1];sys.path[:0]=[str(root/'mesc_hacker_femtoapi/src'),str(root)]
from mesc_reader_app.match_reference import fetch_reference
evidence=[]
for name in ('native_stack_113_objective_19ed7aefb5c245d08d6eb4f2603ff88b','native_stack_113_ao_b464c8bc52d44d349d47ddcce5fe95fa'):
    report=json.loads((root/'control_v5/runtime'/name/'result.json').read_text());capture=report['captures'][0]
    folder=Path(capture['exportDirectory']);manifest=json.loads((folder/'manifest.json').read_text())
    reference=fetch_reference(capture['sourceUnit'],expected={capture['sourceUnit']:dict(unitUuid=manifest['sourceUnitUuid'])},plane_index0=1)
    expected=np.stack([np.load(folder/c['file'],allow_pickle=False)[1] for c in manifest['channels']])
    assert np.array_equal(reference['pixels'],expected)
    record=dict(sourceUnit=capture['sourceUnit'],selection=reference['identity']['selection'],pixelShape=list(reference['pixels'].shape),pixelsMatchExactExportPlane=True)
    evidence.append(record);print(json.dumps(record),flush=True)
(root/'control_v5/runtime/release_113/selected_plane_acceptance.json').write_text(json.dumps(evidence,indent=2),encoding='utf-8')
