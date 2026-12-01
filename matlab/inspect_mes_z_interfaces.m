% MANDATORY: Do not modify ANY existing MES program, code, or installation file.
% One-shot read-only class metadata/help inspection in the EXISTING MES session.
% No device construction, singleton access, position getters/setters, acquisition,
% focusing changes, path changes, timers, or hardware driver calls are performed.
% Output is a JSON report in this project beside this script.

mesz_details_report = struct('matlabVersion', version, ...
    'motionEnabled', false, 'positionsRead', false, 'limitsRead', false, ...
    'classes', struct(), 'functionHelp', struct());
mesz_details_names = {'MesDeviceManager', 'MesDeviceBase', ...
    'MesDeviceWithNumericPosition', 'MesPesDeviceBase', 'MesPesDevice', ...
    'MesExternalPesDevice', 'PesDeviceLimit', 'PesPositionInterface', ...
    'ZSettings', 'zSetter', 'AOFocusingPanelModel', 'Task_SM', 'PES_SM', ...
    'AORasterScanTask', 'DefaultAO', 'FemtoAPIAcquisition'};
for mesz_details_index = 1:numel(mesz_details_names)
    mesz_details_name = mesz_details_names{mesz_details_index};
    mesz_details_report.classes.(mesz_details_name) = mesz_read_class_metadata(mesz_details_name);
end
mesz_details_help_names = {'getZ', 'setZ', 'getAllPESDevicesInfo', ...
    'setDevicePosition', 'MesDeviceManager', 'MesPesDevice', 'ZSettings', ...
    'MesDeviceManager.getInstance', 'MesDeviceManager.instance', ...
    'FemtoAPIAcquisition.getAxisPosition', 'FemtoAPIAcquisition.setAxisPosition', ...
    'FemtoAPIAcquisition.getConfiguredAxes', 'FemtoAPIAcquisition.getAcquisitionState'};
for mesz_details_index = 1:numel(mesz_details_help_names)
    mesz_details_name = mesz_details_help_names{mesz_details_index};
    mesz_details_key = matlab.lang.makeValidName(mesz_details_name);
    mesz_details_item = struct('name', mesz_details_name, 'path', which(mesz_details_name), ...
        'help', '', 'error', '');
    try
        % help returns documentation; it does not call the named function.
        mesz_details_item.help = help(mesz_details_name);
    catch mesz_details_error
        mesz_details_item.error = mesz_details_error.message;
    end
    mesz_details_report.functionHelp.(mesz_details_key) = mesz_details_item;
end
mesz_details_destination = fullfile(fileparts(mfilename('fullpath')), 'mes_z_interface_details.json');
mesz_details_stream = fopen([mesz_details_destination '.tmp'], 'w', 'n', 'UTF-8');
if mesz_details_stream < 0
    error('MESZ:ReportWriteFailed', 'Cannot create project diagnostics report.');
end
try
    fprintf(mesz_details_stream, '%s', jsonencode(mesz_details_report));
    fclose(mesz_details_stream);
catch mesz_details_error
    fclose(mesz_details_stream);
    rethrow(mesz_details_error);
end
[mesz_details_ok, mesz_details_message] = movefile([mesz_details_destination '.tmp'], mesz_details_destination, 'f');
if ~mesz_details_ok
    error('MESZ:ReportPublishFailed', '%s', mesz_details_message);
end
fprintf('Read-only MES Z interface report saved:\n%s\n', mesz_details_destination);
fprintf('No hardware position/limit reads or motion commands were executed.\n');

function item = mesz_read_class_metadata(name)
    item = struct('path', which(name), 'methods', {{}}, 'properties', {{}}, 'error', '');
    try
        % Reflect on a class name, never a live device or constructed instance.
        description = meta.class.fromName(name);
        if isempty(description)
            item.error = 'Class metadata unavailable.';
            return;
        end
        methodItems = cell(1, numel(description.MethodList));
        for index = 1:numel(description.MethodList)
            if iscell(description.MethodList)
                method = description.MethodList{index};
            else
                method = description.MethodList(index);
            end
            methodItems{index} = struct('name', method.Name, 'inputs', {method.InputNames}, ...
                'outputs', {method.OutputNames}, 'static', method.Static, ...
                'definingClass', method.DefiningClass.Name);
        end
        item.methods = methodItems;
        propertyItems = cell(1, numel(description.PropertyList));
        for index = 1:numel(description.PropertyList)
            if iscell(description.PropertyList)
                property = description.PropertyList{index};
            else
                property = description.PropertyList(index);
            end
            % Inspect metadata flags only. Never read DefaultValue or a device value.
            propertyItems{index} = struct('name', property.Name, ...
                'dependent', property.Dependent, 'constant', property.Constant, ...
                'definingClass', property.DefiningClass.Name);
        end
        item.properties = propertyItems;
    catch failure
        item.error = failure.message;
    end
end
