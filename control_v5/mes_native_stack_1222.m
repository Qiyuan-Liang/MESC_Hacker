% Mandatory: Do not modify ANY existing MES program, code, or installation file.
% Existing MES only; one event wait for finite native stack completion.
% No polling timer/foreground loop, path or
% settings changes, vendor callback replacement, direct hardware/file writes.
% Explicit operator-approved finite Match FOV run only. No approval restoration,
% no illumination setters and no inherited dark-test authorization.
% Reuse the existing MES raster and Z sequencer. Never copy or dispose of a task.
meslive_dispatch(mesz5RequestFile);

function meslive_dispatch(requestFile)
    persistent S;
    root=fileparts(mfilename('fullpath'));
    request=jsondecode(fileread(requestFile));
    folder=fileparts(requestFile);
    if ~startsWith(folder,[fullfile(root,'runtime') filesep]) || ...
            ~ischar(request.id)||isempty(regexp(request.id,'^[a-f0-9]{32}$','once'))
        error('MESZ5:Request','Invalid project request.');
    end
    resultFile=fullfile(folder,'reply.json');
    if isfile(resultFile)||isfile(fullfile(folder,'consumed.json'))
        error('MESZ5:Replay','Request already consumed; no action repeated.');
    end
    reply=struct('id',request.id,'ok',false,'attempted',false,'error','','snapshot',struct());
    try
        age=seconds(datetime('now','TimeZone','UTC')-datetime(request.createdAt,'ConvertFrom','posixtime','TimeZone','UTC'));
        if age<0||age>15,error('MESZ5:Expired','Expired request; no action.');end
        write_new(fullfile(folder,'consumed.json'),struct('id',request.id,'command',request.command));
        opening=ismember(request.command,{'connect','inspect_readiness'});
        if opening
            if isempty(which('Singleton')) || ~Singleton.exists('Task_SM')
                error('MESLIVE:NotRunning','Start MES in the existing MATLAB session and wait for it to finish initializing.');
            end
            require_ao2p();
        end
        % One event wait replaces repeated COM status calls during a stack.
        % No timer, callback replacement, task copy or native setting change.
        if strcmp(request.command,'wait_native_stack')
            if isempty(S)||~isfield(request,'token')||~strcmp(request.token,S.token)|| ...
                    isempty(S.pending)||~strcmp(S.pending.command,'start_stack')|| ...
                    ~isfield(request.parameters,'operationId')||~strcmp(request.parameters.operationId,S.pending.id)
                error('MESLIVE:NativeCompletion','No exact owned native stack is available to wait for.');
            end
            if ~isgraphics(S.figure)||~Singleton.exists('Task_SM'),error('MESLIVE:NotRunning','MES closed during the stack.');end
            sm=Singleton.getInstance('Task_SM');require_completion_event(sm);
            if ~isequal(stored(sm,'state'),TaskStates.Stopped)
                active=stored(sm,'activeTask');
                if ~isequal(active,S.task)&&~isequal(active,stored(S.task,'secondaryTask'))
                    S.uncertain=true;error('MESZ5:TaskChanged','Native stack owner changed before completion wait.');
                end
                try,waitfor(sm,'state',TaskStates.Stopped);
                catch failure,S.uncertain=true;rethrow(failure);end
            end
        end
        [snap,ctx]=snapshot(opening,S);
        if opening
            require_completion_event(ctx.sm);
            reply.nativeCompletionMode='event_wait';
        end
        if opening && isempty(ctx.stack)
            error('MESLIVE:StackTask','MES has not made its Z-stack task available. Stop Live or recording and reselect AO Z-stack scan in MES.');
        end
        if opening && snap.stopped
            native_capture_task(ctx,snap);
            t=native_stack_task(ctx);g=stack_geometry(t);
            if g.average~=snap.hardwareMode.displayAverage||norm(g.normal(:)-[0;0;1])>1e-8
                error('MESLIVE:NativeStackSettings','Check that the native Z stack is axis-aligned and its averaging matches Display average.');
            end
        end
        if strcmp(request.command,'inspect_readiness')
            if ~isempty(S),reply.pending=public_pending(S.pending);reply.uncertain=S.uncertain;end
        elseif strcmp(request.command,'connect')
            if ~snap.stopped,error('MESZ5:Busy','Stop Live or recording in MES before running Match FOV.');end
            if ~isempty(S),S=update_pending(S,snap,ctx,root);end
            if ~isempty(S) && (~isempty(S.pending)||S.uncertain)
                error('MESZ5:Pending','Existing operation unresolved; use status, not a new connection.');
            end
            if isempty(S) || (~isempty(S)&&isempty(S.pending)&&~S.uncertain&&isempty(S.restoreStack)&&snap.stopped)
                S=struct('token',strrep(char(java.util.UUID.randomUUID()),'-',''), ...
                    'figure',ctx.figure,'origin',snap.objectiveUm,'pending',[], ...
                    'uncertain',false,'task',[],'nativeStack',ctx.stack,'nativeRaster',[], ...
                    'lastResult',[],'preparedStack',[],'restoreStack',[]);
            end
            reply.token=S.token;reply.originUm=S.origin;
        else
            if isempty(S)||~isfield(request,'token')||~strcmp(request.token,S.token)||~isequal(S.figure,ctx.figure)
                error('MESZ5:Connection','Connection identity changed. Connect again.');
            end
            if ismember(request.command,{'status','wait_native_stack'})
                S=update_pending(S,snap,ctx,root);
            elseif strcmp(request.command,'accept_external_pose')
                [S,reply.externalRecovery]=accept_external_pose(S,snap,ctx,request.parameters,folder);
            elseif strcmp(request.command,'detach')
                if ~isempty(S.pending)||S.uncertain||~isempty(S.restoreStack),error('MESZ5:Pending','Cannot detach an unresolved operation or native stack configuration.');end
                S=[];reply.ok=true;reply.snapshot=snap;write_new(resultFile,reply);return;
            else
                if strcmp(request.command,'stop')
                    error('MESLIVE:CancelCapture','Let the current native frame finish. No new frame or movement will be sent after cancellation.');
                else
                    if S.uncertain||~isempty(S.pending),error('MESZ5:Pending','Wait for the previous operation; uncertain outcomes cannot be replayed.');end
                    if ~snap.stopped,error('MESZ5:Busy','MES task is not Stopped or is not our Live operation.');end
                    if ~ismember(request.command,{'inspect_profile','authorize_run','focus','capture','prepare_stack','start_stack','restore_stack_settings'})
                        error('MESLIVE:Scope','Only scoped focus and frame capture are supported.');
                    end
                    if ~isempty(S.restoreStack)&&~strcmp(request.command,'restore_stack_settings')
                        error('MESLIVE:NativeStackSettings','The finished stack settings must be restored before another command.');
                    end
                    if ~ismember(request.command,{'authorize_run','inspect_profile','restore_stack_settings'}),check_run(S,snap,ctx);end
                    expected=request.expected;
                    if abs(expected.objectiveUm-snap.objectiveUm)>0.051||abs(expected.fastZUm-snap.fastZUm)>0.051
                        error('MESZ5:Changed','Focus changed outside Python. Read fresh position before another action.');
                    end
                    check_objective(S,snap,snap.objectiveUm);
                    switch request.command
                        case 'inspect_profile'
                            % Stored native task settings only; no callbacks,
                            % setters, device getters, acquisition or movement.
                            reply.profileJSON=jsonencode(capture_profile(ctx));
                        case 'authorize_run'
                            if isfield(S,'approval'),error('MESLIVE:Renewal','Run already enrolled; no renewal or recentering.');end
                            p=request.parameters;
                            number(p.maximumDeltaUm);number(p.captureBudget);number(p.maximumStepUm);
                            number(p.objectiveOriginUm);number(p.aoOriginUm);number(p.expiresAtUnix);
                            if ~strcmp(p.scope,'supervised_match_fov')||~ismember(p.axis,{'objective','ao'})|| ...
                                    p.maximumDeltaUm<=0||p.maximumDeltaUm>200||p.captureBudget<1||p.captureBudget>61|| ...
                                    p.captureBudget~=floor(p.captureBudget)||p.maximumStepUm<=0||p.maximumStepUm>4|| ...
                                    abs(p.objectiveOriginUm-snap.objectiveUm)>.051||abs(p.aoOriginUm-snap.fastZUm)>.051
                                error('MESLIVE:Approval','Invalid approved axis, origin, travel or capture budget.');
                            end
                            remaining=p.expiresAtUnix-posixtime(datetime('now','TimeZone','UTC'));
                            if remaining<=0||remaining>1801,error('MESLIVE:Expiry','Current run clearance must expire within 30 minutes.');end
                            profile=capture_profile(ctx);
                            if ~strcmp(jsonencode(profile),p.expectedProfileJSON)
                                error('MESLIVE:Profile','Acquisition profile differs from the explicitly approved plan.');
                            end
                            globalObjective=snap.objectiveUm;globalAO=snap.fastZUm;
                            if isfield(p,'globalObjectiveOriginUm')&&isfield(p,'globalAOOriginUm')
                                number(p.globalObjectiveOriginUm);number(p.globalAOOriginUm);
                                globalObjective=p.globalObjectiveOriginUm;globalAO=p.globalAOOriginUm;
                            end
                            if abs(snap.objectiveUm-globalObjective)>200||abs(snap.fastZUm-globalAO)>200
                                error('MESLIVE:GlobalBounds','Focus exceeds the original operator-approved 200 um envelope.');
                            end
                            maximumRestarts=0;
                            if isfield(p,'maximumExternalRestarts'),number(p.maximumExternalRestarts);maximumRestarts=p.maximumExternalRestarts;end
                            if maximumRestarts<0||maximumRestarts>2||maximumRestarts~=floor(maximumRestarts)
                                error('MESLIVE:RecoveryLimit','Use zero to two explicitly allowed external-move recoveries.');
                            end
                            S.approval=struct('axis',p.axis,'objectiveOrigin',snap.objectiveUm, ...
                                'aoOrigin',snap.fastZUm,'maximumDelta',p.maximumDeltaUm, ...
                                'globalObjectiveOrigin',globalObjective,'globalAOOrigin',globalAO, ...
                                'maximumStep',p.maximumStepUm,'captureBudget',p.captureBudget, ...
                                'captures',0,'expires',now+remaining/86400,'profile',profile,'pmtOff',snap.pmtOff);
                            S.approval.maximumExternalRestarts=maximumRestarts;S.approval.externalRestarts=0;
                            reply.approval=S.approval;
                        case 'focus'
                            axis=request.parameters.axis;delta=request.parameters.deltaUm;
                            number(delta);if abs(delta)<0.0999||abs(delta)>50.00001||abs(delta*10-round(delta*10))>1e-7
                                error('MESZ5:Step','Use a nonzero 0.1..50 um step in 0.1 um increments.');
                            end
                            if strcmp(axis,'objective')
                                h=control(ctx.figure,'vfAbsoluteObjective','edit',true);target=snap.objectiveUm+delta;
                                check_objective(S,snap,target);
                                expectedText='@(src,ev)obj.vfAbsoluteObjective_Callback(src)';
                            elseif strcmp(axis,'ao')
                                h=control(ctx.figure,'vfAbsoluteFastZ','edit',true);target=snap.fastZUm+delta;
                                if target<snap.fastZMinUm||target>snap.fastZMaxUm,error('MESZ5:Bounds','FastZ target outside native/user bounds.');end
                                expectedText='@(src,ev)obj.vfAbsoluteFastZ_Callback(src)';
                            else,error('MESZ5:Axis','Explicit objective or ao axis required.');end
                            if ~strcmp(axis,S.approval.axis)||abs(delta)>S.approval.maximumStep+.00001
                                error('MESLIVE:Axis','Focus axis or step differs from accepted run.');
                            end
                            if strcmp(axis,'objective'),origin=S.approval.objectiveOrigin;else,origin=S.approval.aoOrigin;end
                            if abs(target-origin)>S.approval.maximumDelta+.00001
                                error('MESLIVE:Bounds','Target outside accepted run envelope.');
                            end
                            if strcmp(axis,'objective'),globalOrigin=S.approval.globalObjectiveOrigin;else,globalOrigin=S.approval.globalAOOrigin;end
                            if abs(target-globalOrigin)>200,error('MESLIVE:GlobalBounds','Target exceeds original operator-approved focus envelope.');end
                            widget=getappdata(h,'objdata');data=builtin('struct',widget);
                            callback(data.callback,expectedText,'FocusingPanel','AOFocusingPanelGUI.p');
                            if ~strcmp(get(h,'Callback'),'valuefield_callback(getappdata(gcbo, ''objdata''), ''edit'')')
                                error('MESZ5:Widget','Native edit wrapper changed.');
                            end
                            S.preparedStack=[];S.uncertain=true;reply.attempted=true;
                            write_new(fullfile(folder,'attempt.json'),struct('before',snap,'axis',axis,'targetUm',target));
                            set(h,'String',sprintf('%.17g',target));valuefield_callback(widget,'edit');
                            S.pending=struct('kind','focus','id',request.id,'axis',axis,'targetUm',target, ...
                                'before',snap,'started',now,'observations',0);
                        case 'capture'
                            if S.approval.captures>=S.approval.captureBudget,error('MESLIVE:Budget','Accepted plane budget exhausted.');end
                            [t,raster]=native_capture_task(ctx,snap);
                            [baselineUnit,baselinePool,baselineReason,baselineResult]=result_identity(t);
                            opDir=fullfile(root,'runtime',['operation_' request.id]);mkdir(opDir);
                            plan=struct('requested',struct('layers',1),'acquisition','native_raster_capture', ...
                                'averageFrames',snap.hardwareMode.displayAverage);
                            write_new(fullfile(folder,'attempt.json'),struct('before',snap,'plan',plan));
                            S.task=t;S.nativeRaster=raster;
                            S.pending=struct('kind','acquisition','id',request.id,'directory',opDir, ...
                                'before',snap,'started',now,'command','capture','plan',plan, ...
                                'baselineUnit',baselineUnit,'baselinePool',baselinePool, ...
                                'baselineReason',baselineReason,'baselineResult',baselineResult, ...
                                'observedRunning',false,'finishCurrentOnCancel',true);
                            S.uncertain=true;reply.attempted=true;
                            S.approval.captures=S.approval.captures+1;
                            accepted=t.startCapture();
                            if ~isequal(accepted,true),error('MESZ5:Accepted','Native Capture did not acknowledge true; reconcile without retry.');end
                            S.pending.observedRunning=true;S.uncertain=false;
                        case 'prepare_stack'
                            [t,~]=native_stack_task(ctx);
                            p=request.parameters;before=stack_geometry(t);p.average=snap.hardwareMode.displayAverage;
                            check_stack_plan(p,S.approval,snap,before);
                            S.preparedStack=struct('id',request.id,'requested',p,'source',before);
                            reply.preparedPlan=S.preparedStack;
                        case 'start_stack'
                            [t,raster]=native_stack_task(ctx);plan=S.preparedStack;
                            start=control(ctx.figure,'btnStartStop','pushbutton',true);
                            if ~strcmpi(strtrim(get(start,'String')),'Start Z-stack')
                                error('MESLIVE:NativeStackSettings','The native Start Z-stack control is unavailable.');
                            end
                            if isempty(plan)||~strcmp(request.parameters.planId,plan.id)||~isequaln(stack_geometry(t),plan.source)
                                error('MESLIVE:NativeStackSettings','Native stack or prepared request changed before Start.');
                            end
                            p=plan.requested;check_stack_plan(p,S.approval,snap,plan.source);
                            [baselineUnit,baselinePool,baselineReason,baselineResult]=result_identity(t);
                            opDir=fullfile(root,'runtime',['operation_' request.id]);mkdir(opDir);
                            write_new(fullfile(folder,'attempt.json'),struct('before',snap,'plan',plan));
                            S.uncertain=true;reply.attempted=true;
                            if strcmp(p.axis,'ao'),mode=ZStackModes.Fast;else,mode=ZStackModes.Slow;end
                            apply_stack_search(t,p.stepUm,p.layers,mode,false,p.startSumZUm);
                            plan.effective=stack_geometry(t);
                            g=plan.effective;
                            if abs(g.firstCenter(3)-p.startSumZUm)>.000001||abs(g.step-p.stepUm)>1e-8||g.layers~=p.layers||~isequal(g.mode,mode)||g.autoZ|| ...
                                    ~same_stack_profile(g,plan.source)||~isequal(capture_profile(ctx),S.approval.profile)
                                error('MESLIVE:NativeStackSettings','MES did not accept the exact stack geometry and profile. Review the native settings.');
                            end
                            configured=snapshot(false,S);
                            if abs(configured.objectiveUm-snap.objectiveUm)>.051||abs(configured.fastZUm-snap.fastZUm)>.051
                                error('MESLIVE:NativeStackSettings','Focus changed during native stack configuration.');
                            end
                            S.task=t;S.nativeRaster=raster;S.preparedStack=[];
                            S.restoreStack=struct('operationId',request.id,'source',plan.source,'effective',g);
                            S.pending=struct('kind','acquisition','id',request.id,'directory',opDir, ...
                                'before',snap,'started',now,'command','start_stack','plan',plan, ...
                                'baselineUnit',baselineUnit,'baselinePool',baselinePool,'baselineReason',baselineReason, ...
                                'baselineResult',baselineResult,'observedRunning',false,'finishCurrentOnCancel',true);
                            S.approval.captures=S.approval.captures+p.layers;
                            accepted=t.start();
                            if ~isequal(accepted,true),error('MESZ5:Accepted','Native Z stack start is unresolved. Review MES before proceeding.');end
                            S.pending.observedRunning=true;S.uncertain=false;
                        case 'restore_stack_settings'
                            r=S.restoreStack;
                            if isempty(r)||isempty(S.lastResult)||~strcmp(request.parameters.operationId,r.operationId)||~strcmp(S.lastResult.id,r.operationId)
                                error('MESLIVE:NativeStackSettings','No exact stopped stack has settings to restore.');
                            end
                            [t,~]=native_stack_task(ctx);g=stack_geometry(t);
                            if ~isequal(S.nativeStack,t)||~matches_configured_stack(g,r.effective,true)|| ...
                                    ~isequal(capture_profile(ctx),S.approval.profile)
                                error('MESLIVE:NativeStackSettings','Native stack settings changed after acquisition. Review the saved settings report.');
                            end
                            write_new(fullfile(folder,'attempt.json'),r);reply.attempted=true;S.uncertain=true;
                            b=r.source;apply_stack_search(t,b.step,b.layers,b.mode,b.autoZ,b.firstCenter(3));
                            after=snapshot(false,S);
                            if ~matches_configured_stack(stack_geometry(t),b,false)|| ...
                                    ~isequal(capture_profile(ctx),S.approval.profile)|| ...
                                    abs(after.objectiveUm-snap.objectiveUm)>.051||abs(after.fastZUm-snap.fastZUm)>.051
                                error('MESLIVE:NativeStackSettings','MES did not restore the original stack configuration. Review the saved settings report.');
                            end
                            S.restoreStack=[];S.uncertain=false;reply.stackSettingsRestored=true;
                        otherwise,error('MESZ5:Command','Unsupported command.');
                    end
                end
                [snap,ctx]=snapshot(false,S);
                S=update_pending(S,snap,ctx,root);
            end
        end
        reply.ok=true;reply.snapshot=snap;
        if ~isempty(S)
            reply.originUm=S.origin;reply.pending=public_pending(S.pending);reply.uncertain=S.uncertain;
            reply.lastResult=S.lastResult;
        end
    catch failure
        if exist('snap','var')&&isfield(snap,'objectiveUm'),reply.snapshot=snap;end
        reply.error=[failure.identifier ': ' failure.message];
        if ~isempty(S),reply.uncertain=S.uncertain;reply.pending=public_pending(S.pending);end
    end
    write_new(resultFile,reply);
