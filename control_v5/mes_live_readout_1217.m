% Mandatory: Do not modify ANY existing MES program, code, or installation file.
% 1.2.17: bounded 0.501um image-label/model discrepancy, with all native
% image/raster identity, precise focus stability and averaging checks retained.
% Short calls in EXISTING MES only. No polling timer/foreground loop, path or
% settings changes, vendor callback replacement, direct hardware/file writes.
% Explicit operator-approved finite Match FOV run only. No approval restoration,
% no illumination setters and no inherited dark-test authorization.
    % Reuse the existing MES raster for Live. Never copy or dispose of a task.
meslive_dispatch(mesz5RequestFile);

function meslive_dispatch(requestFile)
    persistent S;
    commandClock=tic;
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
        if ismember(request.command,{'release_status','release_idle','live_stop'})
            [S,reply]=lifecycle(S,request,reply,folder);
            if isfield(reply,'dispatchStop')&&reply.dispatchStop
                % Ownership/stopSent is committed before a native call that
                % could fail. A later cleanup cannot repeat this Stop.
                S.liveTask.stop();
                reply=rmfield(reply,'dispatchStop');
            end
            write_new(resultFile,reply);return;
        end
        [snap,ctx]=snapshot(opening,S);
        reply.preflightSeconds=toc(commandClock);
        if opening && isempty(ctx.stack)
            error('MESLIVE:StackTask','MES has not made its Z-stack task available. Stop Live or recording and reselect AO Z-stack scan in MES.');
        end
        if opening && snap.stopped
            native_capture_task(ctx,snap);
        end
        if strcmp(request.command,'inspect_readiness')
            if ~isempty(S),reply.pending=public_pending(S.pending);reply.uncertain=S.uncertain;end
        elseif strcmp(request.command,'connect')
            if ~snap.stopped,error('MESZ5:Busy','Stop Live or recording in MES before running Match FOV.');end
            if ~isempty(S),S=update_pending(S,snap,ctx,root);end
            if ~isempty(S) && (~isempty(S.pending)||S.uncertain)
                error('MESZ5:Pending','Existing operation unresolved; use status, not a new connection.');
            end
            if snap.stopped
                S=struct('token',strrep(char(java.util.UUID.randomUUID()),'-',''), ...
                    'figure',ctx.figure,'origin',snap.objectiveUm,'pending',[], ...
                    'uncertain',false,'task',[],'nativeStack',ctx.stack,'nativeRaster',[], ...
                    'lastResult',[],'liveTask',[],'liveSince',0,'stopSent',false,'controls',ctx.focusControls,'modeControls',ctx.modeControls,'frameModelOffsetUm',[]);
            end
            reply.token=S.token;reply.originUm=S.origin;
        else
            if isempty(S)||~isfield(request,'token')||~strcmp(request.token,S.token)||~isequal(S.figure,ctx.figure)
                error('MESZ5:Connection','Connection identity changed. Connect again.');
            end
            if strcmp(request.command,'status')
                S=update_pending(S,snap,ctx,root);
            elseif strcmp(request.command,'accept_external_pose')
                [S,reply.externalRecovery]=accept_external_pose(S,snap,ctx,request.parameters,folder);
            elseif strcmp(request.command,'detach')
                if ~isempty(S.pending)||S.uncertain||~isempty(S.liveTask),error('MESZ5:Pending','Cannot detach an unresolved operation or native stack configuration.');end
                S=[];reply.ok=true;reply.snapshot=snap;write_new(resultFile,reply);return;
            else
                if strcmp(request.command,'stop')
                    error('MESLIVE:CancelCapture','Let the current native frame finish. No new frame or movement will be sent after cancellation.');
                else
                    if S.uncertain||~isempty(S.pending),error('MESZ5:Pending','Wait for the previous operation; uncertain outcomes cannot be replayed.');end
                    liveOwned=~isempty(S.liveTask)&&isequal(stored(ctx.sm,'activeTask'),S.liveTask)&& ...
                        strcmp(char(stored(S.liveTask,'mode')),'Live');
                    if ~snap.stopped&&~(liveOwned&&ismember(request.command,{'focus','focus_sample','live_sample'})),error('MESZ5:Busy','MES task is not Stopped or is not our Live operation.');end
                    if ~ismember(request.command,{'inspect_profile','authorize_run','focus','focus_sample','capture','live_start','live_sample'})
                        error('MESLIVE:Scope','Only scoped focus and frame capture are supported.');
                    end
                    if ~ismember(request.command,{'authorize_run','inspect_profile'}),check_run(S,snap,ctx);end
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
                        case {'focus','focus_sample'}
                            combined=strcmp(request.command,'focus_sample');
                            if combined
                                interval=snap.hardwareMode.frameSeconds*(snap.hardwareMode.displayAverage+1);
                                if ~liveOwned||interval>5||S.approval.captures>=S.approval.captureBudget
                                    error('MESLIVE:CombinedScope','Combined Live sampling needs our Live task, a <=5 s averaging wait, and remaining budget.');
                                end
                            end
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
                            S.uncertain=true;reply.attempted=true;
                            write_new(fullfile(folder,'attempt.json'),struct('before',snap,'axis',axis,'targetUm',target));
                            focusStarted=now;focusClock=tic;
                            set(h,'String',sprintf('%.17g',target));valuefield_callback(widget,'edit');
                            reply.focusCallbackSeconds=toc(focusClock);
                            S.pending=struct('kind','focus','id',request.id,'axis',axis,'targetUm',target, ...
                                'before',snap,'started',focusStarted,'observations',0);
                            reply.settleRemainingSeconds=max(0,.3-(now-focusStarted)*86400);
                            if liveOwned,S.liveSince=now;end
                            if combined
                                % One finite short call, never a MATLAB polling
                                % loop or timer. pause services native Live/UI
                                % events during settling and frame averaging.
                                pause(max(0,.3-(now-focusStarted)*86400));
                                current=snapshot(false,S);
                                S=update_pending(S,current,ctx,root);
                                if ~isempty(S.pending)||S.uncertain,error('MESLIVE:FocusPending','Focus did not settle for this plane.');end
                                S.uncertain=true;
                                S.pending=struct('kind','live_plane','id',request.id,'started',now);
                                pause(interval);
                                current=snapshot(false,S);check_run(S,current,ctx);
                                key='objectiveUm';other='fastZUm';if strcmp(axis,'ao'),key='fastZUm';other='objectiveUm';end
                                if abs(current.(key)-target)>.051||abs(current.(other)-snap.(other))>.051
                                    error('MESLIVE:FocusResponse','Focus changed during the live-plane wait.');
                                end
                                S.lastResult=export_live_plane(S,current,ctx,request,root,interval);
                                S.frameModelOffsetUm=S.lastResult.modelOffsetUm;
                                S.approval.captures=S.approval.captures+1;
                                S.liveSince=now;S.pending=[];S.uncertain=false;
                            end
                        case 'live_start'
                            [t,raster]=native_capture_task(ctx,snap);
                            if ~isempty(S.liveTask),error('MESLIVE:LiveOwner','Live was already started.');end
                            if isempty(snap.hardwareMode.frameSeconds)||snap.hardwareMode.frameSeconds<=0
                                error('MESLIVE:LiveTiming','Expand MES Info so Frame scan time can be read.');
                            end
                            write_new(fullfile(folder,'attempt.json'),struct('operation','start_native_live'));
                            S.task=t;S.nativeRaster=raster;S.liveTask=t;S.uncertain=true;reply.attempted=true;
                            accepted=t.startLive();
                            if ~isequal(accepted,true),error('MESLIVE:LiveOwner','Native Live start was not acknowledged.');end
                            S.liveSince=now;S.uncertain=false;
                        case 'live_sample'
                            if ~liveOwned||~isempty(S.pending),error('MESLIVE:LiveOwner','A settled owned Live operation is required.');end
                            average=snap.hardwareMode.displayAverage;secondsPerFrame=snap.hardwareMode.frameSeconds;
                            interval=secondsPerFrame*(average+1);
                            if isempty(interval)||~isscalar(interval)||~isfinite(interval)||interval<=0
                                error('MESLIVE:LiveTiming','Frame scan time and Display average are unavailable.');
                            end
                            if (now-S.liveSince)*86400<interval,error('MESLIVE:LiveTiming','Wait for the full post-settle averaging interval.');end
                            if S.approval.captures>=S.approval.captureBudget,error('MESLIVE:Budget','Accepted plane budget exhausted.');end
                            S.lastResult=export_live_plane(S,snap,ctx,request,root,interval);
                            S.frameModelOffsetUm=S.lastResult.modelOffsetUm;
                            S.approval.captures=S.approval.captures+1;S.liveSince=now;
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
                        otherwise,error('MESZ5:Command','Unsupported command.');
                    end
                end
                if strcmp(request.command,'focus')&&all(isgraphics(ctx.focusControls))
                    % Re-read the focus and native owner immediately after
                    % the one callback. Timing/profile are checked again by
                    % status and sample; do not enumerate every control twice.
                    snap.objectiveUm=get(ctx.focusControls(1),'Value');snap.fastZUm=get(ctx.focusControls(2),'Value');
                    snap.sumUm=str2double(get(ctx.focusControls(3),'String'));
                    precise=mes_live_focus_model_1133(snap.objectiveUm,snap.fastZUm);
                    snap.modelObjectiveUm=precise.objectiveUm;snap.modelFastZUm=precise.fastZUm;snap.modelSumUm=precise.sumUm;
                    snap.focusReadbackCoherent=isfinite(snap.sumUm)&&abs(snap.sumUm-snap.objectiveUm-snap.fastZUm)<=.151;
                    if ~snap.focusReadbackCoherent,error('MESZ5:Readback','Incoherent focus after movement.');end
                    snap.stopped=isequal(stored(ctx.sm,'state'),TaskStates.Stopped);
                    snap.liveOwned=~snap.stopped&&~isempty(S.liveTask)&&isequal(stored(ctx.sm,'activeTask'),S.liveTask);
                else
                    [snap,ctx]=snapshot(false,S);
                end
                S=update_pending(S,snap,ctx,root);
            end
        end
        reply.ok=true;reply.snapshot=snap;
        if ~isempty(S)
            reply.originUm=S.origin;reply.pending=public_pending(S.pending);reply.uncertain=S.uncertain;
            reply.lastResult=S.lastResult;
            if ~isempty(S.liveTask)&&isfield(snap,'hardwareMode')&&isempty(S.pending)
                interval=snap.hardwareMode.frameSeconds*(snap.hardwareMode.displayAverage+1);
                reply.liveReadReadyAtUnix=posixtime(datetime('now','TimeZone','UTC'))+ ...
                    max(0,interval-(now-S.liveSince)*86400);
            end
        end
    catch failure
        if exist('snap','var')&&isfield(snap,'objectiveUm'),reply.snapshot=snap;end
        reply.error=[failure.identifier ': ' failure.message];
        if ~isempty(S),reply.uncertain=S.uncertain;reply.pending=public_pending(S.pending);end
    end
    reply.nativeCallSeconds=toc(commandClock);
    write_new(resultFile,reply);
