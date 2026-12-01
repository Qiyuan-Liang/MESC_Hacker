% Mandatory: Do not modify ANY existing MES program, code, or installation file.
% Short calls in EXISTING MES only. No polling timer/foreground loop, path or
% settings changes, vendor callback replacement, direct hardware/file writes.
% Scoped mounted-sample tests: pin native acquisition profile and +/-2 um origin.
% No illumination setter, no stack/automatic alignment dispatch, no grant renewal.
mesmatch_dispatch(mesz5RequestFile);

function mesmatch_dispatch(requestFile)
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
        if strcmp(request.command,'connect'),ensure_stack_panel();end
        [snap,ctx]=snapshot();
        if strcmp(request.command,'connect')
            if ~isempty(S),S=update_pending(S,snap,ctx,root);end
            if ~isempty(S) && (~isempty(S.pending)||S.uncertain)
                error('MESZ5:Pending','Existing operation unresolved; use status, not a new connection.');
            end
            if isempty(S) || ~isequal(S.figure,ctx.figure)
                S=struct('token',strrep(char(java.util.UUID.randomUUID()),'-',''), ...
                    'figure',ctx.figure,'origin',snap.objectiveUm,'pending',[], ...
                    'stopInFlight',false, ...
                    'uncertain',false,'task',[],'nativeStack',ctx.stack,'plan',[], ...
                    'preparedSnapshot',[],'lastResult',[],'lastReply',request.id);
            end
            reply.token=S.token;reply.originUm=S.origin;
        else
            if isempty(S)||~isfield(request,'token')||~strcmp(request.token,S.token)||~isequal(S.figure,ctx.figure)
                error('MESZ5:Connection','Connection identity changed. Connect again.');
            end
            if strcmp(request.command,'status')
                S=update_pending(S,snap,ctx,root);
            elseif strcmp(request.command,'detach')
                if ~isempty(S.pending)||S.uncertain,error('MESZ5:Pending','Cannot detach an unresolved operation.');end
                S=[];reply.ok=true;reply.snapshot=snap;write_new(resultFile,reply);return;
            else
                if strcmp(request.command,'stop')
                    if isempty(S.pending)||~strcmp(S.pending.kind,'acquisition')||isempty(S.task)
                        error('MESZ5:Stop','No acquisition owned by this connection.');
                    end
                    if isfield(S.pending,'stopAttempted')&&S.pending.stopAttempted
                        error('MESZ5:StopReplay','Stop was already attempted; reconcile its outcome without resending.');
                    end
                    active=stored(ctx.sm,'activeTask');
                    owned=isequal(active,S.task);
                    if strcmp(class(S.task),'AOZStackTask'),owned=owned||isequal(active,stored(S.task,'secondaryTask'));end
                    if ~owned||snap.stopped,error('MESZ5:Stop','Active task does not match the owned acquisition.');end
                    S.pending.stopAttempted=true;
                    S.stopInFlight=true;S.uncertain=true;
                    reply.attempted=true;write_new(fullfile(folder,'attempt.json'),snap);
                    S.task.stop(); % Only the pinned task; never Task_SM/global stop.
                    S.stopInFlight=false;
                else
                    if S.uncertain||~isempty(S.pending),error('MESZ5:Pending','Wait for the previous operation; uncertain outcomes cannot be replayed.');end
                    if ~snap.stopped,error('MESZ5:Busy','MES task is not Stopped.');end
                    if ~ismember(request.command,{'authorize_tissue','focus','capture','capture_rectangular'})
                        error('MESMATCH:Scope','Mounted-sample contract currently permits only explicitly scoped focus and frame capture.');
                    end
                    if ~strcmp(request.command,'authorize_tissue'),check_tissue(S,snap,ctx);end
                    expected=request.expected;
                    if abs(expected.objectiveUm-snap.objectiveUm)>0.051||abs(expected.fastZUm-snap.fastZUm)>0.051
                        error('MESZ5:Changed','Focus changed outside Python. Read fresh position before another action.');
                    end
                    check_objective(S,snap,snap.objectiveUm);
                    switch request.command
                        case 'authorize_tissue'
                            if isfield(S,'tissue'),error('MESMATCH:Renewal','Do not renew or recenter an existing tissue approval.');end
                            p=request.parameters;
                            if ~strcmp(p.scope,'spleen_direction_test')||p.maxDeltaUm~=2|| ...
                                    abs(p.objectiveOriginUm-snap.objectiveUm)>.051||abs(p.aoOriginUm-snap.fastZUm)>.051
                                error('MESMATCH:Approval','Scope/origin differs from the accepted +/-2 um direction test.');
                            end
                            profile=capture_profile(ctx);
                            if isfield(p,'restoreOriginalReceipt')&&p.restoreOriginalReceipt
                                % Hot reload clears MATLAB local persistent data.
                                % Restore ONLY the original receipt/envelope/expiry,
                                % never renew its time, profile or capture budget.
                                receipt=fullfile(fileparts(root),'fov_motion','runtime','spleen_direction_20261113_a','authorize.json');
                                original=jsondecode(fileread(receipt));old=original.approval.tissueApproval;
                                if now>old.expires||~strcmp(jsonencode(old.profile),jsonencode(profile))||old.pmtOff~=snap.pmtOff|| ...
                                        abs(old.objectiveOrigin-snap.objectiveUm)>.051||abs(old.aoOrigin-snap.fastZUm)>.051
                                    error('MESMATCH:Restore','Original receipt expired, changed or not at its accepted baseline.');
                                end
                                results=dir(fullfile(fileparts(root),'fov_motion','runtime','spleen_direction_20261113_b','*_result.json'));
                                used=0;
                                for ii=1:numel(results)
                                    r=jsondecode(fileread(fullfile(results(ii).folder,results(ii).name)));
                                    if r.result.finished,used=used+1;else,error('MESMATCH:Restore','Unresolved result.');end
                                end
                                normalized=mes_match_normalize_receipt_profile(old.profile);
                                if ~isequal(normalized,profile),error('MESMATCH:Restore','Exact original-profile comparison failed after representation-only normalization.');end
                                S.tissue=old;S.tissue.profile=normalized;S.tissue.captures=used;
                            else
                                S.tissue=struct('objectiveOrigin',snap.objectiveUm,'aoOrigin',snap.fastZUm, ...
                                    'maximumDelta',2,'pmtOff',snap.pmtOff,'profile',profile, ...
                                    'expires',now+30/(24*60),'captures',0);
                            end
                            reply.tissueApproval=S.tissue;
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
                            if strcmp(axis,'objective'),origin=S.tissue.objectiveOrigin;else,origin=S.tissue.aoOrigin;end
                            if abs(target-origin)>S.tissue.maximumDelta+.00001
                                error('MESMATCH:TissueBounds','Target exceeds the accepted tissue +/-2 um envelope.');
                            end
                            widget=getappdata(h,'objdata');data=builtin('struct',widget);
                            callback(data.callback,expectedText,'FocusingPanel','AOFocusingPanelGUI.p');
                            if ~strcmp(get(h,'Callback'),'valuefield_callback(getappdata(gcbo, ''objdata''), ''edit'')')
                                error('MESZ5:Widget','Native edit wrapper changed.');
                            end
                            S.uncertain=true;reply.attempted=true;S.plan=[];
                            write_new(fullfile(folder,'attempt.json'),struct('before',snap,'axis',axis,'targetUm',target));
                            set(h,'String',sprintf('%.17g',target));valuefield_callback(widget,'edit');
                            S.pending=struct('kind','focus','id',request.id,'axis',axis,'targetUm',target, ...
                                'before',snap,'started',now,'observations',0);
                        case 'prepare_stack'
                            p=request.parameters;number(p.startFastZUm);number(p.stepUm);number(p.layers);number(p.average);
                            span=(p.layers-1)*p.stepUm;
                            if p.stepUm<0.1||p.layers<2||p.layers~=floor(p.layers)||p.layers>1001||span<=0||span>100.00001|| ...
                                    p.average<1||p.average~=floor(p.average)||p.average>50|| ...
                                    p.startFastZUm<snap.fastZMinUm||p.startFastZUm+span>snap.fastZMaxUm
                                error('MESZ5:Plan','Invalid stack geometry, average or travel bounds.');
                            end
                            if ~snap.fastFocusSelected
                                write_new(fullfile(folder,'route_attempt.json'),snap);
                                select_fast_focus(ctx);[after,ctx]=snapshot();unchanged(snap,after);snap=after;
                            end
                            source=ctx.stack;if isempty(source),error('MESZ5:Stack','Native stack task unavailable.');end
                            sourceBefore=geometry(source);
                            t=copy(source);check_independent(source,t);
                            S.task=t;S.plan=[];S.uncertain=true;
                            write_new(fullfile(folder,'attempt.json'),struct('operation','configure_project_copy','before',snap,'requested',p));
                            t.disableAutoZMode();t.disableAlignToSpaceViewport();t.setZMode(ZStackModes.Fast);
                            t.setStepSize(p.stepUm,false);t.setLayerNumber(p.layers,false);t.setAverage(p.average);
                            g=geometry(t);
                            if norm(g.normal(:)-[0;0;1])>1e-8,error('MESZ5:Orientation','Only axis-aligned positive-Z stacks are supported.');end
                            nativeStart=snap.objectiveUm+p.startFastZUm-g.secondaryCenter(3);
                            t.setStartDistance(nativeStart);g=geometry(t);
                            if abs(g.firstCenter(3)-(snap.objectiveUm+p.startFastZUm))>1e-7|| ...
                                    abs(g.step-p.stepUm)>1e-8||g.layers~=p.layers||g.average~=p.average|| ...
                                    ~strcmp(g.mode,'Fast')||g.autoZ||g.align||~isequal(sourceBefore,geometry(source))
                                error('MESZ5:Readback','Copied stack readback/source independence mismatch.');
                            end
                            [after,~]=snapshot();unchanged(snap,after);
                            S.plan=struct('requested',p,'effective',g,'source',sourceBefore,'id',request.id);
                            S.preparedSnapshot=after;S.uncertain=false;
                        case {'start_stack','capture','capture_rectangular'}
                            if ~snap.fastFocusSelected
                                if strcmp(request.command,'start_stack'),error('MESZ5:Route','Focus route changed since Apply. Apply again.');end
                                write_new(fullfile(folder,'route_attempt.json'),snap);
                                select_fast_focus(ctx);[after,ctx]=snapshot();unchanged(snap,after);snap=after;
                            end
                            if strcmp(request.command,'start_stack')
                                if isempty(S.plan)||isempty(S.task)||~strcmp(class(S.task),'AOZStackTask')
                                    error('MESZ5:Plan','Prepare and verify the stack first.');
                                end
                                if ~isfield(request.parameters,'planId')||~strcmp(request.parameters.planId,S.plan.id)
                                    error('MESZ5:PlanIdentity','This client did not prepare the current plan.');
                                end
                                unchanged(S.preparedSnapshot,snap);
                                t=S.task;g=geometry(t);
                                if ~isequal(g,S.plan.effective),error('MESZ5:Changed','Prepared task changed. Prepare again.');end
                                plan=S.plan;
                            else
                                if isempty(ctx.stack),error('MESZ5:Stack','Native AO task unavailable.');end
                                source=stored(ctx.stack,'secondaryTask');t=copy(source);
                                if t==source||stored(t,'viewport')==stored(source,'viewport')||stored(t,'params')==stored(source,'params')
                                    error('MESZ5:Copy','Raster copy not independent.');
                                end
                                S.task=t;plan=struct('requested',struct('layers',1),'effective',struct());
                                if strcmp(request.command,'capture_rectangular')
                                    % One private resolution-contract frame: identical
                                    % optical field, pose, profile and illumination.
                                    v=copy(stored(t,'viewport'));n=stored(v,'pixelNumberY');
                                    if n<32,error('MESMATCH:Resolution','Unexpected source image size.');end
                                    v.setPixelNumberY(n-1);t.setViewport(v);
                                end
                            end
                            check_tissue(S,snap,ctx);
                            if S.tissue.captures>=20,error('MESMATCH:ExposureCount','Direction-test capture budget reached.');end
                            opDir=fullfile(root,'runtime',['operation_' request.id]);mkdir(opDir);
                            % Read the pinned task's stored result in short status calls.
                            % No callback/event-loop dependency and no inherited DoCallback.
                            t.evalAtEnd={};t.doCallbackEnabled=false;
                            [baselineUnit,baselinePool,baselineReason]=result_identity(t);
                            S.pending=struct('kind','acquisition','id',request.id,'directory',opDir, ...
                                'before',snap,'started',now,'command',request.command,'plan',plan, ...
                                'baselineUnit',baselineUnit,'baselinePool',baselinePool, ...
                                'baselineReason',baselineReason, ...
                                'observedRunning',false);
                            S.plan=[];S.uncertain=true;reply.attempted=true;
                            write_new(fullfile(folder,'attempt.json'),struct('before',snap,'plan',plan));
                            S.tissue.captures=S.tissue.captures+1;
                            if strcmp(request.command,'start_stack'),accepted=t.start();else,accepted=t.startCapture();end
                            if ~isequal(accepted,true),error('MESZ5:Accepted','Native start did not acknowledge true; reconcile without retry.');end
                            S.pending.observedRunning=true;S.uncertain=false;
                        otherwise,error('MESZ5:Command','Unsupported command.');
                    end
                end
                [snap,ctx]=snapshot();
                S=update_pending(S,snap,ctx,root);
            end
        end
        reply.ok=true;reply.snapshot=snap;
        if ~isempty(S)
            reply.originUm=S.origin;reply.pending=public_pending(S.pending);reply.uncertain=S.uncertain;
            reply.preparedPlan=S.plan;reply.lastResult=S.lastResult;
        end
    catch failure
        if ~isempty(S)&&strcmp(request.command,'stop')&&reply.attempted,S.stopInFlight=false;end
        reply.error=[failure.identifier ': ' failure.message];
        if ~isempty(S),reply.uncertain=S.uncertain;reply.pending=public_pending(S.pending);end
    end
    write_new(resultFile,reply);