end

function [S,evidence]=accept_external_pose(S,s,c,p,folder)
    % Project bookkeeping only: no callback, task start, setter or motion.
    if ~isfield(S,'approval')||~isfield(S.approval,'maximumExternalRestarts')|| ...
            S.approval.externalRestarts>=S.approval.maximumExternalRestarts||now>S.approval.expires
        error('MESLIVE:Recovery','No remaining explicit external-move recovery allowance.');
    end
    if ~s.stopped,error('MESLIVE:RecoveryBusy','Native task is not quiescent.');end
    number(p.objectiveUm);number(p.fastZUm);
    if abs(s.objectiveUm-p.objectiveUm)>.051||abs(s.fastZUm-p.fastZUm)>.051
        error('MESLIVE:RecoveryChanged','Focus changed after stability observations; do not restart.');
    end
    a=S.approval;
    if s.objectiveUm<s.objectiveMinUm||s.objectiveUm>s.objectiveMaxUm||s.fastZUm<s.fastZMinUm||s.fastZUm>s.fastZMaxUm
        error('MESLIVE:RecoveryBounds','Focus exceeds native bounds; no restart.');
    end
    if abs(s.objectiveUm-a.globalObjectiveOrigin)>200.051||abs(s.fastZUm-a.globalAOOrigin)>200.051|| ...
            s.pmtOff~=a.pmtOff||~isequal(capture_profile(c),a.profile)
        error('MESLIVE:RecoveryProfile','Original bounds or frozen acquisition profile changed.');
    end
    if strcmp(a.axis,'objective'),selected=s.objectiveUm;origin=a.objectiveOrigin;else,selected=s.fastZUm;origin=a.aoOrigin;end
    if abs(selected-origin)>a.maximumDelta+.051,error('MESLIVE:RecoveryBounds','Selected axis exceeds original run envelope.');end
    if ~isequal(S.nativeStack,c.stack)||(~isempty(S.task)&&~known_capture_handoff(S,c))
        error('MESLIVE:RecoveryTask','Native task identity changed; operator reconciliation required.');
    end
    discarded='';
    if ~isempty(S.pending)
        q=S.pending;
        if ~strcmp(q.kind,'acquisition')||~strcmp(q.command,'capture')|| ...
                ~isfield(q,'externalFocusChangeObserved')||~q.externalFocusChangeObserved|| ...
                ~isfield(q,'nativeCaptureFinished')||~q.nativeCaptureFinished
            error('MESLIVE:RecoveryUnknown','A pending/unknown command cannot be restarted.');
        end
        terminal=fullfile(q.directory,'terminal.json');
        if ~isfile(terminal),error('MESLIVE:RecoveryResult','No exact completed capture result.');end
        r=jsondecode(fileread(terminal));actual=stored(S.task,'result');
        identified=~isempty(r.imageFile)&&isfile(r.imageFile);
        if ~strcmp(r.id,q.id)||~r.finished||~isempty(r.error)||~identified|| ...
                ~isequal(stored(actual,'stopReason'),Kpm2StopReasons.Finished)
            error('MESLIVE:RecoveryResult','Owned capture completion is not verified.');
        end
        write_new(fullfile(q.directory,'discarded_external_motion.json'),struct('id',q.id,'reason','External focus motion; frame excluded from matching'));
        discarded=q.id;S.lastResult=struct('id',q.id,'finished',false,'discarded',true,'status','discarded_external_motion');
        S.pending=[];S.task=[];S.nativeRaster=[];S.uncertain=false;
    elseif S.uncertain
        error('MESLIVE:RecoveryUnknown','An unknown command outcome cannot be cleared by external-move recovery.');
    end
    evidence=struct('before',a,'objectiveUm',s.objectiveUm,'fastZUm',s.fastZUm,'discardedCapture',discarded,'hardwareCommandSent',false);
    write_new(fullfile(folder,'external_pose_ack.json'),evidence);
    % Only the inactive-axis hold follows the operator's confirmed position.
    % Selected/global origins, limits, capture counters and expiry never reset.
    if strcmp(a.axis,'objective'),S.approval.aoOrigin=s.fastZUm;else,S.approval.objectiveOrigin=s.objectiveUm;end
    S.approval.externalRestarts=a.externalRestarts+1;
