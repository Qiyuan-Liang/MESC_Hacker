% MANDATORY: Do not modify ANY existing MES program, code, or installation file.
% Project-owned, read-only diagnostics. NO acquisition or device/motion calls.
% This template is instantiated only inside a new project runtime directory.
% Run the generated copy in the EXISTING MES MATLAB session, not a new MES.

mesz_diag_directory = '__SESSION_DIRECTORY__';
mesz_diag_config = jsondecode(fileread(fullfile(mesz_diag_directory, 'session.json')));
mesz_diag_name = ['mesz_diagnostics_' mesz_diag_config.session];
if ~isempty(timerfindall('Name', mesz_diag_name))
    error('MESZ:AlreadyRunning', 'This diagnostic session already has a timer.');
end
mesz_diag_state = struct('directory', mesz_diag_directory, ...
    'session', mesz_diag_config.session, 'token', mesz_diag_config.token, ...
    'lastSequence', 0, 'started', posixtime(datetime('now', 'TimeZone', 'UTC')), 'terminal', false);
mesz_diag_timer = timer('Name', mesz_diag_name, 'ExecutionMode', 'fixedSpacing', ...
    'Period', 0.5, 'BusyMode', 'drop', 'UserData', mesz_diag_state, ...
    'TimerFcn', @mesz_diagnostics_tick, 'StopFcn', @mesz_diagnostics_stopped);
start(mesz_diag_timer);
fprintf('MES Z diagnostics started. NO hardware control. Auto-stop: 10 minutes.\n');
fprintf('Manual stop: stop(timerfindall(''Name'', ''%s''));\n', mesz_diag_name);

function mesz_diagnostics_tick(projectTimer, ~)
    state = projectTimer.UserData;
    if state.terminal
        stop(projectTimer);
        return;
    end
    nowSeconds = posixtime(datetime('now', 'TimeZone', 'UTC'));
    try
        if nowSeconds - state.started > 600
            stop(projectTimer);
            return;
        end
        mesz_diagnostics_write(fullfile(state.directory, 'heartbeat.json'), ...
            struct('session', state.session, 'timestamp', nowSeconds, 'state', 'ready'));
        requestFile = fullfile(state.directory, 'request.json');
        if ~isfile(requestFile)
            return;
        end
        request = jsondecode(fileread(requestFile));
        % Reject schema extensions, arbitrary code, invalid identities and stale requests.
        required = {'protocol'; 'session'; 'token'; 'id'; 'sequence'; 'command'; 'created_at'; 'expires_at'};
        if ~isequal(sort(fieldnames(request)), sort(required))
            return;
        end
        if ~ischar(request.session) || ~strcmp(request.session, state.session) || ...
                ~ischar(request.token) || ~strcmp(request.token, state.token) || ...
                ~ischar(request.id) || isempty(regexp(request.id, '^[0-9a-f]{32}$', 'once')) || ...
                ~isnumeric(request.protocol) || ~isscalar(request.protocol) || request.protocol ~= 1 || ...
                ~isnumeric(request.sequence) || ~isscalar(request.sequence) || ...
                ~isfinite(request.sequence) || request.sequence ~= floor(request.sequence) || ...
                request.sequence <= state.lastSequence
            return;
        end
        reply = struct('session', state.session, 'id', request.id, ...
            'sequence', request.sequence, 'ok', false, 'message', '', 'report', struct());
        if ~isnumeric(request.expires_at) || ~isscalar(request.expires_at) || ...
                ~isfinite(request.expires_at) || ~isnumeric(request.created_at) || ...
                ~isscalar(request.created_at) || ~isfinite(request.created_at) || ...
                request.created_at > nowSeconds + 2 || request.expires_at < nowSeconds || ...
                request.expires_at < request.created_at || request.expires_at - request.created_at > 35
            reply.message = 'Rejected: stale or invalid request lifetime.';
        elseif ischar(request.command) && strcmp(request.command, 'probe')
            reply.ok = true;
            reply.message = 'Read-only interface discovery. No hardware getters or commands executed.';
            reply.report = mesz_diagnostics_report();
        elseif ischar(request.command) && strcmp(request.command, 'shutdown')
            reply.ok = true;
            reply.message = 'Stopping project diagnostics timer only.';
        else
            reply.message = 'Rejected: command not allowed. Live motion is not implemented.';
        end
        % Record consumption before reply publication: never redispatch on file errors.
        state.lastSequence = request.sequence;
        projectTimer.UserData = state;
        mesz_diagnostics_write(fullfile(state.directory, ['result_' request.id '.json']), reply);
        if reply.ok && strcmp(request.command, 'shutdown')
            stop(projectTimer);
        end
    catch failure
        warning('MESZ:DiagnosticsFailure', '%s', failure.message);
        stop(projectTimer);
    end
end

function report = mesz_diagnostics_report()
    report = struct('matlabVersion', version, 'motionEnabled', false, ...
        'positionsRead', false, 'limitsRead', false, 'classes', struct());
    names = {'DefaultAO', 'Viewport', 'AOZStackTask', 'FemtoAPIAcquisition', ...
        'FemtoAPIManager', 'TaskResult', 'PointTools'};
    for index = 1:numel(names)
        name = names{index};
        item = struct('path', which(name), 'methods', {{}}, 'properties', {{}}, 'error', '');
        try
            % Class metadata only; do not instantiate objects or read device properties.
            item.methods = methods(name);
            item.properties = properties(name);
        catch failure
            item.error = failure.message;
        end
        report.classes.(name) = item;
    end
    report.mesdevicePath = which('mesdevice');
    report.nextGate = 'Verify signatures, MES idle state, units, configured limits, position readback and AO routing before implementing motion.';
end

function mesz_diagnostics_write(destination, value)
    temporary = [destination '.tmp'];
    stream = fopen(temporary, 'w', 'n', 'UTF-8');
    if stream < 0
        error('MESZ:WriteFailed', 'Cannot write project diagnostics result.');
    end
    guard = onCleanup(@() fclose(stream));
    fprintf(stream, '%s', jsonencode(value));
    clear guard;
    [success, message] = movefile(temporary, destination, 'f');
    if ~success
        error('MESZ:PublishFailed', '%s', message);
    end
end

function mesz_diagnostics_stopped(projectTimer, ~)
    try
        if ~isvalid(projectTimer)
            return;
        end
        state = projectTimer.UserData;
        state.terminal = true;
        projectTimer.UserData = state;
        mesz_diagnostics_write(fullfile(state.directory, 'heartbeat.json'), ...
            struct('session', state.session, 'timestamp', ...
            posixtime(datetime('now', 'TimeZone', 'UTC')), 'state', 'stopped'));
    catch
        % Cleanup must not modify vendor resources, settings, or other timers.
    end
    % Retain the stopped timer until top-level project cleanup. Never delete
    % the current timer from its own callback while MATLAB is unwinding timercb.
end
