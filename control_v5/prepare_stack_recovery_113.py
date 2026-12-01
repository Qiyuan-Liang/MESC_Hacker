"""Prepare bounded recovery for an exactly Finished native stack, offline only.
Mandatory: Do not modify ANY existing MES program, code, or installation file.
"""
from pathlib import Path
import hashlib,json
root=Path(__file__).resolve().parent;folder=root/'runtime/release_113'
original=(root/'mes_live_match_dispatch.m').read_bytes();text=original.decode('utf-8').replace('\r\n','\n')
text=text.replace("~strcmp(q.kind,'acquisition')||~strcmp(q.command,'capture')||", "~strcmp(q.kind,'acquisition')||~ismember(q.command,{'capture','start_stack'})||")
old="""        if ~strcmp(r.id,q.id)||~r.finished||~isempty(r.error)||isempty(r.imageFile)||~isfile(r.imageFile)|| ...
                ~isequal(stored(actual,'stopReason'),Kpm2StopReasons.Finished)"""
new="""        identified=false;
        if strcmp(q.command,'capture'),identified=~isempty(r.imageFile)&&isfile(r.imageFile);
        else,identified=~isempty(r.unitHandle)&&isequal(r.unitHandle(:),stored(actual,'mUnitHandle')(:));end
        if ~strcmp(r.id,q.id)||~r.finished||~isempty(r.error)||~identified|| ...
                ~isequal(stored(actual,'stopReason'),Kpm2StopReasons.Finished)"""
# MATLAB R2020b cannot index a function result directly: keep an explicit local.
new=new.replace("identified=~isempty(r.unitHandle)&&isequal(r.unitHandle(:),stored(actual,'mUnitHandle')(:));", "actualUnit=stored(actual,'mUnitHandle');identified=~isempty(r.unitHandle)&&isequal(r.unitHandle(:),actualUnit(:));")
assert old in text;text=text.replace(old,new)
old="""            if abs(other)>.051||s.sumUm<q.startSumZUm-.051||s.sumUm>last+.051
                S.uncertain=true;error('MESLIVE:StackResponse','Native stack axis response needs reconciliation; no return.');
            end"""
new="""            if abs(other)>.051
                recoverable=S.approval.maximumExternalRestarts>0&&result.finished&&isempty(result.error)&&~isempty(result.unitHandle)&& ...
                    (~isfield(p,'stopAttempted')||~p.stopAttempted);
                if recoverable
                    S.pending.externalFocusChangeObserved=true;S.pending.nativeCaptureFinished=true;S.uncertain=true;return;
                end
                S.uncertain=true;error('MESLIVE:StackResponse','Inactive axis changed; no return.');
            end
            if s.sumUm<q.startSumZUm-.051||s.sumUm>last+.051
                S.uncertain=true;error('MESLIVE:StackResponse','Native stack axis response needs reconciliation; no return.');
            end"""
assert old in text;text=text.replace(old,new)
(folder/'mes_live_match_dispatch.m').write_text(text,encoding='utf-8')
(folder/'expected_source.json').write_text(json.dumps(dict(sha256=hashlib.sha256(original).hexdigest())))
print('Prepared inactive finished-stack recovery candidate; no hardware/source mutation.')
