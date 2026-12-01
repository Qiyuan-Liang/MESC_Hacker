% Mandatory: Do not modify ANY existing MES program, code, or installation file.
% One-shot passive snapshot of existing visible MES Z controls and stored task
% state reached from their EXISTING callback closures. No callback is invoked.
% No task construction/copy, singleton access, setters, acquisition, hardware
% getters, path/settings changes, or foreground/polling loop is used.
% Object fields are read ONLY if public, nondependent, nonconstant,
% nonobservable, with no custom getter or overloaded subsref. Others are skipped.
% User ran successfully on 2026-11-12. Controller was non-public, so active-task
% fields were NOT read. Do not bypass that boundary or repeat hoping it unlocks.
mesz_stack_snapshot();

function mesz_stack_snapshot()
    projectRoot = fileparts(fileparts(fileparts(fileparts(mfilename('fullpath')))));
    if ~isfile(fullfile(projectRoot, 'AGENTS.md'))
        error('MESZ:ProjectRoot', 'Keep this script in project skills/connect-mes/scripts.');
    end
    figures = findall(groot, 'Type', 'figure');
    selected = gobjects(0);
    for index = 1:numel(figures)
        if ~isempty(regexp(get(figures(index), 'Name'), '^MES v8', 'once'))
            selected(end+1) = figures(index); %#ok<AGROW>
        end
    end
    if numel(selected) ~= 1, error('MESZ:Figure', 'Require one existing MES v8 figure.'); end
    report = struct('inspection', 'visible_gui_and_guarded_stored_state', ...
        'matlabVersion', version, 'startedAt', datestr(now, 30), ...
        'hardwareCommandsSent', false, 'callbacksExecuted', false, ...
        'gettersInvoked', false, 'pipelineReady', false, 'controls', {{}}, ...
        'contracts', struct(), 'note', ...
        'GUI/cached state only, not hardware feedback, atomic state or permission to start.');
    names = {'ZStackModes', 'ZStoreStates', 'AOZStackTask', 'AOZSettingsPanelGUI', ...
        'AOZSettingsPanelController', 'AOZSettingsPanelModel', ...
        'ZStackStartPanelGUI', 'ZStackStartPanelModel', 'ZStackParams'};
    for index = 1:numel(names)
        report.contracts.(names{index}) = mesz_stack_metadata(names{index});
    end
    tags = {'vfAbsoluteObjective', 'vfAbsoluteFastZ', 'labelSumAbsolute', ...
        'vfStepSize', 'vfLayerNumber', 'vfStackSize', 'vfStartDistance', ...
        'radioListZMode', 'btnZStartCurrent', 'btnZStopCurrent', ...
        'btnStartStop', 'btnCapture', 'labelPMTInfo'};
    budget = 160;
    for index = 1:numel(tags)
        controls = findall(selected, 'Type', 'uicontrol', 'Tag', tags{index});
        for n = 1:numel(controls)
            control = controls(n);
            if ~mesz_stack_visible(control), continue; end
            % Read disabled controls too; never change their Enable property.
            item = struct('tag', tags{index}, 'style', get(control, 'Style'), ...
                'string', {get(control, 'String')}, 'value', get(control, 'Value'), ...
                'enabled', get(control, 'Enable'), 'callback', struct());
            callback = get(control, 'Callback');
            % Three native Z-panel action closures are enough to reach their
            % backing GUI/model. Do not traverse every numeric widget closure.
            if any(strcmp(tags{index}, {'btnZStartCurrent', 'btnStartStop', 'btnCapture'})) ...
                    && isa(callback, 'function_handle')
                info = functions(callback); % Description only, never feval/eval.
                item.callback.function = info.function;
                item.callback.file = info.file;
                if isfield(info, 'workspace')
                    [item.callback.storedWorkspace, budget] = ...
                        mesz_stack_describe(info.workspace, 0, budget);
                end
            end
            report.controls{end+1} = item;
        end
    end
    report.finishedAt = datestr(now, 30);
    directory = fullfile(projectRoot, 'runtime', ['stack_state_' char(java.util.UUID.randomUUID())]);
    [ok, message] = mkdir(directory);
    if ~ok, error('MESZ:ReportDirectory', '%s', message); end
    destination = fullfile(directory, 'stack_state.json');
    stream = fopen(destination, 'w', 'n', 'UTF-8');
    if stream < 0, error('MESZ:ReportWrite', 'Cannot create project report.'); end
    cleanup = onCleanup(@() fclose(stream));
    fprintf(stream, '%s', jsonencode(report));
    clear cleanup;
    fprintf('Passive MES stack state saved:\n%s\n', destination);
    fprintf('No callbacks, setters, task copies, hardware getters or acquisition commands executed.\n');
end