end

function p=capture_profile(c)
    if isempty(c.stack),error('MESMATCH:Profile','No native stack/raster source.');end
    z=stored(c.stack,'zStackParams');r=stored(c.stack,'secondaryTask');rp=stored(r,'params');
    p=struct('channels',{stored(stored(rp,'channels'),'value')}, ...
        'shutters',{stored(stored(rp,'shutters'),'value')}, ...
        'average',stored(stored(rp,'average'),'value'), ...
        'speed',stored(stored(rp,'speedSetting'),'value'), ...
        'deviceStart',stored(z,'deviceValuesStart'),'deviceIntermediate',stored(z,'deviceValuesInterm'), ...
        'deviceStop',stored(z,'deviceValuesStop'));
    if ~plain(p,0)||~isequal(p.deviceStart,p.deviceIntermediate)||~isequal(p.deviceStart,p.deviceStop)
        error('MESMATCH:Profile','Unsupported or variable native device/intensity profile.');
    end
end

function check_tissue(S,s,c)
    if ~isfield(S,'tissue')||now>S.tissue.expires,error('MESMATCH:Approval','No current mounted-sample test approval.');end
    p=S.tissue;
    if abs(s.objectiveUm-p.objectiveOrigin)>p.maximumDelta+.051||abs(s.fastZUm-p.aoOrigin)>p.maximumDelta+.051
        error('MESMATCH:TissueBounds','Focus is outside the accepted tissue window.');
    end
    if s.pmtOff~=p.pmtOff||~isequal(capture_profile(c),p.profile)
        error('MESMATCH:ProfileChanged','Native acquisition/illumination profile changed; stop and review.');
    end
