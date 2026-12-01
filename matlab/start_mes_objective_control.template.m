% MANDATORY: Do not modify ANY existing MES program, code, or installation file.
% PROJECT-ONLY HARDWARE CONTROL: one existing native Raise objective callback.
% No direct device calls, AO movement, widget edits, homing, retries or rollback.
% Operator must arm from Python with no specimen and Live/recording stopped.
% Does not replace MES callbacks, change paths or save settings.
% Lifecycle fix: callbacks never delete their own timer. A stopped timer is
% terminal/disarmed even if another component later calls start on it.

mesz_control_directory = '__SESSION_DIRECTORY__';
mesz_control_config = jsondecode(fileread(fullfile(mesz_control_directory, 'session.json')));
mesz_control_existing = timerfindall('Tag', 'mesz_objective_control');
for mesz_control_index = 1:numel(mesz_control_existing)
    if strcmp(get(mesz_control_existing(mesz_control_index), 'Running'), 'on')
        error('MESZ:ControllerExists', 'Another project objective controller is running. Stop it first.');
    end
end
if isfile(fullfile(mesz_control_directory, 'objective_attempt.json'))
    error('MESZ:AlreadyAttempted', 'This session already attempted motion; it cannot be restarted.');
end
mesz_control_state = struct('directory', mesz_control_directory, ...
    'session', mesz_control_config.session, 'token', mesz_control_config.token, ...
    'lastSequence', 0, 'started', posixtime(datetime('now', 'TimeZone', 'UTC')), ...
    'armId', '', 'armExpires', 0, 'armedSnapshot', [], 'attempted', false, 'busy', false, ...
    'terminal', false);
mesz_control_timer = timer('Name', ['mesz_objective_' mesz_control_config.session], ...
    'Tag', 'mesz_objective_control', 'ExecutionMode', 'fixedSpacing', ...
    'Period', 0.5, 'BusyMode', 'drop', 'UserData', mesz_control_state, ...
    'TimerFcn', @mesz_control_tick, 'StopFcn', @mesz_control_stopped);
start(mesz_control_timer);
fprintf('Python objective controller started DISARMED. No motion until Arm + Raise once.\n');
fprintf('One attempted move maximum in this session; auto-stop after 10 minutes.\n');
fprintf('Manual stop: stop(timerfindall(''Name'', ''%s''));\n', mesz_control_timer.Name);