end

function p=capture_profile(c)
    if isempty(c.stack),error('MESLIVE:Profile','Native stack/raster source unavailable.');end
    z=stored(c.stack,'zStackParams');r=stored(c.stack,'secondaryTask');rp=stored(r,'params');
    p=struct('channels',{stored(stored(rp,'channels'),'value')}, ...
        'shutters',{stored(stored(rp,'shutters'),'value')}, ...
        'average',stored(stored(rp,'average'),'value'),'speed',stored(stored(rp,'speedSetting'),'value'), ...
        'deviceStart',stored(z,'deviceValuesStart'),'deviceIntermediate',stored(z,'deviceValuesInterm'), ...
        'deviceStop',stored(z,'deviceValuesStop'));
    if ~plain(p,0)||~isequal(p.deviceStart,p.deviceIntermediate)||~isequal(p.deviceStart,p.deviceStop)
        error('MESLIVE:Profile','Unsupported or variable native device/intensity profiles.');
    end
end

function check_run(S,s,c)
    require_ao2p();
    if ~isfield(S,'approval')||now>S.approval.expires,error('MESLIVE:Approval','No current explicit run approval.');end
    if ~isequal(S.nativeStack,c.stack),error('MESZ5:TaskChanged','Native stack source changed; reopen Match FOV.');end
    p=S.approval;
    if abs(s.objectiveUm-p.globalObjectiveOrigin)>200.051||abs(s.fastZUm-p.globalAOOrigin)>200.051
        error('MESLIVE:GlobalBounds','Focus outside original operator-approved 200 um envelope.');
    end
    if strcmp(p.axis,'objective')
        selected=s.objectiveUm;origin=p.objectiveOrigin;inactive=s.fastZUm;fixed=p.aoOrigin;
    else
        selected=s.fastZUm;origin=p.aoOrigin;inactive=s.objectiveUm;fixed=p.objectiveOrigin;
    end
    if abs(selected-origin)>p.maximumDelta+.051||abs(inactive-fixed)>.051
        error('MESLIVE:Bounds','Focus outside approved selected-axis envelope or inactive axis changed.');
    end
    if s.pmtOff~=p.pmtOff||~isequal(capture_profile(c),p.profile)
        error('MESLIVE:ProfileChanged','Native acquisition profile changed; stop without substitution or retry.');
    end