end

function [s,c]=snapshot()
    figs=findall(groot,'Type','figure');found=gobjects(0);
    for k=1:numel(figs)
        if ~isempty(regexp(get(figs(k),'Name'),'^MES v8','once')),found(end+1)=figs(k);end %#ok<AGROW>
    end
    if numel(found)~=1,error('MESZ5:Figure','Require one existing MES.');end
    if ~Singleton.exists('Task_SM'),error('MESZ5:State','No existing Task_SM.');end
    c=struct('figure',found,'sm',Singleton.getInstance('Task_SM'),'stack',[]);
    validator=stored(c.sm,'validatorTask');
    if strcmp(class(validator),'AOZStackTask'),c.stack=validator;end
    if isempty(c.stack)
        active=stored(c.sm,'activeTask');if strcmp(class(active),'AOZStackTask'),c.stack=active;end
    end
    o=control(found,'vfAbsoluteObjective','edit',false);a=control(found,'vfAbsoluteFastZ','edit',false);
    ow=builtin('struct',getappdata(o,'objdata'));aw=builtin('struct',getappdata(a,'objdata'));
    state=stored(c.sm,'state');
    s=struct('objectiveUm',get(o,'Value'),'fastZUm',get(a,'Value'), ...
        'sumUm',str2double(get(control(found,'labelSumAbsolute','text',false),'String')), ...
        'objectiveMinUm',ow.min,'objectiveMaxUm',ow.max,'fastZMinUm',max(-1000,aw.min), ...
        'fastZMaxUm',min(1000,aw.max),'stopped',isequal(state,TaskStates.Stopped), ...
        'state',char(state),'pmtOff',strcmp(strtrim(get(control(found,'labelPMTInfo','text',false),'String')),'PMT is OFF'), ...
        'fastFocusSelected',false,'figureName',get(found,'Name'));
    r=findall(found,'Type','uicontrol','Tag','rlModes');
    for k=1:numel(r)
        if visible(r(k))&&strcmp(get(r(k),'String'),'FastZ')&&get(r(k),'Value')==1,s.fastFocusSelected=true;end
    end
    values=[s.objectiveUm s.fastZUm s.sumUm s.objectiveMinUm s.objectiveMaxUm s.fastZMinUm s.fastZMaxUm];
    if ~all(isfinite(values))||abs(s.sumUm-s.objectiveUm-s.fastZUm)>0.151,error('MESZ5:Readback','Incoherent focus readback.');end