end

function result=export_live_plane(S,snap,ctx,request,root,interval)
    if ~snap.liveOwned||~isequal(stored(ctx.sm,'activeTask'),S.liveTask)
        error('MESLIVE:LiveOwner','The native Live owner changed during the plane.');
    end
    image=S.liveTask.getLastImage();
    if ~strcmp(class(image),'MultiChannelImageWithViewport')||~isscalar(image),error('MESLIVE:LiveFrame','No native Live image available.');end
    vp=stored(image,'viewport');gt=stored(vp,'geomTrans');origin=stored(gt,'m_transl');
    taskOrigin=stored(stored(stored(S.liveTask,'viewport'),'geomTrans'),'m_transl');
    if abs(origin(3)-taskOrigin(3))>1e-6
        error('MESLIVE:LiveFrame','Buffered image Z %.4f differs from current native raster Z %.4f um.',origin(3),taskOrigin(3));
    end
    modelOffset=origin(3)-snap.modelSumUm;
    if abs(modelOffset)>.501
        error('MESLIVE:LiveFrame','Image/raster Z %.4f, precise MES focus %.4f, display %.4f um; precise difference %.4f um exceeds 0.501 um. Wait for Live to refresh after focus settles.', ...
            origin(3),snap.modelSumUm,snap.sumUm,modelOffset);
    end
    pixels=stored(image,'image');channelNames=stored(image,'channelList'); %#ok<NASGU>
    if ~isnumeric(pixels)||isempty(pixels)||ndims(pixels)>3||~all(isfinite(pixels(:)))
        error('MESLIVE:LiveFrame','Native Live pixels are invalid.');
    end
    viewport=struct('widthUm',stored(vp,'width'),'heightUm',stored(vp,'height'), ...
        'pixelNumberX',stored(vp,'pixelNumberX'),'pixelNumberY',stored(vp,'pixelNumberY'), ...
        'translationUm',origin,'rotationQuaternion',stored(stored(gt,'m_rot'),'e'),'axisOrder',stored(vp,'axisOrder')); %#ok<NASGU>
    after=snapshot(false,S);
    if ~after.liveOwned||abs(after.objectiveUm-snap.objectiveUm)>.051||abs(after.fastZUm-snap.fastZUm)>.051|| ...
            abs(after.modelObjectiveUm-snap.modelObjectiveUm)>.051||abs(after.modelFastZUm-snap.modelFastZUm)>.051
        error('MESLIVE:LiveFrame','Focus or Live owner changed during image transfer.');
    end
    opDir=fullfile(root,'runtime',['operation_' request.id]);mkdir(opDir);
    % Private transient transfer only. Avoid compression of noisy detector pixels.
    path=fullfile(opDir,'capture.mat');save(path,'pixels','channelNames','viewport','-v6');
    result=struct('id',request.id,'finished',true,'error','','imageFile',path, ...
        'provenance','pinned_native_live_sample','averagingWaitSeconds',interval, ...
        'coordinateProof','native_raster_viewport_and_precise_focus_model_v1217', ...
        'coordinateLabelToleranceUm',.501,'focusStableDuringTransfer',true, ...
        'coordinateLabelMismatchAccepted',abs(modelOffset)>.151, ...
        'imageZUm',origin(3),'rasterViewportZUm',taskOrigin(3),'focusModelSumUm',snap.modelSumUm, ...
        'displayFocusSumUm',snap.sumUm,'modelOffsetUm',modelOffset);
