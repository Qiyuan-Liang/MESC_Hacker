% MANDATORY: Do not modify ANY existing MES program, code, or installation file.
% Project-owned foreground request runner; no timer is created or restarted.
% Native runtime step selection and objective callbacks only. No vendor edits,
% AO commands, arbitrary targets, homing, automatic retries or return movements.
% Run in the EXISTING MES MATLAB session. The Command Window remains busy;
% native GUI events are serviced by pause/drawnow. GUI Disconnect or Ctrl+C exits.

mesz_jog_directory = '__SESSION_DIRECTORY__';
mesz_jog_run(mesz_jog_directory);

function mesz_jog_run(directory)
    config = mesz_jog_read_json(fullfile(directory, 'session.json'));
    existing = timerfindall('Tag', 'mesz_objective_control');
    for index = 1:numel(existing)
        if strcmp(get(existing(index), 'Running'), 'on')
            error('MESZ:ControllerExists', 'Stop the previous project controller first.');
        end
    end
    if isfile(fullfile(directory, 'session_started.json'))
        error('MESZ:NoRestart', 'Do not restart an existing jog session. Review its results first.');
    end
    % A held OS file lock prevents another project runner using a different
    % session folder in this MATLAB process or another process on this PC.
    lockFile = java.io.RandomAccessFile(fullfile(fileparts(directory), 'objective_jog_runner.lock'), 'rw');
    channel = lockFile.getChannel();
    try
        lock = channel.tryLock();
    catch failure
        channel.close(); lockFile.close();
        error('MESZ:ControllerExists', 'Cannot obtain project runner lock: %s', failure.message);
    end
    if isempty(lock)
        channel.close(); lockFile.close();
        error('MESZ:ControllerExists', 'Another project objective runner is active.');
    end
    state = [];
    finishGuard = onCleanup(@() mesz_jog_finish(directory, config.session, lock, channel, lockFile));
    initial = mesz_jog_inspect();
    readOnly = isfield(config, 'readOnly') && isequal(config.readOnly, true);
    state = struct('directory', directory, 'session', config.session, 'token', config.token, ...
        'lastSequence', 0, 'started', mesz_jog_now(), 'lastActivity', mesz_jog_now(), 'armId', '', 'armExpires', 0, ...
        'armedSnapshot', [], 'terminal', false, 'busy', false, 'faulted', false, ...
        'originUm', initial.summary.objectiveUm, 'travelUm', 5000, 'moves', 0, ...
        'readOnly', readOnly, 'exitReason', 'runner interrupted or exited');
    mesz_jog_write(fullfile(directory, 'session_started.json'), struct( ...
        'originUm', state.originUm, 'travelUm', 5000, 'hardwareCommandsSent', false, ...
        'transport', 'foreground', 'readOnly', readOnly));
    fprintf('Objective foreground runner started DISARMED. No polling timer is used.\n');
    fprintf('Command Window stays busy. Use Python Disconnect or Ctrl+C to exit; idle expiry is 10 minutes.\n');
    fprintf('Session envelope: +/-5000 um from %.3f um, within native GUI bounds.\n', state.originUm);
    while ~state.terminal
        state = mesz_jog_tick(state);
        if ~state.terminal
            pause(0.2);
            drawnow;
        end
    end
    mesz_jog_write(fullfile(directory, 'runner_exit.json'), struct('session', state.session, ...
        'reason', state.exitReason, 'faulted', state.faulted, 'moves', state.moves));
    clear finishGuard;
    fprintf('Project objective runner stopped; no automatic restart or return move.\n');
end

function mesz_jog_finish(directory, session, lock, channel, lockFile)
    % Constant cleanup arguments avoid a nested-function shared-workspace cycle.
    % An interrupted dispatch is never represented as a verified completed move.
    try
        reason = 'runner interrupted or exited; inspect saved request/result before retrying';
        faulted = true;
        moves = 0;
        exitFile = fullfile(directory, 'runner_exit.json');
        if isfile(exitFile)
            final = mesz_jog_read_json(exitFile);
            if strcmp(final.session, session)
                reason = final.reason; faulted = final.faulted; moves = final.moves;
            end
        end
        mesz_jog_write(fullfile(directory, 'heartbeat.json'), struct('session', session, ...
            'timestamp', mesz_jog_now(), 'protocol', 3, 'state', 'stopped', 'armId', '', ...
            'faulted', faulted, 'moves', moves, 'reason', reason, 'transport', 'foreground'));
    catch
    end
    try, lock.release(); catch, end
    try, channel.close(); catch, end
    try, lockFile.close(); catch, end
end