end

function S=update_pending(S,s,c,root) %#ok<INUSD>
    if isempty(S.pending),return;end
    if S.stopInFlight,return;end % Never clear ownership while a native prompt/call is open.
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
            if ~isequal(stored(c.sm,'activeTask'),S.task)
                S.uncertain=true;error('MESZ5:TaskChanged','Active task changed before result reconciliation.');
            end
            r=stored(S.task,'result');
            unit=stored(r,'mUnitHandle');pool=stored(r,'backgroundPoolElement');
            fresh=~isequal(unit,p.baselineUnit)||~isequal(pool,p.baselinePool)|| ...
                ~isequal(stored(r,'stopReason'),p.baselineReason);
            if ~p.observedRunning||~fresh,return;end
            mesz5_result(S.task,r,p.directory,p.id);
        end
        result=jsondecode(fileread(terminal));
        if ~strcmp(result.id,p.id),S.uncertain=true;error('MESZ5:Identity','Result request mismatch.');end
        if ~s.stopped,return;end
        if abs(s.objectiveUm-p.before.objectiveUm)>0.051
            S.uncertain=true;error('MESZ5:Axis','Objective changed during AO acquisition.');
        end
        S.lastResult=result;S.lastResult.after=s;S.lastResult.plan=p.plan;
        S.pending=[];S.uncertain=false;
    end
