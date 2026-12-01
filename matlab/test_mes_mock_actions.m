% MANDATORY: Do not modify ANY existing MES program, code, or installation file.
% Historical fixture: AO anchor/stack semantics remain unverified. Read
% skills/connect-mes/SKILL.md before use. Disabled fields can be read; no
% native Enable property is changed. This is NOT a validated stack controller.
% User-authorized supervised mock tests with laser and PMTs OFF. This script
% NEVER enables them, changes channels/shutters, homes, or retries an action.
% Runs ONE selected native action; no automatic return movement. FastZ +/-1000
% um, first test +1 um. AO stack must already be configured in MES <=100 um.
% Run only after disconnecting the foreground runner (Command Window idle).
mesz_mock_run();

function mesz_mock_run()
    mockLockGuard = mesz_mock_lock(); %#ok<NASGU>
    figures = findall(groot, 'Type', 'figure');
    selected = gobjects(0, 1);
    for index = 1:numel(figures)
        if ~isempty(regexp(get(figures(index), 'Name'), '^MES v8', 'once'))
            selected(end+1, 1) = figures(index);
        end
    end
    if numel(selected) ~= 1, error('MESZ:GUI', 'Require one existing MES v8 figure.'); end
    figureHandle = selected(1);
    objective = mesz_mock_control(figureHandle, 'vfAbsoluteObjective', 'edit', false);
    fastZ = mesz_mock_control(figureHandle, 'vfAbsoluteFastZ', 'edit', false);
    report = struct('action', 'inspect', 'hardwareActionAttempted', false, ...
        'physicalMotionVerified', false, 'acquisitionCompletionVerified', false, ...
        'objectiveBeforeUm', str2double(get(objective, 'String')), ...
        'fastZBeforeUm', str2double(get(fastZ, 'String')), ...
        'laserStateRead', false, 'error', '', 'status', 'inspected');
    widget = getappdata(fastZ, 'objdata');
    if ~strcmp(class(widget), 'valuefield') || ~isempty(meta.class.fromName('valuefield'))
        error('MESZ:Widget', 'FastZ widget differs from inspected legacy valuefield.');
    end
    storage = builtin('struct', widget);
    report.fastZGuiMinUm = storage.min;
    report.fastZGuiMaxUm = storage.max;
    report.fastZInnerCallback = functions(storage.callback);
    report.fastZInnerCallback = rmfield(report.fastZInnerCallback, ...
        intersect(fieldnames(report.fastZInnerCallback), {'workspace', 'parentage', 'within_file_path'}));
    [selection, accepted] = listdlg('SelectionMode', 'single', ...
        'PromptString', {'Laser and PMTs must remain OFF; MES must be idle.', ...
        'Choose ONE test. No fallback, retry or automatic return.'}, ...
        'ListString', {'Inspect only', 'FastZ +1 um', 'Mock single-frame Capture', ...
        'Mock AO Z-stack (configured span <=100 um)', 'Store current AO stack start (no acquisition)'}, ...
        'ListSize', [510 130]);
    if ~accepted, return; end
    directory = fullfile(fileparts(fileparts(mfilename('fullpath'))), 'runtime', ...
        ['mock_' char(java.util.UUID.randomUUID())]);
    mkdir(directory);
    destination = fullfile(directory, 'result.json');
    try
        if selection == 4 || selection == 5
            report.action = 'blocked_unvalidated_ao_stack_configuration';
            error('MESZ:UnvalidatedStackContract', ...
                ['Historical AO stack/Store start actions are paused: native start coordinates, ' ...
                'routing and readiness remain unresolved. Read skills/connect-mes/SKILL.md. ' ...
                'Use passive task metadata inspection; no configuration or start callback sent.']);
        end
        if selection > 1
            pmtOffLabel = mesz_mock_control(figureHandle, 'labelPMTInfo', 'text');
            if ~strcmp(strtrim(get(pmtOffLabel, 'String')), 'PMT is OFF')
                error('MESZ:PMT', 'Mock actions require visible MES PMT is OFF; no enable command will be sent.');
            end
        end
        if selection == 2
            report.action = 'fastz_plus_1';
            % Read-only lookup permits disabled fields, but this write does not.
            fastZ = mesz_mock_control(figureHandle, 'vfAbsoluteFastZ', 'edit');
            target = report.fastZBeforeUm + 1;
            low = max(-1000, storage.min); high = min(1000, storage.max);
            if ~isfinite(target) || target < low || target > high
                error('MESZ:FastZBounds', 'FastZ target exceeds GUI bounds or user +/-1000 um limit.');
            end
            mesz_mock_callback(storage.callback, '@(src,ev)obj.vfAbsoluteFastZ_Callback(src)', 'FocusingPanel', 'AOFocusingPanelGUI.p');
            if ~strcmp(get(fastZ, 'Callback'), 'valuefield_callback(getappdata(gcbo, ''objdata''), ''edit'')')
                error('MESZ:Callback', 'FastZ edit wrapper changed.');
            end
            sumLabel = mesz_mock_control(figureHandle, 'labelSumAbsolute', 'text');
            report.sumBeforeUm = str2double(get(sumLabel, 'String'));
            report.hardwareActionAttempted = true;
            mesz_mock_write(fullfile(directory, 'attempt.json'), report); % Persistent barrier before one callback.
            mesz_mock_revalidate(figureHandle, objective, fastZ, report);
            set(fastZ, 'String', sprintf('%.17g', target));
            % Exact observed native wrapper, with the real stored widget. It
            % supplies the correct source/context to its inner GUI callback.
            valuefield_callback(widget, 'edit');
            pause(0.3); drawnow;
            report.fastZAfterUm = get(fastZ, 'Value');
            report.objectiveAfterUm = str2double(get(objective, 'String'));
            report.sumAfterUm = str2double(get(sumLabel, 'String'));
            report.status = 'native_fastz_wrapper_returned_display_response_only';
            if abs(report.fastZAfterUm-target) > 0.051 || ...
                    abs(report.objectiveAfterUm-report.objectiveBeforeUm) > 0.051 || ...
                    abs((report.sumAfterUm-report.sumBeforeUm)-1) > 0.15
                report.status = 'unexpected_or_unconfirmed_fastz_display_response_no_retry';
            end
        elseif selection == 5
            report.action = 'store_current_ao_stack_start';
            report.configurationCallbackAttempted = false;
            radios = findall(figureHandle, 'Type', 'uicontrol', 'Tag', 'radioListZMode');
            aoSelected = false;
            for index = 1:numel(radios)
                if mesz_mock_visible(radios(index)) && strcmp(get(radios(index), 'String'), 'FastZ-stack') && get(radios(index), 'Value') == 1
                    aoSelected = true;
                end
            end
            if ~aoSelected, error('MESZ:StackMode', 'Select FastZ-stack before storing the current AO start.'); end
            startButton = mesz_mock_control(figureHandle, 'btnStartStop', 'pushbutton');
            if ~strcmp(get(startButton, 'String'), 'Start Z-stack'), error('MESZ:Busy', 'Stack controls are not idle.'); end
            store = mesz_mock_control(figureHandle, 'btnZStartCurrent', 'pushbutton');
            callback = get(store, 'Callback');
            mesz_mock_callback(callback, '@(src,ev)obj.btnZStartCurrent_Callback()', 'ZSettingsPanel', 'AOZSettingsPanelGUI.p');
            report.configurationCallbackAttempted = true;
            mesz_mock_write(fullfile(directory, 'attempt.json'), report);
            mesz_mock_revalidate(figureHandle, objective, fastZ, report);
            mesz_mock_require_ao_mode(figureHandle);
            feval(callback, store, []); % Native Store start only, never Start Z-stack.
            drawnow;
            objectiveAfter = str2double(get(objective, 'String'));
            fastZAfter = str2double(get(fastZ, 'String'));
            start = str2double(get(mesz_mock_control(figureHandle, 'vfStartDistance', 'edit', false), 'String'));
            if ~all(isfinite([start objectiveAfter fastZAfter])) || ...
                    abs(objectiveAfter-report.objectiveBeforeUm) > 0.051 || abs(fastZAfter-report.fastZBeforeUm) > 0.051
                error('MESZ:StoreStart', 'Unexpected axis response to Store start. No stack will be run.');
            end
            sumAfter = str2double(get(mesz_mock_control(figureHandle, 'labelSumAbsolute', 'text'), 'String'));
            report.observedStoredStartUm = start;
            report.observedSumUm = sumAfter;
            isAoCoordinate = abs(start-fastZAfter) <= 0.151;
            isCombinedCoordinate = abs(start-sumAfter) <= 0.151;
            if ~isfinite(sumAfter) || abs(sumAfter-objectiveAfter-fastZAfter) > 0.151 || ...
                    isAoCoordinate == isCombinedCoordinate
                error('MESZ:StackCoordinate', ['Native stored start is unknown/ambiguous: start %.3f, FastZ %.3f, Sum %.3f um. ' ...
                    'No stack reference accepted; inspect completed metadata or vendor semantics.'], start, fastZAfter, sumAfter);
            end
            coordinate = 'ao_position';
            if isCombinedCoordinate, coordinate = 'objective_plus_ao'; end
            report.anchor = struct('displayedStartUm', start, 'objectiveUm', objectiveAfter, ...
                'fastZUm', fastZAfter, 'coordinate', coordinate, ...
                'createdAt', posixtime(datetime('now', 'TimeZone', 'UTC')), 'mode', 'FastZ-stack');
            anchorPath = fullfile(directory, 'ao_stack_anchor.json');
            mesz_mock_write(anchorPath, report.anchor);
            report.anchorFile = anchorPath;
            report.status = 'native_current_start_stored_axes_unchanged_no_acquisition';
        elseif selection == 3 || selection == 4
            pmt = mesz_mock_control(figureHandle, 'labelPMTInfo', 'text');
            if ~strcmp(strtrim(get(pmt, 'String')), 'PMT is OFF')
                error('MESZ:PMT', 'Mock test requires visible MES PMT is OFF. Do not enable it for this test.');
            end
            if selection == 3
                report.action = 'mock_capture';
                button = mesz_mock_control(figureHandle, 'btnCapture', 'pushbutton');
                callback = get(button, 'Callback');
                data = functions(callback);
                allowedFiles = {'ZStackStartPanelGUI.p', 'FullFrameStartPanelGUI.p'};
                [~, name, extension] = fileparts(data.file);
                if ~any(strcmp([name extension], allowedFiles)), error('MESZ:Callback', 'Unknown Capture controller.'); end
                mesz_mock_callback(callback, '@(varargin)obj.btnCapture_Callback(varargin{:})', 'StartPanel', [name extension]);
            else
                report.action = 'mock_ao_stack';
                radios = findall(figureHandle, 'Type', 'uicontrol', 'Tag', 'radioListZMode');
                aoSelected = false;
                for index = 1:numel(radios)
                    if mesz_mock_visible(radios(index)) && strcmp(get(radios(index), 'String'), 'FastZ-stack') ...
                            && get(radios(index), 'Value') == 1
                        aoSelected = true;
                    end
                end
                if ~aoSelected, error('MESZ:StackMode', 'Select FastZ-stack in MES first. Mechanical Z-stack is not allowed by this test.'); end
                step = str2double(get(mesz_mock_control(figureHandle, 'vfStepSize', 'edit', false), 'String'));
                layers = str2double(get(mesz_mock_control(figureHandle, 'vfLayerNumber', 'edit', false), 'String'));
                start = str2double(get(mesz_mock_control(figureHandle, 'vfStartDistance', 'edit', false), 'String'));
                span = (layers-1)*step;
                if ~all(isfinite([step layers start span])) || step <= 0 || layers < 2 || layers ~= floor(layers) || ...
                        span <= 0 || span > 100.001
                    error('MESZ:StackBounds', ['Require a configured AO span <=100 um and displayed start/end inside +/-1000 um. ' ...
                        'If Start distance uses another coordinate convention, stop and inspect it; do not guess.']);
                end
                anchors = dir(fullfile(fileparts(fileparts(mfilename('fullpath'))), 'runtime', 'mock_*', 'ao_stack_anchor.json'));
                if isempty(anchors), error('MESZ:StackAnchor', 'First choose Store current AO stack start in this test menu; it does not acquire.'); end
                [~, newest] = max([anchors.datenum]);
                anchorPath = fullfile(anchors(newest).folder, anchors(newest).name);
                anchor = jsondecode(fileread(anchorPath));
                age = posixtime(datetime('now', 'TimeZone', 'UTC'))-anchor.createdAt;
                if ~strcmp(anchor.mode, 'FastZ-stack') || age < 0 || age > 300 || ...
                        abs(anchor.displayedStartUm-start) > 0.051 || ...
                        abs(anchor.objectiveUm-report.objectiveBeforeUm) > 0.051 || abs(anchor.fastZUm-report.fastZBeforeUm) > 0.051
                    error('MESZ:StackAnchor', 'Stored current-start reference is stale or changed. Re-store it explicitly before this test.');
                end
                % Native Store start establishes the current AO plane without
                % guessing whether the displayed field is AO-relative or absolute.
                aoStart = anchor.fastZUm;
                aoPossibleMin = aoStart-span;
                aoPossibleMax = aoStart+span;
                low = max(-1000, storage.min); high = min(1000, storage.max);
                if aoPossibleMin < low || aoPossibleMax > high, error('MESZ:StackBounds', 'Conservative AO span around anchored start exceeds native/user FastZ bounds.'); end
                report.stack = struct('displayedStartUm', start, 'aoStartUm', aoStart, ...
                    'conservativeAoMinUm', aoPossibleMin, 'conservativeAoMaxUm', aoPossibleMax, ...
                    'stepUm', step, 'layers', layers, 'spanUm', span, 'reference', 'native Store current start');
                button = mesz_mock_control(figureHandle, 'btnStartStop', 'pushbutton');
                if ~strcmp(get(button, 'String'), 'Start Z-stack'), error('MESZ:Busy', 'Native stack button is not idle Start Z-stack.'); end
                callback = get(button, 'Callback');
                mesz_mock_callback(callback, '@(varargin)obj.btnStartStop_Callback(varargin{:})', 'StartPanel', 'ZStackStartPanelGUI.p');
            end
            report.hardwareActionAttempted = true;
            mesz_mock_write(fullfile(directory, 'attempt.json'), report);
            mesz_mock_revalidate(figureHandle, objective, fastZ, report);
            if selection == 4
                mesz_mock_require_ao_mode(figureHandle);
                actualStart = str2double(get(mesz_mock_control(figureHandle, 'vfStartDistance', 'edit', false), 'String'));
                actualStep = str2double(get(mesz_mock_control(figureHandle, 'vfStepSize', 'edit', false), 'String'));
                actualLayers = str2double(get(mesz_mock_control(figureHandle, 'vfLayerNumber', 'edit', false), 'String'));
                if ~isequal([actualStart actualStep actualLayers], [start step layers])
                    error('MESZ:Changed', 'Stack settings changed before dispatch. No acquisition sent.');
                end
            end
            feval(callback, button, []);
            report.status = 'native_callback_returned_acquisition_completion_not_verified';
            report.note = 'MES may reject acquisition while PMT safety is off. No enable/fallback/retry is performed.';
        end
    catch failure
        report.error = failure.message;
        report.status = 'rejected_or_error_no_retry';
    end
    mesz_mock_write(destination, report);
    fprintf('Mock action: %s\nStatus: %s\nError: %s\nReport: %s\n', ...
        report.action, report.status, report.error, destination);
