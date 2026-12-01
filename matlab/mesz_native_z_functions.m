% MANDATORY: Do not modify ANY existing MES program, code, or installation file.
% Local-function source for the standalone axis-explicit mock Z controller.
% Native GUI validation/readback only; no device getters or direct AO drivers.
function snapshot = mesz_jog_inspect(direction)
    if nargin == 0, direction = 'read'; end
    if ~any(strcmp(direction, {'read', 'up', 'down'})), error('MESZ:Axis', 'Unknown direction.'); end
    figures = findall(groot, 'Type', 'figure');
    matches = gobjects(0, 1);
    root = [];
    for index = 1:numel(figures)
        if isempty(regexp(get(figures(index), 'Name'), '^MES v8', 'once')), continue; end
        panels = findall(figures(index), 'Type', 'uipanel');
        for j = 1:numel(panels)
            if ~isempty(strfind(get(panels(j), 'Tag'), 'cpFocusing')) && mesz_jog_visible(panels(j))
                matches(end+1, 1) = panels(j); root = figures(index);
            end
        end
    end
    if numel(matches) ~= 1, error('MESZ:Panel', 'Require exactly one visible MES focusing panel.'); end
    panel = matches(1);
    objective = mesz_jog_control(panel, 'vfAbsoluteObjective', 'edit', false);
    fastZ = mesz_jog_control(panel, 'vfAbsoluteFastZ', 'edit', false);
    sumLabel = mesz_jog_control(panel, 'labelSumAbsolute', 'text', false);
    stepControl = mesz_jog_control(panel, 'popupZStep', 'popupmenu', false);
    objectiveValue = str2double(get(objective, 'String'));
    fastZValue = str2double(get(fastZ, 'String'));
    fastZParsed = get(fastZ, 'Value');
    sumValue = str2double(get(sumLabel, 'String'));
    objectiveStorage = mesz_jog_widget(objective, 'vfAbsoluteObjective_Callback');
    fastZStorage = mesz_jog_widget(fastZ, 'vfAbsoluteFastZ_Callback');
    labels = get(stepControl, 'String');
    if ischar(labels), labels = cellstr(labels); end
    step = str2double(regexp(labels{get(stepControl, 'Value')}, '\d+(?:\.\d+)?', 'match', 'once'));
    numbers = [objectiveValue fastZValue fastZParsed sumValue step ...
        objectiveStorage.min objectiveStorage.max fastZStorage.min fastZStorage.max];
    if ~isnumeric(numbers) || ~isreal(numbers) || ~all(isfinite(numbers)) || ...
            ~any(abs(step-[0.1 0.5 1 5 10 15 20 50]) < 1e-8) || ...
            objectiveStorage.min >= objectiveStorage.max || fastZStorage.min >= fastZStorage.max
        error('MESZ:Readback', 'Invalid native position, step or GUI bounds.');
    end
    if abs(fastZValue-fastZParsed) > 0.051 || abs(sumValue-objectiveValue-fastZValue) > 0.151
        error('MESZ:Readback', 'FastZ parsed value / displayed position / Sum disagree. Wait for stable native readback.');
    end
    modes = findall(panel, 'Type', 'uicontrol', 'Tag', 'rlModes');
    objectiveSelected = false;
    for index = 1:numel(modes)
        if strcmp(get(modes(index), 'String'), 'Objective') && get(modes(index), 'Value') == 1
            objectiveSelected = true;
        end
    end
    tag = 'btnMoveZUp'; expected = '@(src,ev)obj.btnMoveZUp_Callback()';
    if strcmp(direction, 'down'), tag = 'btnMoveZDown'; expected = '@(src,ev)obj.btnMoveZDown_Callback()'; end
    button = mesz_jog_control(panel, tag, 'pushbutton', false);
    callback = get(button, 'Callback');
    mesz_jog_validate_callback(callback, expected);
    if ~strcmp(direction, 'read') && (~objectiveSelected || ~strcmp(get(button, 'Enable'), 'on'))
        error('MESZ:Mode', 'Objective route requires native Objective mode and its enabled arrow. No mode is changed automatically.');
    end
    startButton = mesz_jog_control(root, 'btnStartStop', 'pushbutton', false);
    captureButton = mesz_jog_control(root, 'btnCapture', 'pushbutton', false);
    startLabel = strtrim(get(startButton, 'String'));
    idleUi = any(strcmp(startLabel, {'Start Z-stack', 'Live'})) && ...
        strcmp(get(captureButton, 'Enable'), 'on') && strcmp(get(startButton, 'Enable'), 'on');
    pmt = mesz_jog_control(root, 'labelPMTInfo', 'text', false);
    pmtOff = strcmp(strtrim(get(pmt, 'String')), 'PMT is OFF');
    summary = struct('panelTag', get(panel, 'Tag'), 'objectiveUm', objectiveValue, ...
        'fastZUm', fastZValue, 'fastZParsedUm', fastZParsed, 'sumUm', sumValue, 'stepUm', step, ...
        'objectiveGuiMinUm', objectiveStorage.min, 'objectiveGuiMaxUm', objectiveStorage.max, ...
        'fastZGuiMinUm', max(-1000, fastZStorage.min), 'fastZGuiMaxUm', min(1000, fastZStorage.max), ...
        'objectiveModeSelected', objectiveSelected, 'idleUi', idleUi, 'pmtOff', pmtOff, ...
        'startButtonText', startLabel, 'fastZEnabled', strcmp(get(fastZ, 'Enable'), 'on'));
    snapshot = struct('panel', panel, 'button', button, 'callback', callback, ...
        'fastZControl', fastZ, 'stepControl', stepControl, 'summary', summary);