function mesz_control_tick(projectTimer, ~)
    try
        if ~isvalid(projectTimer)
            return;
        end
        state = projectTimer.UserData;
        if state.terminal
            stop(projectTimer);
            return;
        end
        if state.busy
            return;
        end
        nowSeconds = posixtime(datetime('now', 'TimeZone', 'UTC'));
        if nowSeconds - state.started > 600
            stop(projectTimer);
            return;
        end
        snapshot = [];
        inspectionError = '';
        try
            snapshot = mesz_control_inspect();
        catch failure
            inspectionError = failure.message;
        end
        if nowSeconds > state.armExpires || isempty(snapshot) || ...
                (~isempty(state.armId) && ~mesz_control_same(snapshot, state.armedSnapshot))
            state.armId = '';
            state.armedSnapshot = [];
        end
        projectTimer.UserData = state;
        heartbeat = struct('session', state.session, 'timestamp', nowSeconds, ...
            'state', 'ready', 'armId', state.armId, 'armExpires', state.armExpires, ...
            'attempted', state.attempted, 'inspectionError', inspectionError, 'display', struct());
        if ~isempty(snapshot)
            heartbeat.display = snapshot.summary;
        end
        mesz_control_write(fullfile(state.directory, 'heartbeat.json'), heartbeat);
        requestFile = fullfile(state.directory, 'request.json');
        if ~isfile(requestFile)
            return;
        end
        request = jsondecode(fileread(requestFile));
        required = {'protocol'; 'session'; 'token'; 'id'; 'sequence'; 'command'; 'parameters'; 'created_at'; 'expires_at'};
        if ~isstruct(request) || ~isscalar(request) || ~isequal(sort(fieldnames(request)), sort(required))
            return;
        end
        if ~ischar(request.session) || ~strcmp(request.session, state.session) || ...
                ~ischar(request.token) || ~strcmp(request.token, state.token) || ...
                ~ischar(request.id) || isempty(regexp(request.id, '^[0-9a-f]{32}$', 'once')) || ...
                ~mesz_control_number(request.protocol) || request.protocol ~= 2 || ...
                ~mesz_control_number(request.sequence) || request.sequence ~= floor(request.sequence) || ...
                request.sequence <= state.lastSequence
            return;
        end
        % Consume before any command handling. Later failure never redispatches.
        state.lastSequence = request.sequence;
        state.busy = true;
        projectTimer.UserData = state;
        reply = struct('session', state.session, 'id', request.id, 'sequence', request.sequence, ...
            'ok', false, 'command', request.command, 'message', '', 'report', struct());
        try
            if ~ischar(request.command) || ~isstruct(request.parameters) || ~isscalar(request.parameters) || ...
                    ~mesz_control_number(request.created_at) || ~mesz_control_number(request.expires_at) || ...
                    request.created_at > nowSeconds + 1 || request.expires_at < nowSeconds || ...
                    request.expires_at < request.created_at || request.expires_at - request.created_at > 16
                error('MESZ:InvalidRequest', 'Invalid or expired request.');
            end
            if strcmp(request.command, 'probe')
                mesz_control_fields(request.parameters, {});
                state.armId = '';
                state.armedSnapshot = [];
                if isempty(snapshot)
                    error('MESZ:Unavailable', '%s', inspectionError);
                end
                reply.report = snapshot.summary;
                reply.ok = true;
                reply.message = 'Native GUI display read; not encoder feedback. Disarmed.';
            elseif strcmp(request.command, 'arm')
                mesz_control_fields(request.parameters, {'objectiveUm', 'fastZUm', 'stepUm'});
                if state.attempted || isfile(fullfile(state.directory, 'objective_attempt.json')) || isempty(snapshot)
                    error('MESZ:CannotArm', 'Already attempted or native controls unavailable.');
                end
                names = {'objectiveUm', 'fastZUm', 'stepUm'};
                for index = 1:numel(names)
                    name = names{index};
                    if ~mesz_control_number(request.parameters.(name)) || ...
                            abs(request.parameters.(name) - snapshot.summary.(name)) > 1e-6
                        error('MESZ:Changed', 'Position/step changed since Python display. Refresh before arming.');
                    end
                end
                state.armId = request.id;
                state.armExpires = nowSeconds + 30;
                state.armedSnapshot = snapshot;
                reply.ok = true;
                reply.report = struct('armId', state.armId, 'expiresAt', state.armExpires, 'display', snapshot.summary);
                reply.message = 'Armed for ONE native objective-up callback, valid for 30 seconds.';
            elseif strcmp(request.command, 'raise_once')
                mesz_control_fields(request.parameters, {'armId'});
                if state.attempted || isempty(state.armId) || ...
                        ~ischar(request.parameters.armId) || ~strcmp(request.parameters.armId, state.armId) || ...
                        nowSeconds > state.armExpires || ...
                        request.expires_at - request.created_at > 5.1 || ...
                        ~mesz_control_same(snapshot, state.armedSnapshot)
                    error('MESZ:NotArmed', 'Not armed, already attempted, expired, or native state changed.');
                end
                % Fresh validation immediately before issuing the one callback.
                current = mesz_control_inspect();
                if ~mesz_control_same(current, state.armedSnapshot)
                    error('MESZ:Changed', 'Native state changed. No move sent.');
                end
                trial = struct('attempted', true, 'requestId', request.id, ...
                    'before', current.summary, 'after', struct(), ...
                    'status', 'callback_outcome_unknown', 'physicalMotionVerified', false, 'error', '');
                marker = fullfile(state.directory, 'objective_attempt.json');
                if isfile(marker)
                    error('MESZ:AlreadyAttempted', 'Attempt marker exists. No retry allowed.');
                end
                state.attempted = true;
                state.armId = '';
                state.armedSnapshot = [];
                projectTimer.UserData = state;
                mesz_control_write(marker, trial); % Durable barrier BEFORE hardware callback.
                try
                    feval(current.callback, current.button, []);
                    trial.status = 'callback_returned';
                    started = tic;
                    while toc(started) < 4
                        pause(0.2);
                        drawnow;
                        observed = mesz_control_inspect();
                        trial.after = observed.summary;
                        delta = observed.summary.objectiveUm - current.summary.objectiveUm;
                        aoDelta = observed.summary.fastZUm - current.summary.fastZUm;
                        if abs(aoDelta) > 0.05 || abs(delta) > current.summary.stepUm + 0.15
                            trial.status = 'unexpected_display_change_review_required';
                            break;
                        end
                    end
                    if strcmp(trial.status, 'callback_returned')
                        if abs(delta - current.summary.stepUm) <= 0.15
                            trial.status = 'expected_objective_display_step_observed';
                        elseif abs(delta) < 0.05
                            trial.status = 'no_objective_display_change_observed';
                        else
                            trial.status = 'unexpected_objective_display_step_review_required';
                        end
                    end
                catch failure
                    trial.status = 'error_after_attempt_no_retry';
                    trial.error = failure.message;
                end
                mesz_control_write(marker, trial);
                reply.report = trial;
                reply.ok = strcmp(trial.status, 'expected_objective_display_step_observed');
                reply.message = 'One attempt consumed. No retry, AO command, or return move will be sent.';
            elseif any(strcmp(request.command, {'disarm', 'shutdown'}))
                mesz_control_fields(request.parameters, {});
                state.armId = '';
                state.armedSnapshot = [];
                reply.ok = true;
                reply.message = 'Disarmed. This does not stop a native move already in progress.';
            else
                error('MESZ:NotAllowed', 'Command not allowed.');
            end
        catch failure
            state.armId = '';
            state.armedSnapshot = [];
            reply.message = failure.message;
        end
        % A native callback/drawnow may have stopped our timer. Preserve that
        % terminal state instead of overwriting it with this callback's snapshot.
        if isvalid(projectTimer)
            latest = projectTimer.UserData;
            state.terminal = latest.terminal;
            if state.terminal
                state.armId = '';
                state.armedSnapshot = [];
                state.armExpires = 0;
            end
            state.busy = false;
            projectTimer.UserData = state;
        end
        mesz_control_write(fullfile(state.directory, ['result_' request.id '.json']), reply);
        if isvalid(projectTimer) && reply.ok && strcmp(request.command, 'shutdown')
            stop(projectTimer);
        end
    catch failure
        warning('MESZ:ControllerFailure', '%s', failure.message);
        if isvalid(projectTimer)
            stop(projectTimer); % Never automatically restart or retry.
        end
    end