end

function [S,reply]=lifecycle(S,request,reply,folder)
    % Lifecycle reads do not depend on a tab, expanded Focusing, acquisition
    % profile, bounds, or an expired clearance. They never move focus.
    if isempty(S)||~strcmp(request.token,S.token)
        error('MESZ5:Connection','No matching project owner. Inspect before reconnecting.');
    end
    if ~Singleton.exists('Task_SM'),error('MESLIVE:NotRunning','MES is closed.');end
    sm=Singleton.getInstance('Task_SM');state=stored(sm,'state');active=stored(sm,'activeTask');
    stopped=isequal(state,TaskStates.Stopped);
    owned=~isempty(S.liveTask)&&isequal(active,S.liveTask);
    if owned,owned=strcmp(char(stored(active,'mode')),'Live');end
    if stopped&&isfield(S,'stopSent')&&S.stopSent
        S.lastResult=struct('id',S.stopRequestId,'kind','live_stop','status','native_live_stopped');
        S.liveTask=[];S.pending=[];S.uncertain=false;owned=false;
    end
    if strcmp(request.command,'live_stop')
        if ~stopped
            if ~owned,error('MESLIVE:LiveOwner','The running operation is not our Live task; stop it normally in MES.');end
            if ~S.stopSent
                write_new(fullfile(folder,'attempt.json'),struct('operation','stop_owned_live'));
                S.stopSent=true;S.stopRequestId=request.id;reply.attempted=true;
                S.pending=struct('kind','live_stop','id',request.id,'started',now);
                reply.dispatchStop=true;
            end
        else
            S.liveTask=[];
        end
    end
    reply.snapshot=struct('stopped',stopped,'state',char(state),'matlabPid',feature('getpid'),'liveOwned',owned);
    reply.pending=public_pending(S.pending);reply.uncertain=S.uncertain;reply.lastResult=S.lastResult;
    reply.stopSent=S.stopSent;
    if strcmp(request.command,'release_idle')
        if ~stopped,error('MESLIVE:ReleaseBusy','MES is still running. Wait for the owned Live Stop or resolve the native dialog.');end
        % Discard only project bookkeeping, never a native task/listener. The
        % stopped native state and any unverified prior outcome stay audited.
        reply.releasedUnverifiedState=~isempty(S.pending)||S.uncertain;
        reply.priorPending=public_pending(S.pending);
        reply.hardwareCommandSent=false;S=[];
    end
    reply.ok=true;