end

function storage = mesz_jog_widget(control, callbackName)
    widget = getappdata(control, 'objdata');
    if ~strcmp(class(widget), 'valuefield') || ~isempty(meta.class.fromName('valuefield'))
        error('MESZ:Widget', 'Native field differs from the tested legacy widget.');
    end
    if ~strcmp(get(control, 'Callback'), 'valuefield_callback(getappdata(gcbo, ''objdata''), ''edit'')')
        error('MESZ:Widget', 'Native valuefield wrapper changed.');
    end
    storage = builtin('struct', widget);
    mesz_jog_validate_callback(storage.callback, ['@(src,ev)obj.' callbackName '(src)']);
end

function mesz_jog_preflight(snapshot)
    if isempty(snapshot) || ~snapshot.summary.idleUi
        error('MESZ:Busy', 'Native acquisition controls do not indicate idle. No movement/configuration sent.');
    end
    if ~snapshot.summary.pmtOff
        error('MESZ:MockOnly', 'This validation module requires PMT is OFF and operator-confirmed laser OFF.');
    end
end

function mesz_jog_apply_fastz(snapshot, delta)
    control = snapshot.fastZControl;
    if ~strcmp(get(control, 'Enable'), 'on'), error('MESZ:FastZ', 'Native FastZ edit is disabled.'); end
    widget = getappdata(control, 'objdata');
    mesz_jog_widget(control, 'vfAbsoluteFastZ_Callback');
    target = snapshot.summary.fastZUm + delta;
    if ~isfinite(target) || target < snapshot.summary.fastZGuiMinUm || target > snapshot.summary.fastZGuiMaxUm
        error('MESZ:FastZ', 'FastZ target outside fixed +/-1000 um/native GUI intersection.');
    end
    set(control, 'String', sprintf('%.17g', target));
    valuefield_callback(widget, 'edit'); % Exact wrapper already tested by the user.
end

function control = mesz_jog_control(parent, tag, style, requireEnabled)
    if nargin < 3, style = ''; end
    if nargin < 4, requireEnabled = true; end
    controls = findall(parent, 'Type', 'uicontrol', 'Tag', tag);
    keep = false(size(controls));
    for index = 1:numel(controls)
        keep(index) = mesz_jog_visible(controls(index)) && (isempty(style) || strcmp(get(controls(index), 'Style'), style));
    end
    control = controls(keep);
    if numel(control) ~= 1 || (requireEnabled && ~strcmp(get(control, 'Enable'), 'on'))
        error('MESZ:Control', 'Native %s control is ambiguous, hidden or disabled.', tag);
    end
end

function visible = mesz_jog_visible(control)
    visible = true;
    while isgraphics(control) && ~isequal(control, groot)
        if isprop(control, 'Visible') && ~strcmp(get(control, 'Visible'), 'on'), visible = false; return; end
        control = get(control, 'Parent');
    end
end
