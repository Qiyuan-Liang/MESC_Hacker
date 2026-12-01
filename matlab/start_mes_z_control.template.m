% MANDATORY: Do not modify ANY existing MES program, code, or installation file.
% Project-owned foreground request runner; no timer is created or restarted.
% Native runtime step selection and axis-explicit native Objective/FastZ callbacks only. No vendor edits,
% direct AO drivers, arbitrary targets, homing, automatic retries or return movements.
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
        'activeAxis', 'objective', 'jogStepUm', initial.summary.stepUm, 'pipelineReady', false, 'readOnly', readOnly, 'exitReason', 'runner interrupted or exited');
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
            'timestamp', mesz_jog_now(), 'protocol', 4, 'state', 'stopped', 'armId', '', ...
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
        heartbeat = struct('session', state.session, 'timestamp', nowSeconds, 'protocol', 4, ...
            'state', 'ready', 'transport', 'foreground', 'armId', state.armId, 'armExpires', state.armExpires, ...
            'processedSequence', state.lastSequence, ...
            'activeAxis', state.activeAxis, 'jogStepUm', state.jogStepUm, 'pipelineReady', false, 'faulted', state.faulted, 'moves', state.moves, 'originUm', state.originUm, ...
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
                ~mesz_jog_number(request.protocol) || request.protocol ~= 4 || ...
                ~mesz_jog_number(request.sequence) || request.sequence ~= floor(request.sequence) || ...
                request.sequence <= state.lastSequence || request.sequence ~= str2double(candidate(9:28)) || ...
                ~strcmp(request.id, candidate(30:61)), return; end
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
                mesz_jog_preflight(fresh);
                if ~strcmp(state.activeAxis, 'objective'), error('MESZ:Axis', 'Software travel-window adoption is objective-only.'); end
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
            elseif any(strcmp(request.command, {'arm', 'configure'}))
                mesz_jog_fields(request.parameters, {'axis', 'stepUm', 'objectiveUm', 'fastZUm'});
                mesz_jog_preflight(snapshot);
                if state.faulted, error('MESZ:Fault', 'Session fault requires review; not cleared by configure/arm.'); end
                axis = request.parameters.axis;
                step = request.parameters.stepUm;
                if ~ischar(axis) || ~any(strcmp(axis, {'objective', 'fastz'})) || ...
                        ~mesz_jog_number(step) || ~any(abs(step-[0.1 0.5 1 5 10 15 20 50]) < 1e-8)
                    error('MESZ:Axis', 'Unsupported axis or step.');
                end
                names = {'objectiveUm', 'fastZUm'};
                for index = 1:numel(names)
                    name = names{index};
                    if ~mesz_jog_number(request.parameters.(name)) || abs(request.parameters.(name)-snapshot.summary.(name)) > 1e-6
                        error('MESZ:Changed', 'Native positions changed; refresh before configure/arm.');
                    end
                end
                if strcmp(request.command, 'configure')
                    state = mesz_jog_disarmed(state);
                    if strcmp(axis, 'objective')
                        if ~snapshot.summary.objectiveModeSelected
                            error('MESZ:Mode', 'Select Objective mode in MES first; no native mode is changed automatically.');
                        end
                        if abs(step-snapshot.summary.stepUm) > 1e-8
                            popup = snapshot.stepControl;
                            callback = get(popup, 'Callback');
                            mesz_jog_validate_callback(callback, '@(src,ev)obj.popupZStep_Callback(src)');
                            labels = get(popup, 'String');
                            if ischar(labels), labels = cellstr(labels); end
                            values = cellfun(@(label) str2double(regexp(label, '\d+(?:\.\d+)?', 'match', 'once')), labels);
                            selection = find(abs(values-step) < 1e-8);
                            if numel(selection) ~= 1, error('MESZ:Step', 'Native step choice is ambiguous.'); end
                            state.faulted = true;
                            mesz_jog_write(fullfile(state.directory, ['configure_' request.id '.json']), struct('axis', axis, 'stepUm', step, 'status', 'outcome_unknown'));
                            beforeApply = mesz_jog_inspect();
                            mesz_jog_preflight(beforeApply);
                            if ~mesz_jog_same(beforeApply, snapshot), error('MESZ:Changed', 'State changed before step callback.'); end
                            set(popup, 'Value', selection);
                            feval(callback, popup, []);
                            fresh = mesz_jog_inspect();
                            if abs(fresh.summary.stepUm-step) > 1e-8 || ...
                                    abs(fresh.summary.objectiveUm-snapshot.summary.objectiveUm) > 0.051 || ...
                                    abs(fresh.summary.fastZUm-snapshot.summary.fastZUm) > 0.051
                                error('MESZ:Configure', 'Unexpected axis response to objective step setting.');
                            end
                            state.faulted = false;
                            mesz_jog_write(fullfile(state.directory, ['configure_' request.id '_result.json']), struct('status', 'verified_display'));
                        end
                    end
                    state.activeAxis = axis;
                    state.jogStepUm = step;
                    reply.ok = true;
                    reply.message = 'Target axis and step configured, jogging disabled. FastZ step is software-only; native handwheel mode unchanged.';
                else
                    if ~strcmp(axis, state.activeAxis) || abs(step-state.jogStepUm) > 1e-8
                        error('MESZ:Axis', 'Apply the selected axis/step before enabling jogging.');
                    end
                    if strcmp(axis, 'objective') && (~snapshot.summary.objectiveModeSelected || abs(snapshot.summary.stepUm-step) > 1e-8)
                        error('MESZ:Step', 'Native objective mode/step changed. Reconfigure.');
                    end
                    mesz_jog_check_envelope(state, snapshot.summary, 0);
                    state.armId = request.id;
                    state.armExpires = nowSeconds+120;
                    state.armedSnapshot = snapshot;
                    reply.ok = true;
                    reply.message = 'Enabled for the selected axis only; no automatic movements.';
                end
            elseif strcmp(request.command, 'move_once')
                mesz_jog_fields(request.parameters, {'armId', 'direction', 'axis'});
                mesz_jog_preflight(snapshot);
                if state.faulted || ~ischar(request.parameters.axis) || ~strcmp(request.parameters.axis, state.activeAxis) || ...
                        isempty(state.armId) || nowSeconds > state.armExpires || ...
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
                deltaExpected = signValue*state.jogStepUm;
                if strcmp(state.activeAxis, 'objective') && abs(current.summary.stepUm-state.jogStepUm) > 1e-8
                    error('MESZ:Step', 'Native objective step changed.');
                end
                mesz_jog_check_envelope(state, current.summary, deltaExpected);
                selectedControl = current;
                if strcmp(state.activeAxis, 'objective'), selectedControl = mesz_jog_inspect(direction); end
                if ~isequal(selectedControl.summary, current.summary), error('MESZ:Changed', 'Native state changed.'); end
                marker = fullfile(state.directory, ['move_' request.id '.json']);
                if isfile(marker), error('MESZ:Replay', 'This move was already attempted.'); end
                trial = struct('attempted', true, 'axis', state.activeAxis, 'direction', direction, 'requestedStepUm', state.jogStepUm, 'before', current.summary, ...
                    'after', struct(), 'status', 'outcome_unknown', 'physicalMotionVerified', false);
                state.faulted = true; % Only a verified successful display response clears this.
                        mesz_jog_write(marker, trial);
                beforeDispatch = mesz_jog_inspect();
                if ~mesz_jog_same(beforeDispatch, current), error('MESZ:Changed', 'Native state changed before dispatch. No callback sent.'); end
                mesz_jog_preflight(beforeDispatch);
                if strcmp(state.activeAxis, 'objective')
                    feval(selectedControl.callback, selectedControl.button, []);
                else
                    mesz_jog_apply_fastz(current, deltaExpected);
                end
                started = tic;
                while toc(started) < 2
                    pause(0.1); drawnow;
                    observed = mesz_jog_inspect();
                    trial.after = observed.summary;
                    objectiveDelta = observed.summary.objectiveUm-current.summary.objectiveUm;
                    fastZDelta = observed.summary.fastZParsedUm-current.summary.fastZParsedUm;
                    if strcmp(state.activeAxis, 'objective')
                        delta = objectiveDelta; otherDelta = fastZDelta;
                    else
                        delta = fastZDelta; otherDelta = objectiveDelta;
                    end
                    if abs(otherDelta) > 0.051 || abs(delta) > abs(deltaExpected)+0.15 || ...
                            abs((observed.summary.sumUm-current.summary.sumUm)-deltaExpected) > abs(deltaExpected)+0.15
                        error('MESZ:Response', 'Unexpected selected/unselected axis or Sum response; session faulted.');
                    end
                end
                tolerance = min(0.15, max(0.051, abs(deltaExpected)*0.1));
                if abs(delta-deltaExpected) > tolerance || ...
                        abs((observed.summary.sumUm-current.summary.sumUm)-deltaExpected) > tolerance || ~observed.summary.idleUi
                    error('MESZ:Response', 'Expected objective display step was not observed. No retry.');
                end
                trial.status = 'expected_selected_axis_display_step_observed';
                mesz_jog_write(fullfile(state.directory, ['move_' request.id '_result.json']), trial);
                state.faulted = false;
                state.moves = state.moves + 1;
                state.armedSnapshot = observed;
                reply.ok = true;
                reply.report = trial;
                reply.message = 'Selected-axis display step observed; other axis unchanged. Hardware/encoder completion is not independently verified.';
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
        reply.activeAxis = state.activeAxis;
        reply.jogStepUm = state.jogStepUm;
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
    if strcmp(state.activeAxis, 'objective')
        low = max(display.objectiveGuiMinUm, state.originUm-state.travelUm);
        high = min(display.objectiveGuiMaxUm, state.originUm+state.travelUm);
        position = display.objectiveUm;
    else
        low = max(-1000, display.fastZGuiMinUm); high = min(1000, display.fastZGuiMaxUm);
        position = display.fastZParsedUm;
    end
    if ~isfinite(position+delta) || position+delta < low || position+delta > high
        error('MESZ:Envelope', 'Selected-axis target exceeds its distinct permitted travel envelope.');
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