end

function [S,evidence]=accept_external_pose(S,s,c,p,folder)
    % Project bookkeeping only: no callback, task start, setter or motion.
    if ~isfield(S,'approval')||~isfield(S.approval,'maximumExternalRestarts')|| ...
            S.approval.externalRestarts>=S.approval.maximumExternalRestarts||now>S.approval.expires
        error('MESLIVE:Recovery','No remaining explicit external-move recovery allowance.');
    end
    if ~s.stopped&&~s.liveOwned,error('MESLIVE:RecoveryBusy','Require Stopped or the pinned native Live operation.');end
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
    if s.liveOwned,S.liveSince=now;end
end

function p=capture_profile(c)
    if isempty(c.stack),error('MESLIVE:Profile','Native stack/raster source unavailable.');end
    r=c.raster;rp=stored(r,'params');
    p=struct('channels',{stored(stored(rp,'channels'),'value')}, ...
        'shutters',{stored(stored(rp,'shutters'),'value')}, ...
        'average',stored(stored(rp,'average'),'value'),'speed',stored(stored(rp,'speedSetting'),'value'));
    % Live uses the current raster, not the stored Z-stack power curve. Do not
    % reject Live because unrelated start/intermediate/stop powers differ.
    if ~plain(p,0)
        error('MESLIVE:Profile','Unsupported native raster profile.');
    end
