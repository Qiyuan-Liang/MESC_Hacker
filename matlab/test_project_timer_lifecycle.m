% MANDATORY: Do not modify ANY existing MES program, code, or installation file.
% NO-MOTION test. Creates only its own inert test timers; does not inspect MES,
% run native callbacks, read positions, connect a controller, or send movement.
% Generated from build_timer_lifecycle_smoke.py using the actual fixed StopFcn.
mesz_lifecycle_run();

function mesz_lifecycle_run()
    directory = fullfile(fileparts(fileparts(mfilename('fullpath'))), 'runtime', ...
        ['timer_lifecycle_' char(java.util.UUID.randomUUID())]);
    mkdir(directory);
    scenarios = {'stop_inside_tick', 'external_stop', 'natural_completion'};
    report = struct('hardwareCommandsSent', false, 'passed', false, 'scenarios', {{}});
    for index = 1:numel(scenarios)
        scenario = scenarios{index};
        state = struct('directory', directory, 'session', 'lifecycle_test', ...
            'armId', 'must_be_cleared', 'armExpires', 100, 'armedSnapshot', 1, ...
            'attempted', false, 'terminal', false, 'errorSeen', false);
        testTimer = timer('Name', ['mesz_lifecycle_fixture_' scenario], ...
            'ExecutionMode', 'singleShot', 'StartDelay', 0.05, ...
            'UserData', state, 'TimerFcn', @mesz_lifecycle_noop, ...
            'StopFcn', @mesz_control_stopped, 'ErrorFcn', @mesz_lifecycle_error);
        cleanup = onCleanup(@() mesz_lifecycle_cleanup(testTimer));
        if strcmp(scenario, 'stop_inside_tick')
            testTimer.TimerFcn = @mesz_lifecycle_stop_inside_tick;
        elseif strcmp(scenario, 'external_stop')
            testTimer.ExecutionMode = 'fixedSpacing';
            testTimer.Period = 0.1;
        end
        start(testTimer);
        if strcmp(scenario, 'external_stop')
            pause(0.25);
            stop(testTimer);
        end
        started = tic;
        while isvalid(testTimer) && strcmp(testTimer.Running, 'on') && toc(started) < 3
            pause(0.05);
            drawnow;
        end
        pause(0.1);
        drawnow;
        assert(isvalid(testTimer), 'Stop callback deleted a timer before scheduler unwinding.');
        final = testTimer.UserData;
        assert(strcmp(testTimer.Running, 'off'), 'Fixture did not stop.');
        assert(final.terminal && isempty(final.armId) && isempty(final.armedSnapshot) ...
            && final.armExpires == 0, 'Stop did not leave controller terminal and disarmed.');
        assert(~final.errorSeen, 'MATLAB timer error callback was reached.');
        heartbeat = jsondecode(fileread(fullfile(directory, 'heartbeat.json')));
        assert(strcmp(heartbeat.state, 'stopped'), 'Stopped heartbeat was not published.');
        report.scenarios{end + 1} = struct('name', scenario, 'passed', true);
        clear cleanup; % Deletes this stopped fixture outside all timer callbacks.
        fprintf('PASS: %s\n', scenario);
    end
    report.passed = true;
    destination = fullfile(directory, 'lifecycle_result.json');
    mesz_control_write(destination, report);
    fprintf('All timer lifecycle tests passed; no hardware commands sent.\nReport: %s\n', destination);
end

function mesz_lifecycle_noop(~, ~)
    % Intentionally no hardware or GUI operations.
end

function mesz_lifecycle_stop_inside_tick(testTimer, ~)
    stop(testTimer);
end

function mesz_lifecycle_error(testTimer, ~)
    if isvalid(testTimer)
        state = testTimer.UserData;
        state.errorSeen = true;
        testTimer.UserData = state;
    end
end

function mesz_lifecycle_cleanup(testTimer)
    if isvalid(testTimer)
        if strcmp(testTimer.Running, 'on')
            stop(testTimer);
        end
        delete(testTimer);
    end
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

function mesz_control_write(destination, report)
    stream = fopen([destination '.tmp'], 'w', 'n', 'UTF-8');
    if stream < 0
        error('MESZ:ReportWriteFailed', 'Cannot write test report.');
    end
    cleanup = onCleanup(@() fclose(stream));
    fprintf(stream, '%s', jsonencode(report));
    clear cleanup;
    [success, message] = movefile([destination '.tmp'], destination, 'f');
    if ~success
        error('MESZ:ReportPublishFailed', '%s', message);
    end
end
