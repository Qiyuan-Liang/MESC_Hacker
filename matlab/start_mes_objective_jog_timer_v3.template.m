% MANDATORY: Do not modify ANY existing MES program, code, or installation file.
% Project-owned bounded objective jogging via existing native GUI callbacks.
% Native runtime step selection is user-authorized. No vendor file/path changes,
% AO commands, arbitrary targets, homing, automatic retries or return moves.
% Stopped timers remain inert; never self-delete inside a callback.

mesz_jog_directory = '__SESSION_DIRECTORY__';
mesz_jog_config = jsondecode(fileread(fullfile(mesz_jog_directory, 'session.json')));
mesz_jog_existing = timerfindall('Tag', 'mesz_objective_control');
for mesz_jog_index = 1:numel(mesz_jog_existing)
    if strcmp(get(mesz_jog_existing(mesz_jog_index), 'Running'), 'on')
        error('MESZ:ControllerExists', 'Stop the previous project controller first.');
    end
end
if isfile(fullfile(mesz_jog_directory, 'session_started.json'))
    error('MESZ:NoRestart', 'Do not restart an existing jog session. Review its results first.');
end
mesz_jog_initial = mesz_jog_inspect();
mesz_jog_state = struct('directory', mesz_jog_directory, 'session', mesz_jog_config.session, ...
    'token', mesz_jog_config.token, 'lastSequence', 0, 'started', mesz_jog_now(), ...
    'armId', '', 'armExpires', 0, 'armedSnapshot', [], 'terminal', false, 'busy', false, ...
    'faulted', false, 'originUm', mesz_jog_initial.summary.objectiveUm, 'travelUm', 5000, 'moves', 0);
mesz_jog_write(fullfile(mesz_jog_directory, 'session_started.json'), ...
    struct('originUm', mesz_jog_state.originUm, 'travelUm', 5000, 'hardwareCommandsSent', false));
mesz_jog_timer = timer('Name', ['mesz_objective_' mesz_jog_config.session], ...
    'Tag', 'mesz_objective_control', 'ExecutionMode', 'fixedSpacing', 'Period', 0.5, ...
    'BusyMode', 'drop', 'UserData', mesz_jog_state, ...
    'TimerFcn', @mesz_jog_tick, 'StopFcn', @mesz_jog_stopped);
start(mesz_jog_timer);
fprintf('Objective jog controller started DISARMED; +/-5000 um from %.3f um, within GUI bounds.\n', mesz_jog_state.originUm);
fprintf('Manual stop: stop(timerfindall(''Name'', ''%s''));\n', mesz_jog_timer.Name);

function mesz_jog_tick(projectTimer, ~)
    try
        if ~isvalid(projectTimer), return; end
        state = projectTimer.UserData;
        if state.terminal, stop(projectTimer); return; end
        if state.busy, return; end
        nowSeconds = mesz_jog_now();
        if nowSeconds - state.started > 600, stop(projectTimer); return; end
        snapshot = [];
        inspectionError = '';
        try, snapshot = mesz_jog_inspect(); catch failure, inspectionError = failure.message; end
        if nowSeconds > state.armExpires || isempty(snapshot) || ...
                (~isempty(state.armId) && ~mesz_jog_same(snapshot, state.armedSnapshot))
            state = mesz_jog_disarmed(state);
        end
        projectTimer.UserData = state;
        heartbeat = struct('session', state.session, 'timestamp', nowSeconds, 'protocol', 3, ...
            'state', 'ready', 'armId', state.armId, 'armExpires', state.armExpires, ...
            'faulted', state.faulted, 'moves', state.moves, 'originUm', state.originUm, ...
            'travelUm', state.travelUm, 'inspectionError', inspectionError, 'display', struct());
        if ~isempty(snapshot), heartbeat.display = snapshot.summary; end
        mesz_jog_write(fullfile(state.directory, 'heartbeat.json'), heartbeat);
        requestFile = fullfile(state.directory, 'request.json');
        if ~isfile(requestFile), return; end
        request = jsondecode(fileread(requestFile));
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
        projectTimer.UserData = state;
        reply = struct('session', state.session, 'id', request.id, 'sequence', request.sequence, ...
            'command', request.command, 'ok', false, 'message', '', 'report', struct());
        try
            if ~ischar(request.command) || ~isstruct(request.parameters) || ~isscalar(request.parameters) || ...
                    ~mesz_jog_number(request.created_at) || ~mesz_jog_number(request.expires_at) || ...
                    request.created_at > nowSeconds + 1 || request.expires_at < nowSeconds || ...
                    request.expires_at < request.created_at || request.expires_at-request.created_at > 16
                error('MESZ:Request', 'Invalid or expired request.');
            end
            if any(strcmp(request.command, {'probe', 'disarm', 'shutdown'}))
                mesz_jog_fields(request.parameters, {});
                state = mesz_jog_disarmed(state);
                if strcmp(request.command, 'probe')
                    if isempty(snapshot), error('MESZ:Unavailable', '%s', inspectionError); end
                    reply.report = snapshot.summary;
                end
                reply.ok = true;
                reply.message = 'Disarmed. Readback is the native display, not encoder feedback.';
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
                projectTimer.UserData = state;
                mesz_jog_write(fullfile(state.directory, ['step_' request.id '.json']), struct('status', 'outcome_unknown', 'stepUm', step));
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
                mesz_jog_write(fullfile(state.directory, ['step_' request.id '.json']), struct('status', 'verified_display', 'stepUm', step));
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
                projectTimer.UserData = state;
                mesz_jog_write(marker, trial);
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
                mesz_jog_write(marker, trial);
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
        if isvalid(projectTimer)
            latest = projectTimer.UserData;
            state.terminal = latest.terminal;
            if state.terminal, state = mesz_jog_disarmed(state); end
            state.busy = false;
            projectTimer.UserData = state;
        end
        reply.armId = state.armId;
        reply.armExpires = state.armExpires;
        reply.faulted = state.faulted;
        reply.moves = state.moves;
        mesz_jog_write(fullfile(state.directory, ['result_' request.id '.json']), reply);
        if isvalid(projectTimer) && reply.ok && strcmp(request.command, 'shutdown'), stop(projectTimer); end
    catch failure
        warning('MESZ:JogFailure', '%s', failure.message);
        if isvalid(projectTimer), stop(projectTimer); end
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

function mesz_jog_stopped(projectTimer, ~)
    try
        if ~isvalid(projectTimer), return; end
        state = mesz_jog_disarmed(projectTimer.UserData);
        state.terminal = true;
        projectTimer.UserData = state;
        mesz_jog_write(fullfile(state.directory, 'heartbeat.json'), struct('session', state.session, ...
            'timestamp', mesz_jog_now(), 'protocol', 3, 'state', 'stopped', 'armId', '', 'faulted', state.faulted));
    catch
    end
    % No deletion in callbacks. Stopped terminal timers cannot dispatch again.
end