end

function [s,c]=snapshot(requireStackPage,S)
    figs=findall(groot,'Type','figure');found=gobjects(0);
    for k=1:numel(figs)
        if ~isempty(regexp(get(figs(k),'Name'),'^MES v8','once')),found(end+1)=figs(k);end %#ok<AGROW>
    end
    if isempty(found) && (isempty(which('Singleton')) || ~Singleton.exists('Task_SM'))
        error('MESLIVE:NotRunning','Start MES in the existing MATLAB session and wait for it to finish initializing.');
    end
    if numel(found)~=1,error('MESZ5:Figure','Require one existing MES.');end
    focusScope=found;
    if requireStackPage,focusScope=stack_focus_panel(found);end
    if ~Singleton.exists('Task_SM'),error('MESZ5:State','No existing Task_SM.');end
    c=struct('figure',found,'sm',Singleton.getInstance('Task_SM'),'stack',[]);
    validator=stored(c.sm,'validatorTask');
    if strcmp(class(validator),'AOZStackTask'),c.stack=validator;end
    if isempty(c.stack)
        active=stored(c.sm,'activeTask');if strcmp(class(active),'AOZStackTask'),c.stack=active;end
    end
    o=control(focusScope,'vfAbsoluteObjective','edit',false);a=control(focusScope,'vfAbsoluteFastZ','edit',false);
    ow=builtin('struct',getappdata(o,'objdata'));aw=builtin('struct',getappdata(a,'objdata'));
    state=stored(c.sm,'state');
    mode=mes_match_mode();
    s=struct('objectiveUm',get(o,'Value'),'fastZUm',get(a,'Value'), ...
        'sumUm',str2double(get(control(focusScope,'labelSumAbsolute','text',false),'String')), ...
        'objectiveMinUm',ow.min,'objectiveMaxUm',ow.max,'fastZMinUm',max(-1000,aw.min), ...
        'fastZMaxUm',min(1000,aw.max),'stopped',isequal(state,TaskStates.Stopped), ...
        'state',char(state),'pmtOff',strcmp(strtrim(get(control(found,'labelPMTInfo','text',false),'String')),'PMT is OFF'), ...
        'fastFocusSelected',false,'figureName',get(found,'Name'),'hardwareMode',mode, ...
        'matlabPid',feature('getpid'));
    r=findall(found,'Type','uicontrol','Tag','rlModes');
    for k=1:numel(r)
        if visible(r(k))&&strcmp(get(r(k),'String'),'FastZ')&&get(r(k),'Value')==1,s.fastFocusSelected=true;end
    end
    values=[s.objectiveUm s.fastZUm s.objectiveMinUm s.objectiveMaxUm s.fastZMinUm s.fastZMaxUm];
    s.focusReadbackCoherent=isfinite(s.sumUm)&&abs(s.sumUm-s.objectiveUm-s.fastZUm)<=0.151;
    movingStack=false;
    if isequal(state,TaskStates.Running)&&~isempty(S)&&~isempty(S.pending)&& ...
            strcmp(S.pending.command,'start_stack')&&S.pending.observedRunning
        active=stored(c.sm,'activeTask');
        movingStack=isequal(active,S.task)||isequal(active,stored(S.task,'secondaryTask'));
    end
    if ~all(isfinite(values))||(~s.focusReadbackCoherent&&~movingStack)
        error('MESZ5:Readback','Incoherent focus readback.');
    end
