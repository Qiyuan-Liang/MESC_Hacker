% MANDATORY: Do not modify ANY existing MES program, code, or installation file.
% Source fragment appended as local functions to project-generated bridges.
% Bounded I/O retries ONLY. No hardware callback or whole request is retried.
function mesz_jog_write(destination, report)
    persistent heartbeatSequence;
    [directory, name, extension] = fileparts(destination);
    if strcmp(name, 'heartbeat')
        if isempty(heartbeatSequence), heartbeatSequence = 0; end
        heartbeatSequence = heartbeatSequence + 1;
        destination = fullfile(directory, sprintf('heartbeat_%020.0f%s', heartbeatSequence, extension));
    end
    if isfile(destination)
        error('MESZ:ImmutableFile', 'Refusing to overwrite an already published project message: %s', destination);
    end
    stream = fopen([destination '.tmp'], 'w', 'n', 'UTF-8');
    if stream < 0, error('MESZ:ReportWriteFailed', 'Cannot write project JSON.'); end
    cleanup = onCleanup(@() fclose(stream));
    fprintf(stream, '%s', jsonencode(report));
    clear cleanup;
    for attempt = 1:6
        [success, message] = movefile([destination '.tmp'], destination, 'f');
        if success, return; end
        if attempt < 6, pause(0.02 * attempt); end
    end
    error('MESZ:ReportPublishFailed', '%s', message);
end

function value = mesz_jog_read_json(path)
    for attempt = 1:6
        try
            value = jsondecode(fileread(path));
            return;
        catch failure
            if attempt == 6, rethrow(failure); end
            pause(0.02 * attempt);
        end
    end
end