end

function control = mesz_mock_control(figureHandle, tag, style, requireEnabled)
    if nargin < 4, requireEnabled = true; end
    all = findall(figureHandle, 'Type', 'uicontrol', 'Tag', tag, 'Style', style);
    keep = arrayfun(@mesz_mock_visible, all);
    control = all(keep);
    if numel(control) ~= 1
        error('MESZ:Control', 'Require one effectively visible native %s control of style %s.', tag, style);
    end
    if requireEnabled && ~strcmp(get(control, 'Enable'), 'on')
        error('MESZ:Control', 'Native %s action control is disabled; do not override MES.', tag);
    end
end

function visible = mesz_mock_visible(control)
    visible = true;
    while isgraphics(control) && ~isequal(control, groot)
        if isprop(control, 'Visible') && ~strcmp(get(control, 'Visible'), 'on'), visible = false; return; end
        control = get(control, 'Parent');
    end
end

function mesz_mock_callback(callback, expected, panel, name)
    if ~isa(callback, 'function_handle'), error('MESZ:Callback', 'Unknown native callback type.'); end
    data = functions(callback);
    path = fullfile('C:\MES\MES8_released', 'main', 'GUI', 'Panel', panel, name);
    if ~strcmp(data.function, expected) || ~strcmpi(data.file, path)
        error('MESZ:Callback', 'Native callback differs from the inspected MES GUI.');
    end
