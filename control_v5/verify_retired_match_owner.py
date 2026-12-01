"""Reconcile the project interlock after the operator restarts MES.
Mandatory: Do not modify ANY existing MES program, code, or installation file.
Neither starts MATLAB nor clears native or project task objects inside MATLAB.
"""
import json
import subprocess
import time
import uuid

from control_v5.controller import NATIVE_START_INTERLOCK, POWERSHELL, ROOT


def verify_replacement(old_pid, *, root=ROOT, powershell=POWERSHELL):
    if type(old_pid) not in (int, float) or not 0 < old_pid <= 0xffffffff or int(old_pid) != old_pid:
        raise ValueError('Original MATLAB process identity is missing.')
    folder = root / 'runtime' / ('match_owner_retirement_' + uuid.uuid4().hex)
    folder.mkdir()
    script = folder / 'read_state.m'
    script.write_text("""% Mandatory: Do not modify ANY existing MES program, code, or installation file.
read_match_retirement();
function read_match_retirement()
    if Singleton.exists('Task_SM')
        sm=Singleton.getInstance('Task_SM');
        disp(jsonencode(struct('matlabPid',feature('getpid'),'state',char(sm.state))));
    else
        disp(jsonencode(struct('matlabPid',feature('getpid'),'state','no existing MES')));
    end
end
""", encoding='utf-8')
    result = subprocess.run([str(powershell), '-NoProfile', '-File', str(root / 'automation_call.ps1'),
                             '-Script', str(script)], capture_output=True, text=True, timeout=15, check=True)
    (folder / 'native_state.txt').write_text(result.stdout + result.stderr, encoding='utf-8')
    rows = [line for line in result.stdout.splitlines() if line.strip().startswith('{')]
    if len(rows) != 1:
        raise RuntimeError('No unambiguous passive native status.')
    now = json.loads(rows[0])
    pid = now.get('matlabPid')
    if type(pid) not in (int, float) or not 0 < pid <= 0xffffffff or int(pid) != pid or pid == old_pid:
        raise RuntimeError('The previous MATLAB session is still running or the new process is ambiguous.')
    if now.get('state') != 'Stopped':
        raise RuntimeError(f"The replacement MES must be ready and Stopped. Current state: {now.get('state', 'unknown')}.")
    return dict(newMatlabPid=int(pid), newMesState=now['state'],
                resolutionEvidence=str(folder / 'native_state.txt'))


def verify_retirement(marker=NATIVE_START_INTERLOCK, *, root=ROOT, powershell=POWERSHELL):
    original = marker.read_bytes()
    incident = json.loads(original)
    if incident.get('resolved') or incident.get('requiresNativeSessionRetirement') is not True:
        raise RuntimeError('No Match FOV incident awaiting retirement is recorded.')
    proof = verify_replacement(incident['matlabPid'], root=root, powershell=powershell)
    if marker.read_bytes() != original:
        raise RuntimeError('The interlock changed during verification.')
    report = dict(incident, resolved=True, retirementVerifiedAt=time.time(),
                  resolution='Previous MATLAB process retired and replacement MES verified Stopped.',
                  **proof)
    candidate = marker.with_name('retirement_' + uuid.uuid4().hex + '.json')
    candidate.write_text(json.dumps(report, indent=2), encoding='utf-8')
    candidate.replace(marker)
    return report


def main():
    print(json.dumps(verify_retirement(), indent=2))


if __name__ == '__main__':
    main()