function state = mesz_jog_tick(state)
    try
        if state.terminal, return; end
        if state.busy, return; end
        nowSeconds = mesz_jog_now();
        if nowSeconds - state.lastActivity > 600
            state.terminal = true; state.exitReason = '10-minute command inactivity timeout'; return;
        end
        snapshot = [];
        inspectionError = '';
        try, snapshot = mesz_jog_inspect(); catch failure, inspectionError = failure.message; end
        if nowSeconds > state.armExpires || isempty(snapshot) || ...
                (~isempty(state.armId) && ~mesz_jog_same(snapshot, state.armedSnapshot))
            state = mesz_jog_disarmed(state);
        end
        heartbeat = struct('session', state.session, 'timestamp', nowSeconds, 'protocol', 3, ...
            'state', 'ready', 'transport', 'foreground', 'armId', state.armId, 'armExpires', state.armExpires, ...
            'processedSequence', state.lastSequence, ...
            'faulted', state.faulted, 'moves', state.moves, 'originUm', state.originUm, ...
            'travelUm', state.travelUm, 'inspectionError', inspectionError, 'display', struct());
        if ~isempty(snapshot), heartbeat.display = snapshot.summary; end
        mesz_jog_write(fullfile(state.directory, 'heartbeat.json'), heartbeat);
        files = dir(fullfile(state.directory, 'request_*.json'));
        if isempty(files), return; end
        names = sort({files.name});
        requestFile = '';
        for fileIndex = 1:numel(names)
            candidate = names{fileIndex};
            if ~isempty(regexp(candidate, '^request_[0-9]{20}_[0-9a-f]{32}\.json$', 'once')) && ...
                    str2double(candidate(9:28)) > state.lastSequence
                requestFile = fullfile(state.directory, candidate);
                break;
            end
        end
        if isempty(requestFile), return; end
        request = mesz_jog_read_json(requestFile);
        required = {'protocol'; 'session'; 'token'; 'id'; 'sequence'; 'command'; 'parameters'; 'created_at'; 'expires_at'};
        if ~isstruct(request) || ~isscalar(request) || ~isequal(sort(fieldnames(request)), sort(required)), return; end
        if ~ischar(request.session) || ~strcmp(request.session, state.session) || ...
                ~ischar(request.token) || ~strcmp(request.token, state.token) || ...
                ~ischar(request.id) || isempty(regexp(request.id, '^[0-9a-f]{32}$', 'once')) || ...
                ~mesz_jog_number(request.protocol) || request.protocol ~= 3 || ...
                ~mesz_jog_number(request.sequence) || request.sequence ~= floor(request.sequence) || ...
                request.sequence <= state.lastSequence, return; end
        state.lastSequence = request.sequence;
        state.busy = true;
        reply = struct('session', state.session, 'id', request.id, 'sequence', request.sequence, ...
            'command', request.command, 'ok', false, 'message', '', 'report', struct());
        try
            if ~ischar(request.command) || ~isstruct(request.parameters) || ~isscalar(request.parameters) || ...
                    ~mesz_jog_number(request.created_at) || ~mesz_jog_number(request.expires_at) || ...
                    request.created_at > nowSeconds + 1 || request.expires_at < nowSeconds || ...
                    request.expires_at < request.created_at || request.expires_at-request.created_at > 16
                error('MESZ:Request', 'Invalid or expired request.');
            end
            if state.readOnly && ~any(strcmp(request.command, {'probe', 'disarm', 'shutdown'}))
                error('MESZ:ReadOnly', 'This no-motion test session only accepts probe/disarm/shutdown.');
            end
            state.lastActivity = nowSeconds;
            if any(strcmp(request.command, {'probe', 'disarm', 'shutdown'}))
                mesz_jog_fields(request.parameters, {});
                state = mesz_jog_disarmed(state);
                if strcmp(request.command, 'probe')
                    if isempty(snapshot), error('MESZ:Unavailable', '%s', inspectionError); end
                    reply.report = snapshot.summary;
                end
                reply.ok = true;
                reply.message = 'Disarmed. Readback is the native display, not encoder feedback.';
            elseif strcmp(request.command, 'rebase')
                mesz_jog_fields(request.parameters, {'objectiveUm', 'fastZUm', 'stepUm'});
                state = mesz_jog_disarmed(state);
                if state.faulted, error('MESZ:Fault', 'Cannot adopt a new origin in a faulted session.'); end
                fresh = mesz_jog_inspect();
                names = {'objectiveUm', 'fastZUm', 'stepUm'};
                for index = 1:numel(names)
                    name = names{index};
                    if ~mesz_jog_number(request.parameters.(name)) || ...
                            abs(request.parameters.(name)-fresh.summary.(name)) > 1e-6
                        error('MESZ:Changed', 'Display changed while confirming the new software travel origin.');
                    end
                end
                record = struct('oldOriginUm', state.originUm, 'newOriginUm', fresh.summary.objectiveUm, ...
                    'travelUm', state.travelUm, 'hardwareCommandsSent', false);
                mesz_jog_write(fullfile(state.directory, ['origin_' request.id '.json']), record);
                state.originUm = fresh.summary.objectiveUm;
                reply.ok = true;
                reply.report = record;
                reply.message = 'Software travel window adopted here. MES zero was not changed; no move sent. Jogging disabled.';
            elseif strcmp(request.command, 'arm')
                mesz_jog_fields(request.parameters, {'objectiveUm', 'fastZUm', 'stepUm'});
                if state.faulted || isempty(snapshot), error('MESZ:Arm', 'Faulted or unavailable.'); end
                fields = {'objectiveUm', 'fastZUm', 'stepUm'};
                for index = 1:numel(fields)
                    name = fields{index};
                    if ~mesz_jog_number(request.parameters.(name)) || ...
                            abs(request.parameters.(name)-snapshot.summary.(name)) > 1e-6
                        error('MESZ:Changed', 'Display changed; refresh before enabling jogging.');
                    end
                end
                mesz_jog_check_envelope(state, snapshot.summary, 0);
                state.armId = request.id;
                state.armExpires = nowSeconds + 120;
                state.armedSnapshot = snapshot;
                reply.ok = true;
                reply.message = 'Jogging enabled for 120 seconds; one callback per deliberate click.';
            elseif strcmp(request.command, 'set_step')
                mesz_jog_fields(request.parameters, {'stepUm'});
                state = mesz_jog_disarmed(state);
                if state.faulted || isempty(snapshot), error('MESZ:Step', 'Faulted or unavailable.'); end
                step = request.parameters.stepUm;
                if ~mesz_jog_number(step) || ~any(step == [0.1 0.5 1 5 10 15 20 50])
                    error('MESZ:Step', 'Unsupported native step size.');
                end
                popup = mesz_jog_control(snapshot.panel, 'popupZStep');
                callback = get(popup, 'Callback');
                mesz_jog_validate_callback(callback, '@(src,ev)obj.popupZStep_Callback(src)');
                labels = get(popup, 'String');
                if ischar(labels), labels = cellstr(labels); end
                values = cellfun(@(label) str2double(regexp(label, '\d+(?:\.\d+)?', 'match', 'once')), labels);
                selected = find(abs(values-step) < 1e-8);
                if numel(selected) ~= 1, error('MESZ:Step', 'Native step selector is ambiguous.'); end
                % Changing this runtime selector is explicitly requested by the user.
                % Persist a barrier first; an error after this point faults the session.
                state.faulted = true;
                        mesz_jog_write(fullfile(state.directory, ['step_' request.id '.json']), struct('status', 'outcome_unknown', 'stepUm', step));
                beforeApply = mesz_jog_inspect();
                if ~mesz_jog_same(beforeApply, snapshot), error('MESZ:Changed', 'Native state changed before step application.'); end
                set(popup, 'Value', selected);
                feval(callback, popup, []);
                fresh = mesz_jog_inspect();
                if abs(fresh.summary.stepUm-step) > 1e-8 || ...
                        abs(fresh.summary.objectiveUm-snapshot.summary.objectiveUm) > 0.05 || ...
                        abs(fresh.summary.fastZUm-snapshot.summary.fastZUm) > 0.05
                    error('MESZ:Step', 'Unexpected display response to native step selection.');
                end
                state.faulted = false;
                reply.ok = true;
                reply.report = fresh.summary;
                reply.message = 'Native runtime step selected. Re-enable jogging to move.';
                mesz_jog_write(fullfile(state.directory, ['step_' request.id '_result.json']), struct('status', 'verified_display', 'stepUm', step));
            elseif strcmp(request.command, 'move_once')
                mesz_jog_fields(request.parameters, {'armId', 'direction'});
                if state.faulted || isempty(state.armId) || nowSeconds > state.armExpires || ...
                        ~ischar(request.parameters.armId) || ~strcmp(request.parameters.armId, state.armId) || ...
                        ~ischar(request.parameters.direction) || ~any(strcmp(request.parameters.direction, {'up', 'down'})) || ...
                        request.expires_at-request.created_at > 5.1 || ~mesz_jog_same(snapshot, state.armedSnapshot)
                    error('MESZ:Move', 'Jogging disabled, expired, faulted, or state changed.');
                end
                current = mesz_jog_inspect();
                if ~mesz_jog_same(current, state.armedSnapshot), error('MESZ:Changed', 'Native state changed.'); end
                direction = request.parameters.direction;
                signValue = 1;
                if strcmp(direction, 'down'), signValue = -1; end
                deltaExpected = signValue*current.summary.stepUm;
                mesz_jog_check_envelope(state, current.summary, deltaExpected);
                selectedControl = mesz_jog_inspect(direction);
                if ~isequal(selectedControl.summary, current.summary), error('MESZ:Changed', 'Native state changed.'); end
                marker = fullfile(state.directory, ['move_' request.id '.json']);
                if isfile(marker), error('MESZ:Replay', 'This move was already attempted.'); end
                trial = struct('attempted', true, 'direction', direction, 'before', current.summary, ...
                    'after', struct(), 'status', 'outcome_unknown', 'physicalMotionVerified', false);
                state.faulted = true; % Only a verified successful display response clears this.
                        mesz_jog_write(marker, trial);
                beforeDispatch = mesz_jog_inspect();
                if ~mesz_jog_same(beforeDispatch, current), error('MESZ:Changed', 'Native state changed before dispatch. No callback sent.'); end
                feval(selectedControl.callback, selectedControl.button, []);
                started = tic;
                while toc(started) < 2
                    pause(0.1); drawnow;
                    observed = mesz_jog_inspect();
                    trial.after = observed.summary;
                    delta = observed.summary.objectiveUm-current.summary.objectiveUm;
                    if abs(observed.summary.fastZUm-current.summary.fastZUm) > 0.05 || ...
                            abs(delta) > abs(deltaExpected)+0.15
                        error('MESZ:Response', 'Unexpected display response; session faulted.');
                    end
                end
                tolerance = min(0.15, max(0.051, abs(deltaExpected)*0.1));
                if abs(delta-deltaExpected) > tolerance
                    error('MESZ:Response', 'Expected objective display step was not observed. No retry.');
                end
                trial.status = 'expected_objective_display_step_observed';
                mesz_jog_write(fullfile(state.directory, ['move_' request.id '_result.json']), trial);
                state.faulted = false;
                state.moves = state.moves + 1;
                state.armedSnapshot = observed;
                reply.ok = true;
                reply.report = trial;
                reply.message = 'One native step completed at display level. Ready for the next deliberate click.';
            else
                error('MESZ:Command', 'Unsupported command.');
            end
        catch failure
            state = mesz_jog_disarmed(state);
            reply.message = failure.message;
        end
        state.busy = false;
        reply.armId = state.armId;
        reply.armExpires = state.armExpires;
        reply.faulted = state.faulted;
        reply.moves = state.moves;
        mesz_jog_write(fullfile(state.directory, ['result_' request.id '.json']), reply);
        if reply.ok && strcmp(request.command, 'shutdown')
            state.terminal = true; state.exitReason = 'Python shutdown request';
        end
    catch failure
        warning('MESZ:JogFailure', '%s', failure.message);
        state = mesz_jog_disarmed(state);
        state.faulted = true; state.terminal = true; state.exitReason = failure.message;
    end