end

function mesz_mock_write(path, report)
    if isfile(path), error('MESZ:ImmutableReport', 'Refusing to overwrite a published mock record.'); end
    stream = fopen([path '.tmp'], 'w', 'n', 'UTF-8');
    if stream < 0, error('MESZ:Write', 'Cannot write project mock report.'); end
    cleanup = onCleanup(@() fclose(stream));
    fprintf(stream, '%s', jsonencode(report));
    clear cleanup;
    for attempt = 1:6
        [ok, message] = movefile([path '.tmp'], path, 'f');
        if ok, return; end
        if attempt < 6, pause(0.02*attempt); end
    end
    error('MESZ:Write', '%s', message);
end

function mesz_mock_revalidate(root, objective, fastZ, report)
    if ~isequal(objective, mesz_mock_control(root, 'vfAbsoluteObjective', 'edit', false)) || ...
            ~isequal(fastZ, mesz_mock_control(root, 'vfAbsoluteFastZ', 'edit', false)) || ...
            abs(str2double(get(objective, 'String'))-report.objectiveBeforeUm) > 0.051 || ...
            abs(str2double(get(fastZ, 'String'))-report.fastZBeforeUm) > 0.051
        error('MESZ:Changed', 'Native panel/axes changed before dispatch.');
    end
    pmt = mesz_mock_control(root, 'labelPMTInfo', 'text');
    start = mesz_mock_control(root, 'btnStartStop', 'pushbutton');
    if ~strcmp(strtrim(get(pmt, 'String')), 'PMT is OFF') || ...
            ~any(strcmp(strtrim(get(start, 'String')), {'Start Z-stack', 'Live'}))
        error('MESZ:Busy', 'Native mock-off/idle conditions changed before dispatch.');
    end