end

function [t,raster]=native_stack_task(c)
    if isempty(c.stack)||~Singleton.exists('DefaultAO')
        error('MESLIVE:NativeStackSettings','Open AO Z-stack scan in idle AO 2P mode.');
    end
    ao=Singleton.getInstance('DefaultAO');t=stored(ao,'zStackTask');raster=stored(ao,'rasterScanTask');
    if ~isequal(t,c.stack)||~isequal(t,stored(c.sm,'validatorTask'))||~isempty(stored(t,'evalAtEnd'))
        error('MESLIVE:NativeStackSettings','Native Z-stack task or custom end action differs. Review the AO Z-stack tab in MES.');
    end
end

function g=stack_geometry(t)
    p=stored(t,'zStackParams');v=stored(p,'firstLayer');gt=stored(v,'geomTrans');
    secondary=stored(stored(stored(t,'secondaryTask'),'viewport'),'geomTrans');
    q=stored(t,'params');
    g=struct('firstCenter',stored(gt,'m_transl'),'secondaryCenter',stored(secondary,'m_transl'), ...
        'startDistance',t.getStartDistance(),'normal',v.getNormalDirection(), ...
        'step',stored(stored(p,'stepSize'),'value'),'layers',stored(stored(p,'layerNumber'),'value'), ...
        'average',stored(stored(q,'average'),'value'),'mode',stored(p,'mode'), ...
        'autoZ',stored(t,'autoZModeEnabled'),'align',stored(t,'alignToSpaceViewportEnabled'), ...
        'pixelNumberX',stored(v,'pixelNumberX'),'pixelNumberY',stored(v,'pixelNumberY'), ...
        'width',stored(v,'width'),'height',stored(v,'height'), ...
        'rotation',stored(stored(gt,'m_rot'),'e'),'channels',{stored(stored(q,'channels'),'value')}, ...
        'shutters',{stored(stored(q,'shutters'),'value')},'callbackEnabled',stored(t,'doCallbackEnabled'));