function metadata = mesz_stack_metadata(name)
    metadata = struct('path', which(name), 'methods', {{}}, 'properties', {{}}, ...
        'enumerationNames', {{}}, 'error', '');
    try
        description = meta.class.fromName(name);
        if isempty(description), metadata.error = 'Class not resolved.'; return; end
        for index = 1:numel(description.MethodList)
            method = mesz_stack_element(description.MethodList, index);
            if strcmp(method.DefiningClass.Name, name)
                access = 'restricted';
                if ischar(method.Access), access = method.Access; end
                metadata.methods{end+1} = struct('name', method.Name, ...
                    'inputs', {method.InputNames}, 'outputs', {method.OutputNames}, ...
                    'access', access, 'static', method.Static);
            end
        end
        for index = 1:numel(description.PropertyList)
            property = mesz_stack_element(description.PropertyList, index);
            metadata.properties{end+1} = struct('name', property.Name, ...
                'dependent', property.Dependent, 'constant', property.Constant, ...
                'guard', mesz_stack_property_guard(property));
        end
        for index = 1:numel(description.EnumerationMemberList)
            member = mesz_stack_element(description.EnumerationMemberList, index);
            metadata.enumerationNames{end+1} = member.Name; % Names only, no enum construction/conversion.
        end
    catch failure
        metadata.error = failure.message;
    end
end

function [result, budget] = mesz_stack_describe(value, depth, budget)
    result = struct('class', class(value), 'kind', 'not_read');
    if depth > 9 || budget <= 0, result.kind = 'inspection_bound'; return; end
    budget = budget-1;
    if ischar(value)
        result.kind = 'text'; result.value = value(1:min(numel(value), 1000));
    elseif isnumeric(value) || islogical(value)
        result.kind = 'numeric'; result.size = size(value);
        if isreal(value) && numel(value) <= 64, result.value = value; end
    elseif iscell(value)
        result.kind = 'cell'; result.items = {};
        for index = 1:min(numel(value), 8)
            [result.items{index}, budget] = mesz_stack_describe(value{index}, depth+1, budget);
        end
    elseif isstruct(value) && isscalar(value)
        result.kind = 'struct'; result.fields = struct();
        names = fieldnames(value);
        for index = 1:min(numel(names), 24)
            name = names{index};
            [result.fields.(name), budget] = mesz_stack_describe(value.(name), depth+1, budget);
        end
    elseif isobject(value)
        allowedClasses = {'AOZSettingsPanelGUI', 'AOZSettingsPanelController', ...
            'AOZSettingsPanelModel', 'ZStackStartPanelGUI', 'ZStackStartPanelController', ...
            'ZStackStartPanelModel', 'AOZStackTask', 'ZStackParams'};
        if ~any(strcmp(class(value), allowedClasses)), return; end
        description = meta.class.fromName(class(value));
        if isempty(description), return; end
        for index = 1:numel(description.MethodList)
            method = mesz_stack_element(description.MethodList, index);
            if strcmp(method.Name, 'subsref')
                result.kind = 'indexing_override_not_read'; return;
            end
        end
        if builtin('numel', value) ~= 1, result.kind = 'object_array_not_read'; return; end
        allowedFields = {'controller', 'model', 'state', 'task', 'activeTask', 'zStackTask', ...
            'zStackParams', 'autoZModeEnabled', 'alignToSpaceViewportEnabled', ...
            'secondaryTask', 'paramsWarningMessage', 'firstLayer', 'intermDistance', ...
            'stepSize', 'layerNumber', 'mode', 'deviceValuesStart', ...
            'deviceValuesInterm', 'deviceValuesStop'};
        result.kind = 'guarded_stored_fields'; result.fields = struct(); result.skipped = struct();
        for index = 1:numel(description.PropertyList)
            property = mesz_stack_element(description.PropertyList, index);
            name = property.Name;
            if ~any(strcmp(name, allowedFields)), continue; end
            reason = mesz_stack_property_guard(property);
            if ~isempty(reason), result.skipped.(name) = reason; continue; end
            try
                % Guard established no custom getter, dependency, get observer
                % or overloaded indexing. Only stored data is read here.
                stored = value.(name);
                [result.fields.(name), budget] = mesz_stack_describe(stored, depth+1, budget);
            catch failure
                result.skipped.(name) = failure.message;
            end
        end
    end
end

function reason = mesz_stack_property_guard(property)
    reason = '';
    if ~ischar(property.GetAccess) || ~strcmp(property.GetAccess, 'public')
        reason = 'Not public.';
    elseif property.Dependent || property.Constant || property.GetObservable
        reason = 'Dependent, constant or observable.';
    elseif ~isprop(property, 'GetMethod')
        reason = 'Cannot establish absence of a custom getter.';
    elseif ~isempty(property.GetMethod)
        reason = 'Custom getter, not invoked.';
    end
end

function visible = mesz_stack_visible(control)
    visible = true;
    while isgraphics(control) && ~isequal(control, groot)
        if isprop(control, 'Visible') && ~strcmp(get(control, 'Visible'), 'on')
            visible = false; return;
        end
        control = get(control, 'Parent');
    end
end

function item = mesz_stack_element(items, index)
    if iscell(items), item = items{index}; else, item = items(index); end
end