end

function result = mesz_control_number(value)
    result = isnumeric(value) && isscalar(value) && isreal(value) && isfinite(value);
end

function mesz_control_fields(value, names)
    if ~isequal(sort(fieldnames(value)), sort(names(:)))
        error('MESZ:SchemaMismatch', 'Parameter schema mismatch.');
    end
end

function same = mesz_control_same(a, b)
    same = ~isempty(a) && ~isempty(b) && isequal(a.panel, b.panel) && ...
        isequal(a.callback, b.callback) && isequal(a.summary, b.summary);
end

function mesz_control_stopped(projectTimer, ~)
    try
        if ~isvalid(projectTimer)
            return;
        end
        state = projectTimer.UserData;
        state.terminal = true;
        state.armId = '';
        state.armExpires = 0;
        state.armedSnapshot = [];
        projectTimer.UserData = state;
        mesz_control_write(fullfile(state.directory, 'heartbeat.json'), ...
            struct('session', state.session, 'timestamp', posixtime(datetime('now', 'TimeZone', 'UTC')), ...
            'state', 'stopped', 'armId', '', 'attempted', state.attempted));
    catch
    end
    % Do NOT delete a timer from StopFcn/TimerFcn/ErrorFcn. MATLAB R2020b may
    % still access it in timer/timercb after this callback returns.
    % It stays stopped and inert; explicit top-level project cleanup can delete it.
end