end

function check_stack_plan(p,a,s,g)
    number(p.startSumZUm);number(p.stepUm);number(p.layers);number(p.average);
    span=(p.layers-1)*p.stepUm;
    if ~strcmp(p.axis,a.axis)||p.stepUm<.1||p.stepUm>a.maximumStep||p.layers<3||p.layers~=floor(p.layers)|| ...
            span>100.000001||a.captures+p.layers>a.captureBudget||abs(p.stepUm*10-round(p.stepUm*10))>1e-7|| ...
            abs(p.startSumZUm*10-round(p.startSumZUm*10))>1e-6||abs(s.sumUm-p.startSumZUm)>.051
        error('MESLIVE:NativeStackSettings','Stack spacing, start, or capture count exceeds the accepted plan.');
    end
    if p.average<1||p.average>50||p.average~=floor(p.average)||g.average~=p.average|| ...
            norm(g.normal(:)-[0;0;1])>1e-8
        error('MESLIVE:NativeStackSettings','Require an axis-aligned Z stack with native averaging equal to Display average.');
    end
    if strcmp(p.axis,'objective')
        z=p.startSumZUm+[0 span]-s.fastZUm;bounds=[s.objectiveMinUm s.objectiveMaxUm];
        origin=a.objectiveOrigin;globalOrigin=a.globalObjectiveOrigin;
    else
        z=p.startSumZUm+[0 span]-s.objectiveUm;bounds=[s.fastZMinUm s.fastZMaxUm];
        origin=a.aoOrigin;globalOrigin=a.globalAOOrigin;
    end
    if any(abs(z-origin)>a.maximumDelta+1e-8)||any(abs(z-globalOrigin)>200+1e-8)||z(1)<bounds(1)||z(2)>bounds(2)
        error('MESLIVE:Bounds','Native stack endpoints exceed the original focus bounds.');
    end
end

function apply_stack_search(t,step,layers,mode,autoZ,firstZ)
    g=stack_geometry(t);
    if g.autoZ,t.disableAutoZMode();end
    if ~isequal(g.mode,mode),t.setZMode(mode);end
    if abs(g.step-step)>1e-8,t.setStepSize(step,false);end
    if g.layers~=layers,t.setLayerNumber(layers,false);end
    g=stack_geometry(t);
    if abs(g.firstCenter(3)-firstZ)>1e-8,t.setStartDistance(firstZ-g.secondaryCenter(3));end
    if autoZ,t.enableAutoZMode();end
end

function yes=same_stack_profile(a,b)
    fields={'normal','rotation','average','align','pixelNumberX','pixelNumberY','width','height','channels','shutters','callbackEnabled'};
    yes=all(cellfun(@(f)isequaln(a.(f),b.(f)),fields))&&norm(a.firstCenter(1:2)-b.firstCenter(1:2))<=1e-6;
end

function yes=matches_configured_stack(a,b,allowNativeZShift)
    sameZ=abs(a.firstCenter(3)-b.firstCenter(3))<=.051;
    if allowNativeZShift
        % MES may keep the relative start tied to a moving viewport during the scan.
        sameZ=sameZ||abs(a.startDistance-b.startDistance)<=.051;
    end
    yes=abs(a.step-b.step)<=1e-8&&a.layers==b.layers&&isequal(a.mode,b.mode)&&a.autoZ==b.autoZ&& ...
        sameZ&&same_stack_profile(a,b);
end

function [task,raster]=native_capture_task(c,s)
    if ~Singleton.exists('DefaultAO')||isempty(c.stack)
        error('MESLIVE:NativeCapture','Open AO Z-stack scan in idle AO 2P mode.');
    end
    ao=Singleton.getInstance('DefaultAO');
    nativeStack=stored(ao,'zStackTask');
    raster=stored(ao,'rasterScanTask');
    if ~isequal(c.stack,nativeStack)||~isequal(stored(c.sm,'validatorTask'),nativeStack)
        error('MESLIVE:NativeCapture','Reselect AO Z-stack scan so MES uses its native stack validator.');
    end
    task=stored(nativeStack,'secondaryTask');
    active=stored(c.sm,'activeTask');
    if ~strcmp(class(task),'AORasterScanTask')||~strcmp(class(raster),'AORasterScanTask')|| ...
            ~(isequal(active,task)||isequal(active,raster)||isequal(active,nativeStack))
        error('MESLIVE:NativeCapture','MES has not assigned its normal raster task. Stop Live and reselect AO Z-stack scan.');
    end
    capture=control(c.figure,'btnCapture','pushbutton',true);
    if ~strcmpi(strtrim(get(capture,'String')),'Capture')
        error('MESLIVE:NativeCapture','The native Capture control is unavailable. Check AO Z-stack scan in MES.');
    end
    if ~isempty(stored(task,'evalAtEnd'))
        error('MESLIVE:NativeCapture','A custom capture-end callback is configured. Disable the custom action in MES before matching.');
    end
    average=stored(stored(stored(task,'params'),'average'),'value');
    displayed=s.hardwareMode.displayAverage;
    if ~isnumeric(average)||~isscalar(average)||~isfinite(average)||average<1||average>50|| ...
            average~=floor(average)||~isequal(double(average),double(displayed))
        error('MESLIVE:NativeCapture','The native raster average does not match Display average in AO Z-stack scan. Check the MES scan settings.');
    end