end

function check_run(S,s,c)
    if ~s.hardwareMode.ao2pConfirmed,error('MESLIVE:ModeRequired','Switch the hardware/lightpath back to AO 2P mode in MES.');end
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
    found=gobjects(0);
    if ~isempty(S)&&isgraphics(S.figure,'figure')&&~isempty(regexp(get(S.figure,'Name'),'^MES v8','once'))
        found=S.figure;
    else
        figs=findall(groot,'Type','figure');
        for k=1:numel(figs)
            if ~isempty(regexp(get(figs(k),'Name'),'^MES v8','once')),found(end+1)=figs(k);end %#ok<AGROW>
        end
    end
    if isempty(found) && (isempty(which('Singleton')) || ~Singleton.exists('Task_SM'))
        error('MESLIVE:NotRunning','Start MES in the existing MATLAB session and wait for it to finish initializing.');
    end
    if numel(found)~=1,error('MESZ5:Figure','Require one existing MES.');end
    focusScope=found;
    % Read the selected AO page even when Focusing is collapsed. Never use
    % hidden inactive-page values or enable a control that MES has disabled.
    if ~Singleton.exists('Task_SM'),error('MESZ5:State','No existing Task_SM.');end
    c=struct('figure',found,'sm',Singleton.getInstance('Task_SM'),'stack',[],'raster',[]);
    if Singleton.exists('DefaultAO')
        nativeAO=Singleton.getInstance('DefaultAO');
        c.stack=stored(nativeAO,'zStackTask');c.raster=stored(nativeAO,'rasterScanTask');
    end
    validator=stored(c.sm,'validatorTask');
    if strcmp(class(validator),'AOZStackTask'),c.stack=validator;end
    if isempty(c.stack)
        active=stored(c.sm,'activeTask');if strcmp(class(active),'AOZStackTask'),c.stack=active;end
    end
    if isempty(c.stack)&&~isempty(S)&&~isempty(S.liveTask)&&Singleton.exists('DefaultAO')
        % MES normally validates the raster while Live is running. Verify the
        % actual native source and active raster instead of demanding a stack
        % validator during a Live operation. Do not adopt another task.
        ao=Singleton.getInstance('DefaultAO');native=stored(ao,'zStackTask');
        if isequal(native,S.nativeStack)&&isequal(stored(native,'secondaryTask'),S.liveTask)&& ...
                isequal(stored(c.sm,'activeTask'),S.liveTask)
            c.stack=native;
        end
    end
    cached=~requireStackPage&&~isempty(S)&&isfield(S,'controls')&&all(isgraphics(S.controls));
    if cached,cached=all(arrayfun(@selected_focus,S.controls(1:3)));end
    if cached
        o=S.controls(1);a=S.controls(2);sumControl=S.controls(3);pmtControl=S.controls(4);
    else
        o=control(focusScope,'vfAbsoluteObjective','edit',false);a=control(focusScope,'vfAbsoluteFastZ','edit',false);
        sumControl=control(focusScope,'labelSumAbsolute','text',false);pmtControl=control(found,'labelPMTInfo','text',false);
    end
    c.focusControls=[o a sumControl pmtControl];
    ow=builtin('struct',getappdata(o,'objdata'));aw=builtin('struct',getappdata(a,'objdata'));
    state=stored(c.sm,'state');
    [mode,c.modeControls]=live_mode(found,S);
    timingTask=c.raster;
    if ~isempty(S)&&~isempty(S.liveTask)&&isequal(stored(c.sm,'activeTask'),S.liveTask)
        timingTask=S.liveTask;
    end
    if ~isempty(timingTask)
        stats=stored(timingTask,'statistics');low=stored(timingTask,'lowLevelParams');
        average=stored(stored(stored(timingTask,'params'),'average'),'value');
        if ~isstruct(stats)||~isfield(stats,'frameAppTime')||~isstruct(low)||~isfield(low,'displayAverage')|| ...
                ~isnumeric(stats.frameAppTime)||~isscalar(stats.frameAppTime)||~isfinite(stats.frameAppTime)||stats.frameAppTime<=0|| ...
                ~isequal(double(average),double(low.displayAverage))||average<1||average>50||average~=floor(average)
            error('MESLIVE:LiveTiming','Native raster timing/averaging is not initialized or coherent. In MES, select Raster scan and check its settings.');
        end
        mode.frameSeconds=double(stats.frameAppTime)/1000;mode.displayAverage=double(average);
        mode.timingSource='native raster statistics.frameAppTime (ms) and params.average / lowLevelParams.displayAverage';
        mode.movementSeconds=.3;mode.planeIntervalSeconds=.3+mode.frameSeconds*(mode.displayAverage+1);
    end
    s=struct('objectiveUm',get(o,'Value'),'fastZUm',get(a,'Value'), ...
        'sumUm',str2double(get(sumControl,'String')), ...
        'objectiveMinUm',ow.min,'objectiveMaxUm',ow.max,'fastZMinUm',max(-1000,aw.min), ...
        'fastZMaxUm',min(1000,aw.max),'stopped',isequal(state,TaskStates.Stopped), ...
        'state',char(state),'pmtOff',strcmp(strtrim(get(pmtControl,'String')),'PMT is OFF'), ...
        'fastFocusSelected',false,'figureName',get(found,'Name'),'hardwareMode',mode, ...
        'matlabPid',feature('getpid'));
    s.focusControlsVisible=visible(o)&&visible(a)&&visible(sumControl);
    r=findall(found,'Type','uicontrol','Tag','rlModes');
    for k=1:numel(r)
        if visible(r(k))&&strcmp(get(r(k),'String'),'FastZ')&&get(r(k),'Value')==1,s.fastFocusSelected=true;end
    end
    values=[s.objectiveUm s.fastZUm s.objectiveMinUm s.objectiveMaxUm s.fastZMinUm s.fastZMaxUm];
    s.focusReadbackCoherent=isfinite(s.sumUm)&&abs(s.sumUm-s.objectiveUm-s.fastZUm)<=0.151;
    precise=mes_live_focus_model_1133(s.objectiveUm,s.fastZUm);
    s.modelObjectiveUm=precise.objectiveUm;s.modelFastZUm=precise.fastZUm;s.modelSumUm=precise.sumUm;
    s.liveOwned=isequal(state,TaskStates.Running)&&~isempty(S)&&~isempty(S.liveTask)&& ...
        isequal(stored(c.sm,'activeTask'),S.liveTask)&&strcmp(char(stored(S.liveTask,'mode')),'Live');
    % This dispatcher never starts a native stack. Focus pending records have
    % no command field; do not reuse the old sequencer's moving-stack branch.
    if ~all(isfinite(values))||~s.focusReadbackCoherent
        error('MESZ5:Readback','Incoherent focus readback.');
    end
