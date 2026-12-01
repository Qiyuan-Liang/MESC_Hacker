"""Read-only commissioning call for GUI-independent placement.
Mandatory: Do not modify ANY existing MES program, code, or installation file.
"""
import sys,json
from pathlib import Path
root=Path(__file__).resolve().parents[1];sys.path[:0]=[str(root),str(root/'mesc_hacker_femtoapi/src')]
from roi_relocation.mes_config import MesPlacementReader
if __name__=='__main__':
    r=MesPlacementReader()
    try:print(json.dumps(r.inspect(),indent=2));print('Audit:',r.folder)
    finally:r.close()
