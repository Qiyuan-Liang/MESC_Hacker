% Mandatory: Do not modify ANY existing MES program, code, or installation file.
% Passive class metadata only in the EXISTING MES MATLAB session.
% No task/device construction, singleton access, live-object getters, callbacks,
% focus/illumination/acquisition commands, timers, path or settings changes.
% Metadata inspection is not a motion/acquisition capability validation.
% User executed successfully on 2026-11-12; report is recorded in evidence.md.
% Run only after relaunch is complete and MATLAB idle.
mesz_contracts_collect();

function mesz_contracts_collect()
    scriptDirectory = fileparts(mfilename('fullpath'));
    projectRoot = fileparts(fileparts(fileparts(scriptDirectory)));
    if ~isfile(fullfile(projectRoot, 'AGENTS.md')) || ...
            ~isfolder(fullfile(projectRoot, 'matlab'))
        error('MESZ:ProjectRoot', 'Keep this helper in project skills/connect-mes/scripts.');
    end
    names = {'AOZStackTask', 'ZStackParams', 'AOZStackParams', ...
        'AORasterScanTask', 'DefaultAO', 'Task_SM', 'TaskResult', ...
        'FemtoAPIManager', 'FemtoAPIAcquisition'};
    report = struct('matlabVersion', version, 'inspection', 'class_metadata_only', ...
        'objectsConstructed', false, 'livePropertiesRead', false, ...
        'hardwareCommandsSent', false, 'pipelineReady', false, 'classes', struct());
    for index = 1:numel(names)
        name = names{index};
        item = struct('path', which(name), 'methods', {{}}, ...
            'properties', {{}}, 'error', '');
        try
            description = meta.class.fromName(name);
            if isempty(description)
                item.error = 'No class metadata resolved; name is a candidate, not a capability.';
            else
                rows = cell(1, numel(description.MethodList));
                for n = 1:numel(description.MethodList)
                    method = mesz_contracts_element(description.MethodList, n);
                    rows{n} = struct('name', method.Name, 'inputs', {method.InputNames}, ...
                        'outputs', {method.OutputNames}, 'static', method.Static, ...
                        'definingClass', method.DefiningClass.Name);
                end
                item.methods = rows;
                rows = cell(1, numel(description.PropertyList));
                for n = 1:numel(description.PropertyList)
                    property = mesz_contracts_element(description.PropertyList, n);
                    % Do not read DefaultValue or any property on a live task.
                    rows{n} = struct('name', property.Name, ...
                        'dependent', property.Dependent, 'constant', property.Constant, ...
                        'definingClass', property.DefiningClass.Name);
                end
                item.properties = rows;
            end
        catch failure
            item.error = failure.message;
        end
        report.classes.(name) = item;
    end
    destinationDirectory = fullfile(projectRoot, 'runtime', ...
        ['task_contracts_' char(java.util.UUID.randomUUID())]);
    [ok, message] = mkdir(destinationDirectory);
    if ~ok, error('MESZ:ReportDirectory', '%s', message); end
    destination = fullfile(destinationDirectory, 'contracts.json');
    stream = fopen(destination, 'w', 'n', 'UTF-8');
    if stream < 0, error('MESZ:ReportWrite', 'Cannot write project report.'); end
    cleanup = onCleanup(@() fclose(stream));
    fprintf(stream, '%s', jsonencode(report));
    clear cleanup;
    fprintf('Passive MES task metadata saved:\n%s\n', destination);
    fprintf('No live task/device getters, hardware commands or callbacks executed.\n');
end

function item = mesz_contracts_element(items, index)
    if iscell(items), item = items{index}; else, item = items(index); end
end