end

function [mode,handles]=live_mode(fig,S)
    cached=~isempty(S)&&isfield(S,'modeControls')&& ...
        ~isempty(S.modeControls.ao)&&~isempty(S.modeControls.camera)&& ...
        all(isgraphics([S.modeControls.ao S.modeControls.camera]));
    if cached,handles=S.modeControls;else
        handles=struct('ao',gobjects(0),'camera',gobjects(0));
        controls=findall(fig,'Type','uicontrol');
        for k=1:numel(controls)
            h=controls(k);p=get(h,'Parent');
            if ~isprop(p,'Tag')||~contains(get(p,'Tag'),'HardwareState'),continue;end
            text=get(h,'String');
            if ischar(text)&&strcmpi(strtrim(text),'AO 2p mode'),handles.ao(end+1)=h;end %#ok<AGROW>
            if ischar(text)&&strcmpi(strtrim(text),'Camera mode'),handles.camera(end+1)=h;end %#ok<AGROW>
        end
    end
    ao=arrayfun(@(h)get(h,'Value'),handles.ao);camera=arrayfun(@(h)get(h,'Value'),handles.camera);
    mode=struct('ao2pConfirmed',~isempty(ao)&&~isempty(camera)&&all(ao==1)&&all(camera==0), ...
        'aoSelections',ao,'cameraSelections',camera,'displayAverage',[],'frameSeconds',[]);