end

function mesz_jog_check_envelope(state, display, delta)
    low = max(display.objectiveGuiMinUm, state.originUm-state.travelUm);
    high = min(display.objectiveGuiMaxUm, state.originUm+state.travelUm);
    if display.objectiveUm+delta < low || display.objectiveUm+delta > high
        error('MESZ:Envelope', 'Target exceeds the native GUI bounds or session +/-5 mm envelope.');
    end
end

function mesz_jog_validate_callback(callback, expected)
    if ~isa(callback, 'function_handle'), error('MESZ:Callback', 'Unexpected native callback.'); end
    data = functions(callback);
    path = fullfile('C:\MES\MES8_released', 'main', 'GUI', 'Panel', 'FocusingPanel', 'AOFocusingPanelGUI.p');
    if ~strcmp(data.function, expected) || ~strcmpi(data.file, path)
        error('MESZ:Callback', 'Native callback differs from inspected MES control.');
    end
end

function state = mesz_jog_disarmed(state)
    state.armId = ''; state.armExpires = 0; state.armedSnapshot = [];
end

function result = mesz_jog_number(value)
    result = isnumeric(value) && isscalar(value) && isreal(value) && isfinite(value);
end

function mesz_jog_fields(value, names)
    if ~isequal(sort(fieldnames(value)), sort(names(:))), error('MESZ:Schema', 'Parameter schema mismatch.'); end
end

function same = mesz_jog_same(a, b)
    same = ~isempty(a) && ~isempty(b) && isequal(a.panel, b.panel) && ...
        isequal(a.callback, b.callback) && isequal(a.summary, b.summary);
end

function value = mesz_jog_now()
    value = posixtime(datetime('now', 'TimeZone', 'UTC'));
end