end

function mesz5_result(task,result,directory,id) %#ok<INUSD>
    % Serialize the exact owned task result after native Stopped, never latest unit.
    out=struct('id',id,'status','terminal_unverified','finished',false,'unitHandle',[], ...
        'taskClass',class(task),'stopReason','','error','','imageFile','', ...
        'provenance','pinned_owned_task_stored_result');
    try
        reason=stored(result,'stopReason');out.stopReason=char(reason);
        out.finished=isequal(reason,Kpm2StopReasons.Finished);
        out.unitHandle=stored(result,'mUnitHandle');
        pool=stored(result,'backgroundPoolElement');
        if ~isempty(pool)&&strcmp(class(task),'AORasterScanTask')&&out.finished
            image=stored(pool,'image');
            if strcmp(class(image),'MultiChannelImageWithViewport')
                pixels=stored(image,'image');channelNames=stored(image,'channelList'); %#ok<NASGU>
                if ~isnumeric(pixels)||~isreal(pixels)||~all(isfinite(pixels(:)))||ndims(pixels)>3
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

function [unit,pool,reason]=result_identity(t)
    unit=[];pool=[];reason=[];r=stored(t,'result');
    if isempty(r),return;end
    unit=stored(r,'mUnitHandle');pool=stored(r,'backgroundPoolElement');reason=stored(r,'stopReason');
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

