% MANDATORY: Do not modify ANY existing MES program, code, or installation file.
% Delete ONLY this project's stopped timers, from the MATLAB Command Window.
% Does not stop active timers, run hardware callbacks, or touch vendor timers.
% Leave existing result/attempt files intact. This does not re-enable motion.

mesz_cleanup_stack = dbstack;
if any(arrayfun(@(entry) ~isempty(regexp(entry.name, ...
        'timercb|mesz_control_tick|mesz_diagnostics_tick', 'once')), mesz_cleanup_stack))
    error('MESZ:CallbackCleanupForbidden', 'Run cleanup from the Command Window after callbacks finish.');
end
mesz_cleanup_root = char(java.io.File(fullfile(fileparts(fileparts(mfilename('fullpath'))), 'runtime')).getCanonicalPath());
mesz_cleanup_candidates = timerfindall;
mesz_cleanup_count = 0;
for mesz_cleanup_index = 1:numel(mesz_cleanup_candidates)
    mesz_cleanup_timer = mesz_cleanup_candidates(mesz_cleanup_index);
    if ~isvalid(mesz_cleanup_timer) || ~strcmp(get(mesz_cleanup_timer, 'Running'), 'off')
        continue;
    end
    mesz_cleanup_name = get(mesz_cleanup_timer, 'Name');
    mesz_cleanup_identity = regexp(mesz_cleanup_name, ...
        '^mesz_(objective|diagnostics)_([0-9a-f]{32})$', 'tokens', 'once');
    if isempty(mesz_cleanup_identity)
        continue;
    end
    mesz_cleanup_state = get(mesz_cleanup_timer, 'UserData');
    if ~isstruct(mesz_cleanup_state) || ~isscalar(mesz_cleanup_state) || ...
            ~isfield(mesz_cleanup_state, 'session') || ~isfield(mesz_cleanup_state, 'directory') || ...
            ~ischar(mesz_cleanup_state.session) || ~ischar(mesz_cleanup_state.directory) || ...
            ~strcmp(mesz_cleanup_state.session, mesz_cleanup_identity{2})
        continue;
    end
    mesz_cleanup_directory = char(java.io.File(mesz_cleanup_state.directory).getCanonicalPath());
    if ~startsWith(lower(mesz_cleanup_directory), lower([mesz_cleanup_root filesep]))
        continue;
    end
    if isfield(mesz_cleanup_state, 'busy') && mesz_cleanup_state.busy
        fprintf('Skipped %s: outstanding callback state needs review.\n', mesz_cleanup_name);
        continue;
    end
    % This timer is already stopped and belongs to this project/runtime tree.
    % Deletion is outside TimerFcn, StopFcn and ErrorFcn.
    delete(mesz_cleanup_timer);
    mesz_cleanup_count = mesz_cleanup_count + 1;
end
fprintf('Deleted %d stopped project timer(s). Active/vendor timers were not changed.\n', mesz_cleanup_count);
