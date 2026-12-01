% MANDATORY: Do not modify ANY existing MES program, code, or installation file.
% Inspect EXISTING MES GUI controls and callback descriptions only.
% Does not execute callbacks, instantiate devices, access singletons, call
% position getters/setters, change graphics properties, acquire, or move hardware.
% Private callback workspaces are summarized locally; no data is transmitted.
% V3 also inspects public stored GUI state/controller/model fields ONLY after
% ruling out custom getters, dependent/observable properties and subsref overloads.
% No device getters, callbacks, or hardware commands are invoked.

mesz_gui_report = struct('probeVersion', 3, 'matlabVersion', version, 'motionEnabled', false, ...
    'capturedAt', datestr(now, 30), 'figures', {{}}, 'errors', {{}});
mesz_gui_figures = findall(groot, 'Type', 'figure');
for mesz_gui_index = 1:numel(mesz_gui_figures)
    mesz_gui_figure = mesz_gui_figures(mesz_gui_index);
    mesz_gui_title = get(mesz_gui_figure, 'Name');
    if isempty(regexp(mesz_gui_title, '^MES v8', 'once'))
        continue;
    end
    mesz_gui_item = struct('title', mesz_gui_title, ...
        'tag', get(mesz_gui_figure, 'Tag'), 'controls', {{}}, 'containers', {{}});
    mesz_gui_controls = findall(mesz_gui_figure, 'Type', 'uicontrol');
    for mesz_gui_control_index = 1:numel(mesz_gui_controls)
        mesz_gui_control = mesz_gui_controls(mesz_gui_control_index);
        try
            mesz_gui_control_item = struct( ...
                'style', get(mesz_gui_control, 'Style'), ...
                'tag', get(mesz_gui_control, 'Tag'), ...
                'string', {get(mesz_gui_control, 'String')}, ...
                'value', get(mesz_gui_control, 'Value'), ...
                'min', get(mesz_gui_control, 'Min'), ...
                'max', get(mesz_gui_control, 'Max'), ...
                'enabled', get(mesz_gui_control, 'Enable'), ...
                'visible', get(mesz_gui_control, 'Visible'), ...
                'tooltip', get(mesz_gui_control, 'TooltipString'), ...
                'position', getpixelposition(mesz_gui_control, true), ...
                'parentChain', {mesz_gui_parent_chain(mesz_gui_control)}, ...
                'callback', mesz_gui_describe(get(mesz_gui_control, 'Callback'), 0), ...
                'userData', mesz_gui_describe(get(mesz_gui_control, 'UserData'), 0));
            mesz_gui_focus = any(cellfun(@(p) ~isempty(strfind(p.tag, 'Focusing')), ...
                mesz_gui_control_item.parentChain));
            if mesz_gui_focus
                mesz_gui_control_item.appData = mesz_gui_describe(getappdata(mesz_gui_control), 0);
            end
            mesz_gui_item.controls{end + 1} = mesz_gui_control_item;
        catch mesz_gui_error
            mesz_gui_report.errors{end + 1} = mesz_gui_error.message;
        end
    end
    mesz_gui_containers = [findall(mesz_gui_figure, 'Type', 'uipanel'); ...
        findall(mesz_gui_figure, 'Type', 'uibuttongroup')];
    for mesz_gui_container_index = 1:numel(mesz_gui_containers)
        mesz_gui_container = mesz_gui_containers(mesz_gui_container_index);
        mesz_gui_item.containers{end + 1} = struct( ...
            'title', get(mesz_gui_container, 'Title'), ...
            'tag', get(mesz_gui_container, 'Tag'), ...
            'userData', mesz_gui_describe(get(mesz_gui_container, 'UserData'), 0));
    end
    mesz_gui_report.figures{end + 1} = mesz_gui_item;
end
mesz_gui_destination = fullfile(fileparts(mfilename('fullpath')), 'mes_focusing_gui_report.json');
mesz_gui_stream = fopen([mesz_gui_destination '.tmp'], 'w', 'n', 'UTF-8');
if mesz_gui_stream < 0
    error('MESZ:ReportWriteFailed', 'Cannot write project GUI report.');
end
try
    fprintf(mesz_gui_stream, '%s', jsonencode(mesz_gui_report));
    fclose(mesz_gui_stream);
catch mesz_gui_error
    fclose(mesz_gui_stream);
    rethrow(mesz_gui_error);
end
[mesz_gui_ok, mesz_gui_message] = movefile([mesz_gui_destination '.tmp'], mesz_gui_destination, 'f');
if ~mesz_gui_ok
    error('MESZ:ReportPublishFailed', '%s', mesz_gui_message);
end
fprintf('Read-only MES focusing GUI report saved:\n%s\n', mesz_gui_destination);
fprintf('MES figures found: %d. No callbacks executed; no hardware commands sent.\n', numel(mesz_gui_report.figures));
fprintf('Control Min/Max values are GUI widget properties, NOT verified hardware limits.\n');

function chain = mesz_gui_parent_chain(control)
    chain = {};
    parent = get(control, 'Parent');
    for depth = 1:8
        if isempty(parent) || ~isgraphics(parent) || isequal(parent, groot)
            break;
        end
        item = struct('type', get(parent, 'Type'), 'tag', get(parent, 'Tag'), 'title', '', 'visible', 'unknown');
        if isprop(parent, 'Visible')
            item.visible = get(parent, 'Visible');
        end
        if isprop(parent, 'Title')
            titleValue = get(parent, 'Title');
            if ischar(titleValue)
                item.title = titleValue;
            end
        end
        chain{end + 1} = item;
        parent = get(parent, 'Parent');
    end