end

function [task,raster]=native_capture_task(c,s)
    if ~Singleton.exists('DefaultAO')||isempty(c.stack)
        error('MESLIVE:NativeCapture','Open AO Z-stack scan in idle AO 2P mode.');
    end
    ao=Singleton.getInstance('DefaultAO');
    nativeStack=stored(ao,'zStackTask');
    raster=stored(ao,'rasterScanTask');
    validator=stored(c.sm,'validatorTask');
    ownedValidator=isequal(validator,nativeStack)||isequal(validator,raster);
    if ~ownedValidator
        % AO Special and other AO scan pages use the same native background
        % raster for Live. Accept only an actual task owned by DefaultAO,
        % established through public stored properties; never construct one.
        mc=metaclass(ao);names={mc.PropertyList.Name};
        for n=1:numel(names)
            if ~endsWith(names{n},'Task'),continue;end
            try
                candidate=stored(ao,names{n});
                if startsWith(class(candidate),'AO')&&isequal(candidate,validator),ownedValidator=true;break;end
            catch
                % Non-public/dependent properties are not inspected.
            end
        end
    end
    if ~isequal(c.stack,nativeStack)||~ownedValidator
        error('MESLIVE:NativeCapture','In MES, select an AO 2P scan page. File and Camera views cannot run Match FOV.');
    end
    task=raster;
    active=stored(c.sm,'activeTask');
    if ~strcmp(class(task),'AORasterScanTask')||~strcmp(class(raster),'AORasterScanTask')|| ...
            (~s.stopped&&~(isequal(active,task)||isequal(active,raster)||isequal(active,nativeStack)))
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
    if strcmp(p.kind,'live_plane')
        % A combined plane only returns after a verified export. If it failed,
        % status must not reinterpret it as an old acquisition or replay it.
        S.uncertain=true;return;
    elseif strcmp(p.kind,'live_stop')
        if ~known_capture_handoff(S,c)
            S.uncertain=true;error('MESLIVE:LiveOwner','Native task changed before Live stop was reconciled.');
        end
        if s.stopped
            S.lastResult=struct('id',p.id,'kind','live_stop','status','native_live_stopped');
            S.liveTask=[];S.pending=[];S.uncertain=false;
        end
    elseif strcmp(p.kind,'focus')
        if strcmp(p.axis,'objective'),actual=s.objectiveUm;other=s.fastZUm-p.before.fastZUm;
        else,actual=s.fastZUm;other=s.objectiveUm-p.before.objectiveUm;end
        if abs(other)>0.051||abs(actual-p.targetUm)>0.051
            S.uncertain=true;error('MESZ5:FocusResponse','Unexpected focus response. No correction or retry.');
        end
        S.pending.observations=p.observations+1;
        requiredObservations=2;if s.liveOwned,requiredObservations=1;end
        if (s.stopped||s.liveOwned)&&(now-p.started)*86400>=0.3&&S.pending.observations>=requiredObservations
            % The callback's own movement time counts toward the 300 ms.
            % Averaging starts after verified readback, never before it.
            if s.liveOwned,S.liveSince=now;end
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
    % Cache only class contracts, never values. MES installation/classes stay
    % untouched; public stored fields are read afresh on every request.
    persistent contracts;
    if isempty(contracts),contracts=containers.Map('KeyType','char','ValueType','logical');end
    contract=[class(o) '|' key];
    if ~isKey(contracts,contract)
        mc=metaclass(o);if any(strcmp({mc.MethodList.Name},'subsref')),error('MESZ5:Index','Custom indexing.');end
        p=mc.PropertyList(strcmp({mc.PropertyList.Name},key));
        if numel(p)~=1||isa(p,'meta.DynamicProperty')||~ischar(p.GetAccess)||~strcmp(p.GetAccess,'public')||p.Dependent||p.GetObservable||~isempty(p.GetMethod)
            error('MESZ5:Property','Unsafe stored read %s.%s.',class(o),key);
        end
        contracts(contract)=true;
    end
    v=o.(key);
