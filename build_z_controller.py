"""Generate this project's axis-explicit bridge from its tested transport code.

MANDATORY: Do not modify ANY existing MES program, code, or installation file.
This build operation edits project source only, never an active generated session.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parent
source = (ROOT/'matlab/start_mes_objective_jog.template.m').read_text(encoding='utf-8')
source = source.replace('objective callbacks only', 'axis-explicit native Objective/FastZ callbacks only')
source = source.replace('AO commands, arbitrary targets', 'direct AO drivers, arbitrary targets')
source = source.replace("'readOnly', readOnly, 'exitReason'", "'activeAxis', 'objective', 'jogStepUm', initial.summary.stepUm, 'pipelineReady', false, 'readOnly', readOnly, 'exitReason'")
source = source.replace("'protocol', 3", "'protocol', 4").replace('request.protocol ~= 3', 'request.protocol ~= 4')
source = source.replace("'faulted', state.faulted, 'moves', state.moves, 'originUm'", "'activeAxis', state.activeAxis, 'jogStepUm', state.jogStepUm, 'pipelineReady', false, 'faulted', state.faulted, 'moves', state.moves, 'originUm'")
source = source.replace('request.sequence <= state.lastSequence, return; end', "request.sequence <= state.lastSequence || request.sequence ~= str2double(candidate(9:28)) || ...\n                ~strcmp(request.id, candidate(30:61)), return; end")
source = source.replace("'armId', '', 'faulted', faulted, 'moves', moves", "'armId', '', 'faulted', faulted, 'moves', moves")
start = source.index("            elseif strcmp(request.command, 'arm')")
end = source.index("            elseif strcmp(request.command, 'move_once')", start)
source = source[:start] + r"""            elseif any(strcmp(request.command, {'arm', 'configure'}))
                mesz_jog_fields(request.parameters, {'axis', 'stepUm', 'objectiveUm', 'fastZUm'});
                mesz_jog_preflight(snapshot);
                if state.faulted, error('MESZ:Fault', 'Session fault requires review; not cleared by configure/arm.'); end
                axis = request.parameters.axis;
                step = request.parameters.stepUm;
                if ~ischar(axis) || ~any(strcmp(axis, {'objective', 'fastz'})) || ...
                        ~mesz_jog_number(step) || ~any(abs(step-[0.1 0.5 1 5 10 15 20 50]) < 1e-8)
                    error('MESZ:Axis', 'Unsupported axis or step.');
                end
                names = {'objectiveUm', 'fastZUm'};
                for index = 1:numel(names)
                    name = names{index};
                    if ~mesz_jog_number(request.parameters.(name)) || abs(request.parameters.(name)-snapshot.summary.(name)) > 1e-6
                        error('MESZ:Changed', 'Native positions changed; refresh before configure/arm.');
                    end
                end
                if strcmp(request.command, 'configure')
                    state = mesz_jog_disarmed(state);
                    if strcmp(axis, 'objective')
                        if ~snapshot.summary.objectiveModeSelected
                            error('MESZ:Mode', 'Select Objective mode in MES first; no native mode is changed automatically.');
                        end
                        if abs(step-snapshot.summary.stepUm) > 1e-8
                            popup = snapshot.stepControl;
                            callback = get(popup, 'Callback');
                            mesz_jog_validate_callback(callback, '@(src,ev)obj.popupZStep_Callback(src)');
                            labels = get(popup, 'String');
                            if ischar(labels), labels = cellstr(labels); end
                            values = cellfun(@(label) str2double(regexp(label, '\d+(?:\.\d+)?', 'match', 'once')), labels);
                            selection = find(abs(values-step) < 1e-8);
                            if numel(selection) ~= 1, error('MESZ:Step', 'Native step choice is ambiguous.'); end
                            state.faulted = true;
                            mesz_jog_write(fullfile(state.directory, ['configure_' request.id '.json']), struct('axis', axis, 'stepUm', step, 'status', 'outcome_unknown'));
                            beforeApply = mesz_jog_inspect();
                            mesz_jog_preflight(beforeApply);
                            if ~mesz_jog_same(beforeApply, snapshot), error('MESZ:Changed', 'State changed before step callback.'); end
                            set(popup, 'Value', selection);
                            feval(callback, popup, []);
                            fresh = mesz_jog_inspect();
                            if abs(fresh.summary.stepUm-step) > 1e-8 || ...
                                    abs(fresh.summary.objectiveUm-snapshot.summary.objectiveUm) > 0.051 || ...
                                    abs(fresh.summary.fastZUm-snapshot.summary.fastZUm) > 0.051
                                error('MESZ:Configure', 'Unexpected axis response to objective step setting.');
                            end
                            state.faulted = false;
                            mesz_jog_write(fullfile(state.directory, ['configure_' request.id '_result.json']), struct('status', 'verified_display'));
                        end
                    end
                    state.activeAxis = axis;
                    state.jogStepUm = step;
                    reply.ok = true;
                    reply.message = 'Target axis and step configured, jogging disabled. FastZ step is software-only; native handwheel mode unchanged.';
                else
                    if ~strcmp(axis, state.activeAxis) || abs(step-state.jogStepUm) > 1e-8
                        error('MESZ:Axis', 'Apply the selected axis/step before enabling jogging.');
                    end
                    if strcmp(axis, 'objective') && (~snapshot.summary.objectiveModeSelected || abs(snapshot.summary.stepUm-step) > 1e-8)
                        error('MESZ:Step', 'Native objective mode/step changed. Reconfigure.');
                    end
                    mesz_jog_check_envelope(state, snapshot.summary, 0);
                    state.armId = request.id;
                    state.armExpires = nowSeconds+120;
                    state.armedSnapshot = snapshot;
                    reply.ok = true;
                    reply.message = 'Enabled for the selected axis only; no automatic movements.';
                end
