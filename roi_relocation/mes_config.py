"""Configuration-only adapter to the existing MES session. No acquisition API.
Mandatory: Do not modify ANY existing MES program, code, or installation file.
No task creation/copy/delete, axis command, serial/laser access or mode switch.
"""
import json,subprocess,time,uuid
from pathlib import Path
from control_v5.controller import MesController,POWERSHELL,ROOT as CONTROL_ROOT
DISPATCHER='mes_roi_config_v2.m'


class MesPatternConfig:
    dispatcher=DISPATCHER
    def __init__(self):
        self.owner=MesController();self.token='';self.unknown=False;self.loaded=False;self.last_reply=None
        self.folder=CONTROL_ROOT/'runtime'/('roi_config_'+uuid.uuid4().hex)
    def call(self,action,parameters=None):
        if self.unknown:raise RuntimeError('Unknown native configuration outcome; no retry or automatic restoration')
        self.owner._claim();folder=self.folder/uuid.uuid4().hex;folder.mkdir(parents=True)
        q=dict(id=folder.name,createdAt=time.time(),token=self.token,action=action,parameters=parameters or {})
        (folder/'request.json').write_text(json.dumps(q,allow_nan=False),encoding='utf-8')
        def quote(p):return str(p).replace("'","''")
        name='mesroi_'+q['id'];entry=folder/(name+'.m')
        entry.write_text(f"function {name}()\n% Mandatory: Do not modify ANY existing MES program, code, or installation file.\n"+
            f"mesRoiRequestFile = '{quote(folder/'request.json')}';\nrun('{quote(CONTROL_ROOT/self.dispatcher)}');\nend\n",encoding='utf-8')
        try:
            p=subprocess.run([str(POWERSHELL),'-NoProfile','-File',str(CONTROL_ROOT/'automation_call.ps1'),'-Script',str(entry)],
                capture_output=True,text=True,encoding='utf-8',errors='replace',timeout=30,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
            (folder/'console.txt').write_text(p.stdout+'\n'+p.stderr,encoding='utf-8')
            r=json.loads((folder/'reply.json').read_text(encoding='utf-8'))
            if r.get('id')!=q['id']:raise ValueError('Reply identity mismatch')
        except Exception as exc:
            self.unknown=True;raise RuntimeError('No verified MES reply; no operation will be resent') from exc
        self.last_reply=r;self.unknown=bool(r.get('uncertain'))
        if not r.get('ok'):raise RuntimeError(r.get('error','MES rejected the configuration'))
        if 'token' in r:self.token=r['token']
        if action=='load_line':self.loaded=True
        elif action=='restore':self.loaded=False
        return r
    def inspect(self):return self.call('inspect')
    def load(self,pattern,slot=1):return self.call('load_line',dict(slot=slot,pattern=pattern))
    def restore(self):return self.call('restore',dict(slot=1))
    def close(self):
        if self.unknown:return False
        if self.loaded:raise RuntimeError('Restore the verified loaded pattern before closing')
        if self.token:self.call('close');self.token=''
        self.owner.close();return True


class MesPlacementReader(MesPatternConfig):
    """GUI-independent MES cache/viewport reader; has no native write operation."""
    dispatcher='mes_roi_placement_read.m'
    def call(self,action,parameters=None):
        if action!='inspect':raise RuntimeError('Read-only placement reader')
        return super().call(action,parameters)
    def close(self):
        self.owner.close();self.token='';return True


class MesMatchedRoiConfig(MesPatternConfig):
    """Single-purpose Pattern 2 geometry writer for a verified Match FOV."""
    dispatcher = 'load_matched_rois_1137.m'
    destination_slot = 2

    def reconcile_pending(self):
        runtime = (CONTROL_ROOT / 'runtime').resolve()
        marker = runtime / 'MATCHED_ROI_WRITE_PENDING.json'
        self.owner._claim()
        try:
            pending = json.loads(marker.read_text(encoding='utf-8'))
            audit = Path(pending['auditDirectory']).resolve()
            if audit.parent != runtime or not audit.name.startswith('roi_config_'):
                raise ValueError('Invalid ROI audit location.')
            attempts = list(audit.glob('*/request.json'))
            if len(attempts) != 1:
                raise RuntimeError('The previous ROI write needs reconciliation. Its request is not unique.')
            folder = attempts[0].parent

            def record(name):
                return json.loads((folder / f'{name}.json').read_text(encoding='utf-8'))

            try:
                request, reply = record('request'), record('reply')
                before, written = record('before'), record('written_library')
            except (OSError, ValueError) as exc:
                raise RuntimeError('The previous ROI write needs reconciliation. Its native readback is incomplete.') from exc
            match = request['parameters']['match']
            if (request['id'] != folder.name or reply['id'] != request['id']
                    or request['action'] != 'load' or match['id'] != pending['matchId']
                    or reply.get('attempted') is not True or reply.get('uncertain') is not True):
                raise RuntimeError('The previous ROI write needs reconciliation. Its records do not identify one completed attempt.')
            response = self.call('reconcile', dict(match=match, beforeProtocol=before['protocol'],
                                 beforeLibrary=before['collection'], writtenLibrary=written,
                                 beforeAlignment=before['alignmentEnabled'],slot=request['parameters'].get('slot',2)))
            verified_states = {'previous_write_verified', 'baseline_verified',
                               'previous_profile_verified_geometry_edited'}
            if (response.get('attempted') is not False or response.get('protocolVerified') is not True
                    or response.get('state') not in verified_states):
                raise RuntimeError('The previous ROI write needs reconciliation. MES did not verify either saved state.')
            receipt = folder / 'read_only_reconciliation.json'
            with receipt.open('x', encoding='utf-8') as out:
                json.dump(dict(response, auditDirectory=str(self.folder)), out, indent=2)
            marker.rename(folder / 'resolved_pending_marker.json')
            return response
        finally:
            self.owner.close()

    def apply(self, proposal, *, validate_only=False):
        match = proposal['matchRecord']
        if not (match.get('finalFocus') or {}).get('matlabPid'):
            raise ValueError('Match FOV did not record the MES session.')
        self.owner._claim()
        marker = CONTROL_ROOT / 'runtime' / 'MATCHED_ROI_WRITE_PENDING.json'
        try:
            if marker.exists():
                if validate_only:
                    raise RuntimeError('A previous ROI write needs reconciliation. See ' + str(marker))
                response = self.reconcile_pending()
                return dict(response, reconciledPrevious=True)
            if not validate_only:
                with marker.open('x', encoding='utf-8') as out:
                    json.dump(dict(matchId=match['id'], auditDirectory=str(self.folder),
                                   stagePoseVerifiedAtLoad=False), out)
            action = 'validate' if validate_only else 'load'
            self.last_reply = None
            try:
                reply = self.call(action, dict(match=match, source=proposal['originalPattern'],
                                               target=proposal['translatedPattern']))
            except Exception as exc:
                if not validate_only and not self.unknown and (
                        self.last_reply is None or self.last_reply.get('attempted') is False):
                    marker.unlink(missing_ok=True)
                elif not validate_only and (self.unknown or self.last_reply):
                    raise RuntimeError(f'ROI write needs reconciliation. Audit: {self.folder}. {exc}') from exc
                raise
            if not validate_only:
                if (reply.get('attempted') is not True or reply.get('libraryVerified') is not True
                        or reply.get('keptLoaded') is not True or reply.get('visiblePattern') != self.destination_slot
                        or reply.get('uncertain') is not False):
                    raise RuntimeError(f'ROI write needs reconciliation. Audit: {self.folder}. Incomplete load receipt.')
                marker.unlink()
            return reply
        finally:
            self.owner.close()


class MesCellMapRoiConfig(MesMatchedRoiConfig):
    """Same audited transaction, pinned to the operator's selected slot."""
    dispatcher = 'load_cell_map_rois_1217.m'
    def __init__(self, slot=2):
        if type(slot) is not int or not 2<=slot<=16:raise ValueError('Select Pattern 2 through Pattern 16.')
        super().__init__();self.destination_slot=slot
    def call(self, action, parameters=None):
        parameters=dict(parameters or {});parameters.setdefault('slot',self.destination_slot)
        return super().call(action,parameters)
    def inspect_templates(self):
        try:return self.call('inspect')
        finally:self.owner.close()