function g=geometry(t)
    p=stored(t,'zStackParams');vp=stored(p,'firstLayer');gt=stored(vp,'geomTrans');
    sec=stored(t,'secondaryTask');sv=stored(sec,'viewport');sg=stored(sv,'geomTrans');
    g=struct('startDistance',t.getStartDistance(),'firstCenter',stored(gt,'m_transl'), ...
        'secondaryCenter',stored(sg,'m_transl'),'normal',vp.getNormalDirection(), ...
        'step',stored(stored(p,'stepSize'),'value'),'layers',stored(stored(p,'layerNumber'),'value'), ...
        'mode',stored(p,'mode'),'autoZ',stored(t,'autoZModeEnabled'), ...
        'align',stored(t,'alignToSpaceViewportEnabled'), ...
        'average',stored(stored(stored(t,'params'),'average'),'value'), ...
        'pixelNumberX',stored(vp,'pixelNumberX'),'pixelNumberY',stored(vp,'pixelNumberY'), ...
        'widthUm',stored(vp,'width'),'heightUm',stored(vp,'height'), ...
        'rotationQuaternion',stored(stored(gt,'m_rot'),'e'), ...
        'channels',{stored(stored(stored(t,'params'),'channels'),'value')}, ...
        'shutters',{stored(stored(stored(t,'params'),'shutters'),'value')}, ...
        'speedSetting',stored(stored(stored(t,'params'),'speedSetting'),'value'), ...
        'deviceValuesStart',stored(p,'deviceValuesStart'), ...
        'deviceValuesInterm',stored(p,'deviceValuesInterm'), ...
        'deviceValuesStop',stored(p,'deviceValuesStop'));
    if ~isequal(g.deviceValuesStart,g.deviceValuesInterm)||~isequal(g.deviceValuesStart,g.deviceValuesStop)
        error('MESZ5:DeviceProfile','Variable device/intensity profiles are not validated for this release.');
    end
end

