"""Publish only an inactive project bridge under the local controller lease.
Mandatory: Do not modify ANY existing MES program, code, or installation file.
No MATLAB or hardware connection. Refuse a busy or changed project owner.
"""
import hashlib,json,msvcrt
from pathlib import Path
root=Path(__file__).resolve().parent;folder=root/'runtime/release_113'
lease=(root/'runtime/controller.lock').open('r+b');lease.seek(0)
try:msvcrt.locking(lease.fileno(),msvcrt.LK_NBLCK,1)
except OSError:
    lease.close();raise SystemExit('Busy project owner: bridge NOT published. Finish/disconnect the existing run first.')
try:
    target=root/'mes_live_match_dispatch.m';before=target.read_bytes()
    assert hashlib.sha256(before).hexdigest()==json.loads((folder/'expected_source.json').read_text())['sha256'],'Project source changed; publication refused'
    backup=folder/('before_'+hashlib.sha256(before).hexdigest()[:12]+'.txt')
    with backup.open('xb') as f:f.write(before)
    after=(folder/'mes_live_match_dispatch.m').read_bytes();target.write_bytes(after)
    (folder/('publication_'+hashlib.sha256(after).hexdigest()[:12]+'.json')).write_text(json.dumps(dict(leaseHeld=True,beforeSHA256=hashlib.sha256(before).hexdigest(),afterSHA256=hashlib.sha256(after).hexdigest(),hardwareCommandsSent=False),indent=2))
    print('Published project bridge with controller lease held. No hardware commands sent.')
finally:
    lease.seek(0);msvcrt.locking(lease.fileno(),msvcrt.LK_UNLCK,1);lease.close()