end

function mesz_mock_require_ao_mode(root)
    radios = findall(root, 'Type', 'uicontrol', 'Tag', 'radioListZMode');
    for index = 1:numel(radios)
        if mesz_mock_visible(radios(index)) && strcmp(get(radios(index), 'String'), 'FastZ-stack') && get(radios(index), 'Value') == 1
            return;
        end
    end
    error('MESZ:StackMode', 'FastZ-stack is not selected; no stack/store callback sent.');
end

function guard = mesz_mock_lock()
    existing = timerfindall('Tag', 'mesz_objective_control');
    for index = 1:numel(existing)
        if strcmp(get(existing(index), 'Running'), 'on')
            error('MESZ:ControllerActive', 'Stop the older project timer controller before a mock test.');
        end
    end
    runtime = fullfile(fileparts(fileparts(mfilename('fullpath'))), 'runtime');
    if ~isfolder(runtime), mkdir(runtime); end
    file = java.io.RandomAccessFile(fullfile(runtime, 'objective_jog_runner.lock'), 'rw');
    channel = file.getChannel();
    try
        lock = channel.tryLock();
    catch failure
        channel.close(); file.close();
        error('MESZ:ControllerActive', 'Disconnect the Python foreground runner first: %s', failure.message);
    end
    if isempty(lock)
        channel.close(); file.close();
        error('MESZ:ControllerActive', 'Another project controller is active. Disconnect it first.');
    end
    guard = onCleanup(@() mesz_mock_unlock(lock, channel, file));
end

function mesz_mock_unlock(lock, channel, file)
    try, lock.release(); catch, end
    try, channel.close(); catch, end
    try, file.close(); catch, end
end
