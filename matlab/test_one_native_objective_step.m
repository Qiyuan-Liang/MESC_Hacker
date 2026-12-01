% MANDATORY: Do not modify ANY existing MES program, code, or installation file.
% HARDWARE TEST: operator-authorized single existing native objective-up callback.
% No MES patches, callback replacements, widget edits, acquisition, AO commands,
% homing, initialization, automatic retries, or automatic return movements.
% Run only in the existing MES MATLAB session, with no specimen and MES idle.
% Native callback invocation may differ from a click in callback context; errors
% are recorded and NEVER trigger fallback execution or a retry.

mesz_native_objective_test();

function mesz_native_objective_test()
    destination = fullfile(fileparts(mfilename('fullpath')), 'objective_native_step_trial.json');
    if isfile(destination)
        prior = jsondecode(fileread(destination));
        if isfield(prior, 'attempted') && prior.attempted
            error('MESZ:AlreadyAttempted', ...
                'An objective test was already attempted. Review its report; this script will not retry.');
        end
    end
    before = mesz_native_inspect();
    report = struct('attempted', false, 'status', 'awaiting_operator', ...
        'before', before.summary, 'after', struct(), 'error', '', ...
        'physicalMotionVerified', false, ...
        'note', 'GUI display response only; no independent encoder or hardware readback.');
    mesz_native_write(destination, report);
    answer = questdlg(sprintf([ ...
        'This WILL attempt ONE existing native Raise objective callback.\n\n' ...
        'Current objective display: %.3f um\nCurrent step: %.3f um\n' ...
        'FastZ display: %.3f um (no FastZ command will be sent).\n\n' ...
        'Proceed only with NO specimen and Live/recording STOPPED.\n' ...
        'Keep the existing microscope stop control available.\n' ...
        'No automatic retry or return move will occur.'], ...
        before.summary.objectiveUm, before.summary.stepUm, before.summary.fastZUm), ...
        'One native objective step — hardware test', 'Move once', 'Cancel', 'Cancel');
    if ~strcmp(answer, 'Move once')
        report.status = 'cancelled_without_motion';
        mesz_native_write(destination, report);
        fprintf('Cancelled; no callback executed.\n');
        return;
    end
    % Revalidate after the dialog; reject changed panel, state, limits or step.
    current = mesz_native_inspect();
    if ~isequal(current.panel, before.panel) || ...
            ~isequal(current.summary, before.summary) || ...
            ~isequal(current.callback, before.callback)
        error('MESZ:StateChanged', 'GUI state changed during confirmation. No callback executed.');
    end
    report.attempted = true;
    report.status = 'callback_outcome_unknown';
    mesz_native_write(destination, report); % Persist before the one possible command.
    try
        % Invoke the exact observed native function handle; do NOT eval strings,
        % call guessed setters, or modify any MES callback or UI value.
        feval(current.callback, current.button, []);
        report.status = 'callback_returned';
        observed = current;
        started = tic;
        while toc(started) < 4
            pause(0.2);
            drawnow;
            observed = mesz_native_inspect();
            report.after = observed.summary;
            delta = observed.summary.objectiveUm - current.summary.objectiveUm;
            aoDelta = observed.summary.fastZUm - current.summary.fastZUm;
            if abs(aoDelta) > 0.05 || abs(delta) > current.summary.stepUm + 0.15
                report.status = 'unexpected_display_change_stop_and_review';
                break;
            end
        end
        if strcmp(report.status, 'callback_returned')
            delta = observed.summary.objectiveUm - current.summary.objectiveUm;
            if abs(abs(delta) - current.summary.stepUm) <= 0.15
                report.status = 'expected_objective_display_step_observed';
            elseif abs(delta) < 0.05
                report.status = 'no_objective_display_change_observed';
            else
                report.status = 'unexpected_objective_display_step_review_required';
            end
        end
    catch failure
        report.status = 'error_after_attempt_no_retry';
        report.error = failure.message;
    end
    mesz_native_write(destination, report);
    fprintf('Single objective test status: %s\n', report.status);
    fprintf('Before objective: %.3f um; before FastZ: %.3f um\n', ...
        report.before.objectiveUm, report.before.fastZUm);
    if isfield(report.after, 'objectiveUm')
        fprintf('After objective: %.3f um; after FastZ: %.3f um\n', ...
            report.after.objectiveUm, report.after.fastZUm);
    end
    if ~isempty(report.error)
        fprintf('Native callback/test error: %s\n', report.error);
    end
    fprintf('Report: %s\nNo retry or return move will be issued.\n', destination);
end

