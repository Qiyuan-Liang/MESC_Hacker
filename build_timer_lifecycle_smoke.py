"""Generate a no-motion MATLAB smoke test using the actual project stop callback.

MANDATORY: Do not modify ANY existing MES program, code, or installation file.
Reads only project sources; writes only a project-owned MATLAB test script.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parent
template = (ROOT / 'matlab/start_mes_objective_control.template.m').read_text(encoding='utf-8')
stopped = template[template.index('function mesz_control_stopped(projectTimer, ~)'):]
native = (ROOT / 'matlab/test_one_native_objective_step.m').read_text(encoding='utf-8')
writer = native[native.index('function mesz_native_write(destination, report)'):].replace('mesz_native_write', 'mesz_control_write')
fixture = r"""% MANDATORY: Do not modify ANY existing MES program, code, or installation file.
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

"""
(ROOT / 'matlab/test_project_timer_lifecycle.m').write_text(fixture + stopped + '\n' + writer, encoding='utf-8')
print('Generated project-only no-motion MATLAB lifecycle test.')