function check_independent(a,b)
    paths={{'zStackParams'},{'zStackParams','firstLayer'},{'zStackParams','firstLayer','geomTrans'}, ...
        {'zStackParams','stepSize'},{'zStackParams','layerNumber'},{'params'},{'params','average'}, ...
        {'secondaryTask'},{'secondaryTask','params'},{'secondaryTask','viewport'},{'secondaryTask','protocol'}};
    if a==b,error('MESZ5:Copy','Task copy shared.');end
    for k=1:numel(paths)
        x=a;y=b;for j=1:numel(paths{k}),x=stored(x,paths{k}{j});y=stored(y,paths{k}{j});end
        if isa(x,'handle')&&x==y,error('MESZ5:Copy','Shared field %s.',strjoin(paths{k},'.'));end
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
    if numel(h)~=1,error('MESZ5:Control','Require one visible native %s (%s).',tag,style);end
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
function select_fast_focus(ctx)
    hs=findall(ctx.figure,'Type','uicontrol','Tag','rlModes');h=gobjects(0);
    for k=1:numel(hs)
        if visible(hs(k))&&strcmp(get(hs(k),'String'),'FastZ'),h(end+1)=hs(k);end %#ok<AGROW>
    end
    if numel(h)~=1||~strcmp(get(h,'Enable'),'on'),error('MESZ5:Route','Native FastZ selection unavailable.');end
    widget=getappdata(h,'objdata_radiolist');
    if ~strcmp(class(widget),'radiolist')||~isempty(meta.class.fromName('radiolist'))
        error('MESZ5:Route','Native radiolist contract changed.');
    end
    data=builtin('struct',widget);
    callback(data.callback,'@(src,ev)obj.popupMode_Callback(ev)','FocusingPanel','AOFocusingPanelGUI.p');
    if ~strcmp(get(h,'Callback'),'radiolist_callback(getappdata(gcbo, ''objdata_radiolist''), 2)')
        error('MESZ5:Route','Native FastZ selector wrapper changed.');
    end
    radiolist_callback(widget,2);
end
function ensure_stack_panel()
    hs=findall(groot,'Type','uicontrol','Tag','tabZStack');h=gobjects(0);
    for k=1:numel(hs),if visible(hs(k)),h(end+1)=hs(k);end;end %#ok<AGROW>
    if numel(h)~=1,error('MESZ5:Tab','Require one native stack tab.');end
    if get(h,'Value')==1,return;end
    if ~Singleton.exists('Task_SM'),error('MESZ5:State','No task state.');end
    sm=Singleton.getInstance('Task_SM');
    if ~isequal(stored(sm,'state'),TaskStates.Stopped)||~strcmp(get(h,'Enable'),'on')
        error('MESZ5:Busy','Cannot select stack tab while MES busy.');
    end
    cb=get(h,'Callback');d=functions(cb);
    if ~strcmp(d.function,'@(src,ev)obj.selectTab()')||~strcmpi(d.file,'C:\MES\MES8_released\main\GUI\Tab\TabController.p')
        error('MESZ5:Callback','Native tab callback changed.');
    end
    feval(cb,h,[]);
end
function number(x)
    if ~isnumeric(x)||~isscalar(x)||~isreal(x)||~isfinite(x),error('MESZ5:Number','Finite scalar required.');end
end
function check_objective(S,s,target)
    if target<max(s.objectiveMinUm,S.origin-5000)||target>min(s.objectiveMaxUm,S.origin+5000)
        error('MESZ5:Bounds','Objective target outside native/user window.');
    end
end
function unchanged(a,b)
    if abs(a.objectiveUm-b.objectiveUm)>0.051||abs(a.fastZUm-b.fastZUm)>0.051
        error('MESZ5:Changed','Focus changed since preparation.');
    end
end
function p=public_pending(p)
    if isempty(p),p=[];return;end
    if isfield(p,'before'),p=rmfield(p,'before');end
    if isfield(p,'baselinePool'),p=rmfield(p,'baselinePool');end
end
function write_new(path,value)
    if isfile(path),error('MESZ5:Replay','Audit/result file already exists.');end
    tmp=[path '.writing'];f=fopen(tmp,'w','n','UTF-8');
    if f<0,error('MESZ5:Write','Cannot write project audit.');end
    c=onCleanup(@()fclose(f));fprintf(f,'%s',jsonencode(value));clear c;
    [ok,msg]=movefile(tmp,path);if ~ok,error('MESZ5:Write','%s',msg);end
end