end

function description = mesz_gui_describe(value, depth)
    % No object property access, object conversion, display, or custom methods.
    % Only builtin primitive data and function-handle metadata are inspected.
    description = struct('class', class(value), 'kind', 'opaque');
    if depth > 12
        description.kind = 'depthLimit';
        return;
    end
    if isa(value, 'function_handle')
        metadata = functions(value); % Introspection only; never invoke the handle.
        description.kind = 'callback';
        description.function = metadata.function;
        description.type = metadata.type;
        if isfield(metadata, 'file')
            description.file = metadata.file;
        end
        if isfield(metadata, 'workspace')
            description.workspace = mesz_gui_describe(metadata.workspace, depth + 1);
        end
    elseif ischar(value)
        description.kind = 'text';
        description.value = value(1:min(numel(value), 2000));
    elseif isobject(value)
        % Backing controller/device class is useful without touching any getter.
        description.kind = 'objectNotRead';
        metadata = meta.class.fromName(class(value));
        if isempty(metadata) && any(strcmp(class(value), {'valuefield', 'valuefield2'}))
            % Old-style @valuefield objects store widget settings in a struct.
            % builtin bypasses any overloaded struct conversion. Do not use get,
            % subsref, or property access on the object. No device is converted.
            description.kind = 'legacyWidgetStorage';
            description.storage = mesz_gui_describe(builtin('struct', value), depth + 1);
        elseif ~isempty(metadata) && any(strcmp(class(value), ...
                {'AOFocusingPanelGUI', 'AOFocusingPanelController', 'AOFocusingPanelModel', 'AOFocusingPanelView'}))
            % Metadata only: report the backing GUI class contract, not values.
            description.methodSignatures = {};
            for index = 1:numel(metadata.MethodList)
                if iscell(metadata.MethodList)
                    method = metadata.MethodList{index};
                else
                    method = metadata.MethodList(index);
                end
                if ~isempty(strfind(method.DefiningClass.Name, 'Focusing'))
                    description.methodSignatures{end + 1} = struct('name', method.Name, ...
                        'inputs', {method.InputNames}, 'outputs', {method.OutputNames});
                end
            end
            description.propertyNames = {};
            for index = 1:numel(metadata.PropertyList)
                if iscell(metadata.PropertyList)
                    property = metadata.PropertyList{index};
                else
                    property = metadata.PropertyList(index);
                end
                description.propertyNames{end + 1} = property.Name;
            end
            description.cachedGuiState = mesz_gui_stored_state(value, metadata, depth);
        end
    elseif isnumeric(value) || islogical(value)
        description.kind = 'numeric';
        description.size = size(value);
        if numel(value) <= 20 && isreal(value)
            description.value = value;
        end
    elseif iscell(value)
        description.kind = 'cell';
        description.size = size(value);
        description.items = cell(1, min(numel(value), 20));
        for index = 1:numel(description.items)
            description.items{index} = mesz_gui_describe(value{index}, depth + 1);
        end
    elseif isstruct(value)
        description.kind = 'struct';
        description.size = size(value);
        names = fieldnames(value);
        description.fieldNames = names;
        description.fields = struct();
        if isscalar(value)
            for index = 1:min(numel(names), 40)
                name = names{index};
                description.fields.(name) = mesz_gui_describe(value.(name), depth + 1);
            end
        end
    end
end

function result = mesz_gui_stored_state(value, metadata, depth)
    % Only GUI state fields; never arbitrary device properties or named getters.
    % Reject overloaded indexing and observable gets before reading any value.
    result = struct('values', struct(), 'skipped', struct());
    if depth > 10
        result.skipped.depth = 'Depth bound reached.';
        return;
    end
    for index = 1:numel(metadata.MethodList)
        if iscell(metadata.MethodList)
            method = metadata.MethodList{index};
        else
            method = metadata.MethodList(index);
        end
        if strcmp(method.Name, 'subsref')
            result.skipped.indexing = 'Object has subsref method; no stored fields read.';
            return;
        end
    end
    allowed = {'state', 'controller', 'model', 'zSettings'};
    for index = 1:numel(metadata.PropertyList)
        if iscell(metadata.PropertyList)
            property = metadata.PropertyList{index};
        else
            property = metadata.PropertyList(index);
        end
        name = property.Name;
        if ~any(strcmp(name, allowed))
            continue;
        end
        try
            if ~ischar(property.GetAccess) || ~strcmp(property.GetAccess, 'public')
                result.skipped.(name) = 'Not publicly readable.';
            elseif property.Dependent || property.Constant || property.GetObservable
                result.skipped.(name) = 'Dependent, constant, or observable; not read.';
            elseif ~isprop(property, 'GetMethod')
                result.skipped.(name) = 'Cannot establish absence of a custom getter.';
            elseif ~isempty(property.GetMethod)
                result.skipped.(name) = 'Custom getter exists; not invoked.';
            else
                % No overload, custom getter or get listener can run on this read.
                storedValue = value.(name);
                result.values.(name) = mesz_gui_describe(storedValue, depth + 1);
            end
        catch failure
            result.skipped.(name) = failure.message;
        end
    end
end