end

function yes=known_capture_handoff(S,c)
    active=stored(c.sm,'activeTask');
    yes=~isempty(S.nativeStack)&&isequal(c.stack,S.nativeStack)&&(isequal(active,S.task)|| ...
        isequal(active,S.nativeRaster)||isequal(active,S.nativeStack)||isequal(active,stored(S.nativeStack,'secondaryTask')));
end

function S=update_pending(S,s,c,root) %#ok<INUSD>
    if isempty(S.pending),return;end
    p=S.pending;
    if strcmp(p.kind,'focus')
        if strcmp(p.axis,'objective'),actual=s.objectiveUm;other=s.fastZUm-p.before.fastZUm;
        else,actual=s.fastZUm;other=s.objectiveUm-p.before.objectiveUm;end
        if abs(other)>0.051||abs(actual-p.targetUm)>0.051
            S.uncertain=true;error('MESZ5:FocusResponse','Unexpected focus response. No correction or retry.');
        end
        S.pending.observations=p.observations+1;
        if s.stopped&&(now-p.started)*86400>=0.75&&S.pending.observations>=2
            S.lastResult=struct('id',p.id,'kind','focus','status','native_display_settled', ...
                'before',p.before,'after',s,'physicalEncoderVerified',false);
            S.pending=[];S.uncertain=false;
        end
    else
        terminal=fullfile(p.directory,'terminal.json');
        if ~isfile(terminal)
            if ~s.stopped,return;end
            r=stored(S.task,'result');
            if ~known_capture_handoff(S,c)
                S.uncertain=true;error('MESZ5:TaskChanged','Active task changed before result reconciliation.');
            end
            if isempty(r),return;end
            unit=stored(r,'mUnitHandle');pool=stored(r,'backgroundPoolElement');
            fresh=~isequal(unit,p.baselineUnit)||~isequal(pool,p.baselinePool)|| ...
                ~isequal(stored(r,'stopReason'),p.baselineReason)|| ...
                (isa(r,'handle')&&~isempty(p.baselineResult)&&~isequal(r,p.baselineResult));
            if ~p.observedRunning||~fresh,return;end
            mesz5_result(S.task,r,p.directory,p.id);
        end
        result=jsondecode(fileread(terminal));
        if ~strcmp(result.id,p.id),S.uncertain=true;error('MESZ5:Identity','Result request mismatch.');end
        if ~s.stopped,return;end
        if strcmp(p.command,'start_stack')
            q=p.plan.requested;last=q.startSumZUm+(q.layers-1)*q.stepUm;
            if strcmp(q.axis,'objective'),other=s.fastZUm-p.before.fastZUm;else,other=s.objectiveUm-p.before.objectiveUm;end
            if abs(other)>.051||s.sumUm<q.startSumZUm-.051||s.sumUm>last+.051
                S.uncertain=true;error('MESLIVE:StackResponse','Native stack focus response needs reconciliation.');
            end
        elseif abs(s.objectiveUm-p.before.objectiveUm)>.051||abs(s.fastZUm-p.before.fastZUm)>.051
            canRecover=S.approval.maximumExternalRestarts>0&&result.finished&& ...
                isempty(result.error)&&~isempty(result.imageFile)&&isfile(result.imageFile);
            if canRecover
                S.pending.externalFocusChangeObserved=true;S.pending.nativeCaptureFinished=true;
                S.uncertain=true;return;
            end
            S.uncertain=true;error('MESZ5:Axis','Focus changed during native capture.');
        end
        S.lastResult=result;S.lastResult.after=s;S.lastResult.plan=p.plan;
        S.pending=[];S.task=[];S.nativeRaster=[];S.uncertain=false;
    end
end

function mesz5_result(task,result,directory,id) %#ok<INUSD>
    % Serialize the exact owned task result after native Stopped, never latest unit.
    out=struct('id',id,'status','terminal_unverified','finished',false,'unitHandle',[], ...
        'taskClass',class(task),'stopReason','','error','','imageFile','', ...
        'provenance','pinned_native_raster_capture_result');
    try
        reason=stored(result,'stopReason');out.stopReason=char(reason);
        out.finished=isequal(reason,Kpm2StopReasons.Finished);
        out.unitHandle=stored(result,'mUnitHandle');
        pool=stored(result,'backgroundPoolElement');
        if ~isempty(pool)&&strcmp(class(task),'AORasterScanTask')&&out.finished
            image=stored(pool,'image');
            if strcmp(class(image),'MultiChannelImageWithViewport')
                pixels=stored(image,'image');channelNames=stored(image,'channelList'); %#ok<NASGU>
                if ~isnumeric(pixels)||~isreal(pixels)||isempty(pixels)||~all(isfinite(pixels(:)))||ndims(pixels)>3
                    error('MESZ5:Pixels','Unexpected cached capture pixels.');
                end
                vp=stored(image,'viewport');gt=stored(vp,'geomTrans');q=stored(gt,'m_rot');
                viewport=struct('widthUm',stored(vp,'width'),'heightUm',stored(vp,'height'), ...
                    'pixelNumberX',stored(vp,'pixelNumberX'),'pixelNumberY',stored(vp,'pixelNumberY'), ...
                    'translationUm',stored(gt,'m_transl'),'rotationQuaternion',stored(q,'e'), ...
                    'axisOrder',stored(vp,'axisOrder')); %#ok<NASGU>
                path=fullfile(directory,'capture.mat');
                if isfile(path),error('MESZ5:Replay','Capture output already exists.');end
                save(path,'pixels','channelNames','viewport','-v7');out.imageFile=path;
                out.pixelSize=size(pixels);out.pixelClass=class(pixels);
                out.pixelOrder='native MATLAB image dimensions; viewport axisOrder preserved';
            else
                error('MESZ5:Pixels','Unsupported cached capture image class.');
            end
        end
        if out.finished,out.status='task_finished';else,out.status='task_not_finished';end
    catch failure
        out.error=[failure.identifier ': ' failure.message];
    end
    write_new(fullfile(directory,'terminal.json'),out);
