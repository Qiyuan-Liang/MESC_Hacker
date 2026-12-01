"""Incremental, metadata-only discovery. No subscriptions, pixels or native calls.

One bounded metadata pass runs each second, with current-session priority.
The GUI serializes all discovery with other readers and gives ready QC priority.
Inactive observations are evidence of completion, not a producer exclusion lock.
"""
from copy import deepcopy
import json
import re
from time import monotonic

from .femtoapi_transport import normalize_handle


def fingerprint(value):
    return json.dumps(value, sort_keys=True, allow_nan=False)


class CompletedDiscovery:
    interval_seconds = 0.0

    def __init__(self, catalog=(), clock=monotonic):
        self.clock = clock
        self.files = {}
        self.sessions = {}
        self.units = {}
        self.observations = {}
        self._plan = None
        self._pending_cursor = 0
        self._file_cursor = 0
        self._session_cursor = 0
        self._carry_request = None
        self._fast_plan = None
        self._fast_queried = set()
        self.current_session = None
        for entry in catalog:
            info = deepcopy(entry['metadata'])
            handle = normalize_handle(info['handle'], 1)
            self.files[handle] = info
            for session in self._handles(info.get('sessionHandles', []), 2):
                self.sessions[session] = None
            for session_info in entry.get('sessions', []):
                session = normalize_handle(session_info['handle'], 2)
                if session not in self.sessions or not session_info.get('uuid'):
                    raise ValueError('Invalid seeded session identity')
                self.sessions[session] = deepcopy(session_info)
            for record in entry['units']:
                unit = normalize_handle(record['handle'], 3)
                self.units[unit] = deepcopy(record['base'])
                # Baseline finished recordings are not newly completed jobs.
                self._observe(unit, record['base'], baseline=True)

    @staticmethod
    def _handles(values, rank):
        if not isinstance(values, list) or len(values) > 8192:
            raise ValueError('Unexpected or oversized discovery handle list')
        result = [normalize_handle(value if isinstance(value, (list, tuple)) else str(value), rank) for value in values]
        if len(result) != len(set(result)):
            raise ValueError('Duplicate discovery handles')
        return result

    def _observe(self, handle, base, baseline=False):
        if not isinstance(base, dict) or not base.get('uuid'):
            raise ValueError('Missing recording UUID during discovery')
        stamp = self.clock()
        signature = fingerprint(base)
        old = self.observations.get(handle)
        count = 0
        method = re.sub('[^a-z0-9]', '', str(base.get('methodType', '')).lower())
        temporal = method in ('6','8','line','chessboard','multiroilinescan','multiroichessboard','multiroichessboardscan')
        dimensions = base.get('logicalDimSizes')
        provisional = temporal and (not isinstance(dimensions, list) or not dimensions or
                                    type(dimensions[-1]) is not int or dimensions[-1] <= 1)
        if base.get('isBeingRecorded') is False and not provisional:
            count = 2 if baseline else 1
            if old and old[0] == signature:
                # Re-reading identical metadata must not restart the grace time.
                stamp = old[1]
                count = max(count, old[2])
        self.observations[handle] = (signature, stamp, min(2, count))

    def _requests(self):
        yield ('getFileList',)
        for file in list(self.files):
            yield ('getFileMetadata', file)
            for session in list(self.sessions):
                if session.split(',')[0] != file:
                    continue
                yield ('getSessionMetadata', session)
                info = self.sessions.get(session)
                if info is None:
                    continue
                for unit in self._handles(info.get('unitHandles', []), 3):
                    if self.observations.get(unit, (None, 0, 0))[2] < 1:
                        yield ('getUnitMetadata', unit, 'BaseUnitMetadata')

    def pending_handles(self):
        return [h for info in self.sessions.values() if info is not None
                for h in self._handles(info.get('unitHandles', []), 3)
                if self.observations.get(h, (None, 0, 0))[2] < 1]

    def defer(self, unit):
        self.observations.pop(unit.api_handle, None)

    def step(self, api, cancel=None, *, pending_only=False):
        from .reader import check_cancel
        check_cancel(cancel)
        if pending_only:
            handles = self.pending_handles()
            if not handles:return None
            request = ('getUnitMetadata', handles[self._pending_cursor % len(handles)], 'BaseUnitMetadata')
            self._pending_cursor += 1
        else:
            if self._plan is None:self._plan = self._requests()
            try:request = next(self._plan)
            except StopIteration:
                self._plan = self._requests()
                request = next(self._plan)
        value = api.query(*request)  # exactly one request; caller owns pacing
        check_cancel(cancel)
        self.accept(request, value)
        return self.catalog()

    def accept(self, request, value):
        """Validate and merge metadata without issuing any follow-up commands."""
        method = request[0]
        if method == 'getCurrentSession':
            self.current_session = None if value in ('', None) else normalize_handle(value, 2)
        elif method == 'getFileList':
            files = self._handles(value, 1)
            self.files = {h: self.files.get(h) for h in files}
            self.sessions = {h: v for h, v in self.sessions.items() if h.split(',')[0] in files}
            self.units = {h: v for h, v in self.units.items() if h.split(',')[0] in files}
        elif method == 'getFileMetadata':
            file = request[1]
            if not isinstance(value, dict) or not value.get('uuid') or normalize_handle(value.get('handle'), 1) != file:
                raise ValueError('Invalid file identity during discovery')
            old = self.files.get(file)
            if old and old.get('uuid') != value['uuid']:
                self.sessions = {h: v for h, v in self.sessions.items() if h.split(',')[0] != file}
                self.units = {h: v for h, v in self.units.items() if h.split(',')[0] != file}
                self.observations = {h: v for h, v in self.observations.items() if h.split(',')[0] != file}
            sessions = self._handles(value.get('sessionHandles', []), 2)
            if any(h.split(',')[0] != file for h in sessions):
                raise ValueError('Session belongs to a different discovery file')
            self.sessions = {h: v for h, v in self.sessions.items() if h.split(',')[0] != file or h in sessions}
            self.units = {h: v for h, v in self.units.items() if h.rsplit(',', 1)[0] in self.sessions}
            for session in sessions:
                self.sessions.setdefault(session, None)
            self.files[file] = deepcopy(value)
        elif method == 'getSessionMetadata':
            session = request[1]
            if not isinstance(value, dict) or not value.get('uuid') or normalize_handle(value.get('handle'), 2) != session:
                raise ValueError('Invalid session identity during discovery')
            units = self._handles(value.get('unitHandles', []), 3)
            if any(h.rsplit(',', 1)[0] != session for h in units):
                raise ValueError('Unit belongs to a different discovery session')
            old = self.sessions.get(session)
            replaced = old is not None and old.get('uuid') != value['uuid']
            removed = {h for h in self.units if h.rsplit(',', 1)[0] == session and (replaced or h not in units)}
            for handle in removed:
                self.units.pop(handle, None)
                self.observations.pop(handle, None)
            self.sessions[session] = deepcopy(value)
        else:
            handle = request[1]
            self._observe(handle, value)
            self.units[handle] = deepcopy(value)

    def _fast_requests(self):
        yield ('getFileList',)
        yield ('getCurrentSession',)
        current = self.current_session
        if current is not None and current.split(',')[0] not in self.files:current = None
        if current is None and self.sessions:current = list(self.sessions)[-1]
        current_file = current.split(',')[0] if current else next(iter(self.files), None)
        if current_file is not None:yield ('getFileMetadata', current_file)
        if current in self.sessions:
            yield ('getSessionMetadata', current)
            yield from self._pending_requests(current)
        other_files = [f for f in self.files if f != current_file]
        if other_files:
            file = other_files[self._file_cursor % len(other_files)];self._file_cursor += 1
            yield ('getFileMetadata', file)
        other_sessions = [s for s in self.sessions if s != current]
        if other_sessions:
            session = other_sessions[self._session_cursor % len(other_sessions)];self._session_cursor += 1
            yield ('getSessionMetadata', session)
            yield from self._pending_requests(session)
        for handle in self.pending_handles():
            yield ('getUnitMetadata', handle, 'BaseUnitMetadata')

    def _pending_requests(self, session):
        info = self.sessions.get(session)
        if info is not None:
            for handle in self._handles(info.get('unitHandles', []), 3):
                if self.observations.get(handle, (None,0,0))[2] < 1:
                    yield ('getUnitMetadata', handle, 'BaseUnitMetadata')

    def cycle(self, api, cancel=None, *, max_requests=32, budget_seconds=.75):
        """One bounded metadata pass, without sleeps between dependent queries.

        An unfinished pass resumes at its next UNSENT request on the next tick;
        successful requests are not repeated to reconstruct the same preamble.
        """
        from .reader import check_cancel
        if not 1 <= max_requests <= 64 or not 0 < budget_seconds <= 1:
            raise ValueError('Invalid discovery cycle budget')
        if self._fast_plan is None:
            self._fast_plan = self._fast_requests()
            self._fast_queried = set()
        started = self.clock();count = 0
        while True:
            check_cancel(cancel)
            if self._carry_request is None:
                try:self._carry_request = next(self._fast_plan)
                except StopIteration:
                    self._fast_plan = None
                    break
            request = self._carry_request
            if request in self._fast_queried:
                self._carry_request = None
                continue
            if count >= max_requests or (count and self.clock()-started >= budget_seconds):break
            self._carry_request = None
            tick = self.clock();count += 1
            value = api.query(*request)
            check_cancel(cancel)
            if self.clock()-tick > 1.0:
                raise TimeoutError('Automatic metadata reply took over one second; discovery stopped without retry.')
            self.accept(request, value)
            self._fast_queried.add(request)
        return self.catalog()

    def catalog(self):
        return [dict(metadata=deepcopy(info), sessions=[deepcopy(v) for h,v in self.sessions.items()
                if h.split(',')[0] == file and v is not None], units=[dict(handle=h, base=deepcopy(base))
                for h, base in self.units.items() if h.split(',')[0] == file])
                for file, info in self.files.items() if info is not None]

    def latest_unit_status(self):
        """Informational equivalent of the supplied current-session example.

        This reports the latest MESc unit, not native MES Live/device state.
        It never authorizes data reads or rewrites older recording flags.
        """
        session=self.current_session;info=self.sessions.get(session)
        if not info:return None
        handles=self._handles(info.get('unitHandles',[]),3)
        if not handles:return None
        handle=handles[-1];base=self.units.get(handle)
        if not base or not base.get('uuid'):return None
        state=base.get('isBeingRecorded')
        return dict(handle=handle,uuid=base['uuid'],isBeingRecorded=state,
            status='recording' if state is True else 'finished' if state is False else 'unknown',
            source='latest MESc unit metadata; not native microscope state')

    def ready(self, unit):
        handle = unit.api_handle
        base = self.units.get(handle)
        observed = self.observations.get(handle)
        if not base or not observed or observed[2] < 1 or base.get('uuid') != unit.api_unit_uuid:
            return False
        if observed[2] < 2 and self.clock() - observed[1] < self.interval_seconds:
            return False
        if base.get('isBeingRecorded') is not False:
            return False
        # Completion is a property of this exact target. Historical unfinished
        # entries or unrelated sessions cannot veto an inactive recording.
        file=self.files.get(handle.split(',')[0]);session=self.sessions.get(handle.rsplit(',',1)[0])
        return bool(file and file.get('uuid') and session and session.get('uuid') and
                    handle in self._handles(session.get('unitHandles',[]),3))

    def validate_session(self, api, unit):
        """One last topology check before bulk data; no subscription or retry."""
        if not self.ready(unit):
            return False
        session = unit.api_handle.rsplit(',', 1)[0]
        current = api.query('getSessionMetadata', session)
        previous = self.sessions.get(session)
        if (not isinstance(current,dict) or current.get('uuid')!=previous.get('uuid') or
                normalize_handle(current.get('handle'),2)!=session or
                unit.api_handle not in self._handles(current.get('unitHandles',[]),3)):
            self._plan = None
            self._fast_plan = None
            self._carry_request = None
            return False
        # Session modification time or sibling additions do not change this
        # target's provenance. Fresh unit/file/scientific proofs still bracket
        # the binary read; no active target is admitted by this topology check.
        self.accept(('getSessionMetadata',session),current)
        return True