function snapshot = mesz_native_inspect()
    figures = findall(groot, 'Type', 'figure');
    candidates = gobjects(0, 1);
    for index = 1:numel(figures)
        if ~isempty(regexp(get(figures(index), 'Name'), '^MES v8', 'once'))
            panels = findall(figures(index), 'Type', 'uipanel');
            for panelIndex = 1:numel(panels)
                panel = panels(panelIndex);
                if ~isempty(strfind(get(panel, 'Tag'), 'cpFocusing')) && mesz_native_visible(panel)
                    candidates = [candidates; panel]; %#ok<AGROW>
                end
            end
        end
    end
    if numel(candidates) ~= 1
        error('MESZ:AmbiguousPanel', 'Require exactly one visible native focusing panel.');
    end
    panel = candidates(1);
    objective = mesz_native_control(panel, 'vfAbsoluteObjective');
    fastZ = mesz_native_control(panel, 'vfAbsoluteFastZ');
    stepControl = mesz_native_control(panel, 'popupZStep');
    button = mesz_native_control(panel, 'btnMoveZUp');
    modes = findall(panel, 'Tag', 'rlModes', 'Type', 'uicontrol');
    objectiveSelected = false;
    fastZSelected = false;
    for index = 1:numel(modes)
        label = get(modes(index), 'String');
        if strcmp(label, 'Objective')
            objectiveSelected = get(modes(index), 'Value') == 1;
        elseif strcmp(label, 'FastZ')
            fastZSelected = get(modes(index), 'Value') == 1;
        end
    end
    if ~objectiveSelected || fastZSelected
        error('MESZ:WrongMode', 'Objective mode must already be selected. No mode change is made.');
    end
    labels = get(stepControl, 'String');
    if ischar(labels)
        labels = cellstr(labels);
    end
    selection = get(stepControl, 'Value');
    token = regexp(labels{selection}, '\d+(?:\.\d+)?', 'match', 'once');
    step = str2double(token);
    objectiveValue = str2double(get(objective, 'String'));
    fastZValue = str2double(get(fastZ, 'String'));
    if ~isscalar(step) || ~isfinite(step) || step <= 0 || step > 20 || ...
            ~isfinite(objectiveValue) || ~isfinite(fastZValue)
        error('MESZ:InvalidStep', 'Require finite displays and an existing native step of 0 < step <= 20 um.');
    end
    widget = getappdata(objective, 'objdata');
    if ~strcmp(class(widget), 'valuefield') || ~isempty(meta.class.fromName(class(widget)))
        error('MESZ:UnknownWidget', 'Objective widget differs from inspected legacy valuefield.');
    end
    settings = builtin('struct', widget);
    low = settings.min;
    high = settings.max;
    if ~isnumeric(low) || ~isscalar(low) || ~isfinite(low) || ...
            ~isnumeric(high) || ~isscalar(high) || ~isfinite(high) || low >= high || ...
            objectiveValue - step < low || objectiveValue + step > high
        error('MESZ:OutsideBounds', 'Objective needs a full step of margin to both stored GUI bounds.');
    end
    callback = get(button, 'Callback');
    if ~isa(callback, 'function_handle')
        error('MESZ:UnknownCallback', 'Native button callback is not the inspected function handle.');
    end
    description = functions(callback);
    expectedFile = fullfile('C:\MES\MES8_released', 'main', 'GUI', 'Panel', ...
        'FocusingPanel', 'AOFocusingPanelGUI.p');
    if ~strcmp(description.function, '@(src,ev)obj.btnMoveZUp_Callback()') || ...
            ~strcmpi(description.file, expectedFile)
        error('MESZ:UnknownCallback', 'Native callback signature/path changed. No callback executed.');
    end
    snapshot = struct('panel', panel, 'button', button, 'callback', callback, ...
        'summary', struct('panelTag', get(panel, 'Tag'), 'objectiveUm', objectiveValue, ...
        'fastZUm', fastZValue, 'stepUm', step, 'objectiveGuiMinUm', low, 'objectiveGuiMaxUm', high));
end

function control = mesz_native_control(panel, tag)
    control = findall(panel, 'Type', 'uicontrol', 'Tag', tag);
    if numel(control) ~= 1 || ~mesz_native_visible(control) || ~strcmp(get(control, 'Enable'), 'on')
        error('MESZ:UnavailableControl', 'Native control %s is ambiguous, hidden or disabled.', tag);
    end
end

function visible = mesz_native_visible(control)
    visible = true;
    while isgraphics(control) && ~isequal(control, groot)
        if isprop(control, 'Visible') && ~strcmp(get(control, 'Visible'), 'on')
            visible = false;
            return;
        end
        control = get(control, 'Parent');
    end
end

function mesz_native_write(destination, report)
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