end

function [unit,pool,reason,identity]=result_identity(t)
    unit=[];pool=[];reason=[];identity=[];r=stored(t,'result');
    if isempty(r),return;end
    unit=stored(r,'mUnitHandle');pool=stored(r,'backgroundPoolElement');reason=stored(r,'stopReason');
    if isa(r,'handle'),identity=r;end
end

function yes=plain(v,depth)
    yes=false;if depth>6,return;end
    if isnumeric(v)||islogical(v)||ischar(v),yes=true;
    elseif iscell(v),yes=all(cellfun(@(x)plain(x,depth+1),v));
    elseif isstruct(v)
        yes=true;names=fieldnames(v);
        for k=1:numel(v),for j=1:numel(names),if ~plain(v(k).(names{j}),depth+1),yes=false;return;end;end;end
    end
end

function v=stored(o,key)
    if isstruct(o),v=o.(key);return;end
    mc=metaclass(o);if any(strcmp({mc.MethodList.Name},'subsref')),error('MESZ5:Index','Custom indexing.');end
    p=mc.PropertyList(strcmp({mc.PropertyList.Name},key));
    if isempty(p)||~ischar(p.GetAccess)||~strcmp(p.GetAccess,'public')||p.Dependent||p.GetObservable||~isempty(p.GetMethod)
        error('MESZ5:Property','Unsafe stored read %s.%s.',class(o),key);
    end
    v=o.(key);
end

function h=control(fig,tag,style,enabled)
    hs=findall(fig,'Type','uicontrol','Tag',tag,'Style',style);h=gobjects(0);
    for k=1:numel(hs),if visible(hs(k)),h(end+1)=hs(k);end;end %#ok<AGROW>
    if numel(h)~=1
        if ismember(tag,{'vfAbsoluteObjective','vfAbsoluteFastZ','labelSumAbsolute'})
            error('MESLIVE:Focusing','In MES, open AO Z-stack scan and tick Focusing. Keep Objective, FastZ and Sum visible.');
        end
        error('MESZ5:Control','Require one visible native %s (%s).',tag,style);
    end
    if enabled&&~strcmp(get(h,'Enable'),'on'),error('MESZ5:Disabled','Native %s disabled.',tag);end
end
function yes=visible(h)
    yes=true;while isgraphics(h)
        if isprop(h,'Visible')&&strcmp(get(h,'Visible'),'off'),yes=false;return;end
        h=get(h,'Parent');
    end
end
function callback(cb,text,panel,file)
    if ~isa(cb,'function_handle'),error('MESZ5:Callback','Native function handle required.');end
    info=functions(cb);expected=fullfile('C:\MES\MES8_released\main\GUI\Panel',panel,file);
    if ~strcmp(info.function,text)||~strcmpi(info.file,expected),error('MESZ5:Callback','Native callback changed.');end
end
function section=stack_focus_panel(fig)
    % The toolbar button's Value can be 0 with this native page open.
    candidates=findall(fig,'Type','uipanel','Tag','tabZStack_cpFocusing');
    section=gobjects(0);
    for candidate=reshape(candidates,1,[])
        page=candidate;parent=get(page,'Parent');
        while isgraphics(parent)&&~isequal(parent,fig)
            page=parent;parent=get(page,'Parent');
        end
        if isequal(parent,fig)&&isgraphics(page,'uipanel')&&visible(page)
            section(end+1)=candidate; %#ok<AGROW>
        end
    end
    if numel(section)~=1
        error('MESLIVE:StackTab','In MES, open AO Z-stack scan before running Match FOV.');
    end
end
function number(x)
    if ~isnumeric(x)||~isscalar(x)||~isreal(x)||~isfinite(x),error('MESZ5:Number','Finite scalar required.');end
end
function check_objective(S,s,target)
    if target<s.objectiveMinUm||target>s.objectiveMaxUm
        error('MESZ5:Bounds','Objective target outside native bounds.');
    end
end
function p=public_pending(p)
    if isempty(p),p=[];return;end
    if isfield(p,'before'),p=rmfield(p,'before');end
    if isfield(p,'baselinePool'),p=rmfield(p,'baselinePool');end
    if isfield(p,'baselineResult'),p=rmfield(p,'baselineResult');end
end
function write_new(path,value)
    if isfile(path),error('MESZ5:Replay','Audit/result file already exists.');end
    tmp=[path '.writing'];f=fopen(tmp,'w','n','UTF-8');
    if f<0,error('MESZ5:Write','Cannot write project audit.');end
    c=onCleanup(@()fclose(f));fprintf(f,'%s',jsonencode(value));clear c;
    [ok,msg]=movefile(tmp,path);if ~ok,error('MESZ5:Write','%s',msg);end
end

function require_ao2p()
    mode=mes_match_mode();
    if ~mode.ao2pConfirmed
        error('MESLIVE:ModeRequired','Switch the microscope hardware/lightpath back to AO 2P mode in MES before matching. Python will not switch it.');
    end
end

function require_completion_event(sm)
    p=findprop(sm,'state');
    if isempty(p)||~p.SetObservable
        error('MESLIVE:NativeCompletion','This MES state property cannot supply an event-based completion wait. Choose Live sampling; no native stack was started.');
    end
end