""" + source[end:]
source = source.replace("mesz_jog_fields(request.parameters, {'armId', 'direction'});", "mesz_jog_fields(request.parameters, {'armId', 'direction', 'axis'});\n                mesz_jog_preflight(snapshot);")
source = source.replace("if state.faulted || isempty(state.armId) || nowSeconds > state.armExpires || ...", "if state.faulted || ~ischar(request.parameters.axis) || ~strcmp(request.parameters.axis, state.activeAxis) || ...\n                        isempty(state.armId) || nowSeconds > state.armExpires || ...")
source = source.replace('deltaExpected = signValue*current.summary.stepUm;', "deltaExpected = signValue*state.jogStepUm;\n                if strcmp(state.activeAxis, 'objective') && abs(current.summary.stepUm-state.jogStepUm) > 1e-8\n                    error('MESZ:Step', 'Native objective step changed.');\n                end")
source = source.replace("                selectedControl = mesz_jog_inspect(direction);\n                if ~isequal(selectedControl.summary, current.summary), error('MESZ:Changed', 'Native state changed.'); end", "                selectedControl = current;\n                if strcmp(state.activeAxis, 'objective'), selectedControl = mesz_jog_inspect(direction); end\n                if ~isequal(selectedControl.summary, current.summary), error('MESZ:Changed', 'Native state changed.'); end")
source = source.replace("trial = struct('attempted', true, 'direction', direction", "trial = struct('attempted', true, 'axis', state.activeAxis, 'direction', direction")
source = source.replace("'axis', state.activeAxis, 'direction', direction, 'before'", "'axis', state.activeAxis, 'direction', direction, 'requestedStepUm', state.jogStepUm, 'before'")
source = source.replace("                feval(selectedControl.callback, selectedControl.button, []);", "                mesz_jog_preflight(beforeDispatch);\n                if strcmp(state.activeAxis, 'objective')\n                    feval(selectedControl.callback, selectedControl.button, []);\n                else\n                    mesz_jog_apply_fastz(current, deltaExpected);\n                end")
old = """                    delta = observed.summary.objectiveUm-current.summary.objectiveUm;
                    if abs(observed.summary.fastZUm-current.summary.fastZUm) > 0.05 || ...
                            abs(delta) > abs(deltaExpected)+0.15
                        error('MESZ:Response', 'Unexpected display response; session faulted.');
                    end"""
new = """                    objectiveDelta = observed.summary.objectiveUm-current.summary.objectiveUm;
                    fastZDelta = observed.summary.fastZParsedUm-current.summary.fastZParsedUm;
                    if strcmp(state.activeAxis, 'objective')
                        delta = objectiveDelta; otherDelta = fastZDelta;
                    else
                        delta = fastZDelta; otherDelta = objectiveDelta;
                    end
                    if abs(otherDelta) > 0.051 || abs(delta) > abs(deltaExpected)+0.15 || ...
                            abs((observed.summary.sumUm-current.summary.sumUm)-deltaExpected) > abs(deltaExpected)+0.15
                        error('MESZ:Response', 'Unexpected selected/unselected axis or Sum response; session faulted.');
                    end"""
if source.count(old) != 1: raise RuntimeError('Movement validation source drift.')
source = source.replace(old, new)
source = source.replace('if abs(delta-deltaExpected) > tolerance', 'if abs(delta-deltaExpected) > tolerance || ...\n                        abs((observed.summary.sumUm-current.summary.sumUm)-deltaExpected) > tolerance || ~observed.summary.idleUi')
source = source.replace("trial.status = 'expected_objective_display_step_observed';", "trial.status = 'expected_selected_axis_display_step_observed';")
source = source.replace("'One native step completed at display level. Ready for the next deliberate click.'", "'Selected-axis display step observed; other axis unchanged. Hardware/encoder completion is not independently verified.'")
source = source.replace("        reply.moves = state.moves;", "        reply.moves = state.moves;\n        reply.activeAxis = state.activeAxis;\n        reply.jogStepUm = state.jogStepUm;")
start = source.index('function mesz_jog_check_envelope(state, display, delta)')
end = source.index('function mesz_jog_validate_callback', start)
source = source[:start] + """function mesz_jog_check_envelope(state, display, delta)
    if strcmp(state.activeAxis, 'objective')
        low = max(display.objectiveGuiMinUm, state.originUm-state.travelUm);
        high = min(display.objectiveGuiMaxUm, state.originUm+state.travelUm);
        position = display.objectiveUm;
    else
        low = max(-1000, display.fastZGuiMinUm); high = min(1000, display.fastZGuiMaxUm);
        position = display.fastZParsedUm;
    end
    if ~isfinite(position+delta) || position+delta < low || position+delta > high
        error('MESZ:Envelope', 'Selected-axis target exceeds its distinct permitted travel envelope.');
    end
end

""" + source[end:]
# Software objective-origin adoption must not be used to expand AO bounds.
source = source.replace("                fresh = mesz_jog_inspect();\n                names = {'objectiveUm', 'fastZUm', 'stepUm'};", "                fresh = mesz_jog_inspect();\n                mesz_jog_preflight(fresh);\n                if ~strcmp(state.activeAxis, 'objective'), error('MESZ:Axis', 'Software travel-window adoption is objective-only.'); end\n                names = {'objectiveUm', 'fastZUm', 'stepUm'};")
(ROOT/'matlab/start_mes_z_control.template.m').write_text(source, encoding='utf-8')
print('Generated project-only protocol v4 Objective/FastZ bridge; no live code or hardware changed.')
