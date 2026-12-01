"""Project-only source migration from timer polling to a foreground MATLAB runner.

MANDATORY: Do not modify ANY existing MES program, code, or installation file.
This development utility only updates this project's bridge template; never run
it against an already generated/live session. It sends no MATLAB/hardware calls.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parent
path = ROOT / 'matlab/start_mes_objective_jog.template.m'
source = path.read_text(encoding='utf-8')
if 'function state = mesz_jog_tick(state)' in source:
    raise SystemExit('Project source already migrated; no change made.')
archive = path.with_name('start_mes_objective_jog_timer_v3.template.m')
if not archive.exists():
    archive.write_text(source, encoding='utf-8')

prefix = r"""% MANDATORY: Do not modify ANY existing MES program, code, or installation file.
% Project-owned foreground request runner; no timer is created or restarted.
% Native runtime step selection and objective callbacks only. No vendor edits,
% AO commands, arbitrary targets, homing, automatic retries or return movements.
% Run in the EXISTING MES MATLAB session. The Command Window remains busy;
% native GUI events are serviced by pause/drawnow. GUI Disconnect or Ctrl+C exits.

mesz_jog_directory = '__SESSION_DIRECTORY__';
mesz_jog_run(mesz_jog_directory);

function mesz_jog_run(directory)
    config = jsondecode(fileread(fullfile(directory, 'session.json')));
    existing = timerfindall('Tag', 'mesz_objective_control');
    for index = 1:numel(existing)
        if strcmp(get(existing(index), 'Running'), 'on')
            error('MESZ:ControllerExists', 'Stop the previous project controller first.');
        end
    end
    if isfile(fullfile(directory, 'session_started.json'))
        error('MESZ:NoRestart', 'Do not restart an existing jog session. Review its results first.');
    end
    % A held OS file lock prevents another project runner using a different
    % session folder in this MATLAB process or another process on this PC.
    lockFile = java.io.RandomAccessFile(fullfile(fileparts(directory), 'objective_jog_runner.lock'), 'rw');
    channel = lockFile.getChannel();
    try
        lock = channel.tryLock();
    catch failure
        channel.close(); lockFile.close();
        error('MESZ:ControllerExists', 'Cannot obtain project runner lock: %s', failure.message);
    end
    if isempty(lock)
        channel.close(); lockFile.close();
        error('MESZ:ControllerExists', 'Another project objective runner is active.');
    end
    state = [];
    finishGuard = onCleanup(@finish);
    initial = mesz_jog_inspect();
    readOnly = isfield(config, 'readOnly') && isequal(config.readOnly, true);
    state = struct('directory', directory, 'session', config.session, 'token', config.token, ...
        'lastSequence', 0, 'started', mesz_jog_now(), 'armId', '', 'armExpires', 0, ...
        'armedSnapshot', [], 'terminal', false, 'busy', false, 'faulted', false, ...
        'originUm', initial.summary.objectiveUm, 'travelUm', 5000, 'moves', 0, ...
        'readOnly', readOnly, 'exitReason', 'runner interrupted or exited');
    mesz_jog_write(fullfile(directory, 'session_started.json'), struct( ...
        'originUm', state.originUm, 'travelUm', 5000, 'hardwareCommandsSent', false, ...
        'transport', 'foreground', 'readOnly', readOnly));
    fprintf('Objective foreground runner started DISARMED. No polling timer is used.\n');
    fprintf('Command Window stays busy. Use Python Disconnect or Ctrl+C to exit.\n');
    fprintf('Session envelope: +/-5000 um from %.3f um, within native GUI bounds.\n', state.originUm);
    while ~state.terminal
        state = mesz_jog_tick(state);
        if ~state.terminal
            pause(0.2);
            drawnow;
        end
    end
    clear finishGuard;
    fprintf('Project objective runner stopped; no automatic restart or return move.\n');

    function finish()
        % Only our heartbeat and file lock are changed. No hardware callbacks,
        % vendor timers, queued requests, movement, or return commands on exit.
        try
            if ~isempty(state)
                state = mesz_jog_disarmed(state);
                state.terminal = true;
                mesz_jog_write(fullfile(directory, 'heartbeat.json'), struct( ...
                    'session', state.session, 'timestamp', mesz_jog_now(), 'protocol', 3, ...
                    'state', 'stopped', 'armId', '', 'faulted', state.faulted, ...
                    'moves', state.moves, 'reason', state.exitReason, 'transport', 'foreground'));
            end
        catch
        end
        try, lock.release(); catch, end
        try, channel.close(); catch, end
        try, lockFile.close(); catch, end
    end
end

"""
body = source[source.index('function mesz_jog_tick(projectTimer, ~)'):source.index('function mesz_jog_stopped(projectTimer, ~)')]


def replace(old, new):
    global body
    if body.count(old) != 1:
        raise RuntimeError('Source migration stopped: expected one match: ' + old[:80])
    body = body.replace(old, new)


replace('function mesz_jog_tick(projectTimer, ~)', 'function state = mesz_jog_tick(state)')
replace("        if ~isvalid(projectTimer), return; end\n        state = projectTimer.UserData;\n        if state.terminal, stop(projectTimer); return; end", '        if state.terminal, return; end')
replace('        if nowSeconds - state.started > 600, stop(projectTimer); return; end', "        if nowSeconds - state.started > 600\n            state.terminal = true; state.exitReason = 'session lifetime expired'; return;\n        end")
# These assignments exist at several command barriers; the state is now owned
# by the synchronous dispatcher, not a timer UserData property.
body = body.replace('        projectTimer.UserData = state;\n', '')
replace("'state', 'ready', 'armId'", "'state', 'ready', 'transport', 'foreground', 'armId'")
replace("            if any(strcmp(request.command, {'probe', 'disarm', 'shutdown'}))", "            if state.readOnly && ~any(strcmp(request.command, {'probe', 'disarm', 'shutdown'}))\n                error('MESZ:ReadOnly', 'This no-motion test session only accepts probe/disarm/shutdown.');\n            end\n            if any(strcmp(request.command, {'probe', 'disarm', 'shutdown'}))")
start = body.index('        if isvalid(projectTimer)\n            latest = projectTimer.UserData;')
end = body.index('        reply.armId = state.armId;', start)
body = body[:start] + '        state.busy = false;\n' + body[end:]
replace("        if isvalid(projectTimer) && reply.ok && strcmp(request.command, 'shutdown'), stop(projectTimer); end", "        if reply.ok && strcmp(request.command, 'shutdown')\n            state.terminal = true; state.exitReason = 'Python shutdown request';\n        end")
replace('        if isvalid(projectTimer), stop(projectTimer); end', "        state = mesz_jog_disarmed(state);\n        state.faulted = true; state.terminal = true; state.exitReason = failure.message;")
if 'projectTimer' in body:
    raise RuntimeError('Migration left timer references; source not changed.')
path.write_text(prefix + body, encoding='utf-8')
print('Updated only the project bridge template. Existing generated sessions are unchanged.')