end

function h=control(fig,tag,style,enabled)
    hs=findall(fig,'Type','uicontrol','Tag',tag,'Style',style);h=gobjects(0);
    focus=ismember(tag,{'vfAbsoluteObjective','vfAbsoluteFastZ','labelSumAbsolute'});
    for k=1:numel(hs)
        if (focus&&selected_focus(hs(k)))||(~focus&&visible(hs(k))),h(end+1)=hs(k);end %#ok<AGROW>
    end
    if numel(h)~=1
        if focus
            error('MESLIVE:Focusing','In MES, select an AO scan page and wait for initialization. Focusing may remain collapsed. If the position controls are missing, expand Focusing once.');
        end
        error('MESZ5:Control','Require one visible native %s (%s).',tag,style);
    end
    if enabled&&~strcmp(get(h,'Enable'),'on'),error('MESZ5:Disabled','Native %s disabled.',tag);end
end
function yes=selected_focus(h)
    % Same selected-page rule as the validated mes_cached_focus reader.
    yes=false;section=get(h,'Parent');
    if ~isgraphics(section,'uipanel')||~ismember(get(section,'Tag'), ...
            {'tabSpecialScan_cpFocusing','tabZStack_cpFocusing','tabHSAFS_cpFocusing'}),return;end
    page=section;parent=get(page,'Parent');
    while isgraphics(parent)&&~strcmp(get(parent,'Type'),'figure')
        page=parent;parent=get(page,'Parent');
    end
    yes=isgraphics(parent,'figure')&&strcmp(get(parent,'Tag'),'mainhandle')&& ...
        ~isempty(regexp(get(parent,'Name'),'^MES v8','once'))&& ...
        isgraphics(page,'uipanel')&&strcmp(get(page,'Visible'),'on');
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
    % Per-run and fixed global bounds are checked by authorization/check_run.
    % Do not retain a +/-5 mm mechanical-jog origin across unrelated runs.
    if target<s.objectiveMinUm||target>s.objectiveMaxUm
        error('MESZ5:Bounds','Objective target %.3f um outside native bounds [%.3f, %.3f] um.',target,s.objectiveMinUm,s.objectiveMaxUm);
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
