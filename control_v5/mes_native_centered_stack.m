% Mandatory: Do not modify ANY existing MES program, code, or installation file.
% Explicit one-shot native-owned AO stack for this supervised slide test.
% Runtime stack configuration only; no copies, callback replacement, task deletion,
% illumination/serial command, stage/objective move or native-file handle.
mes_native_centered_run(mesNativeCenteredStackRequestFile);
function mes_native_centered_run(path)
    q=jsondecode(fileread(path));folder=fileparts(path);key=['mesz_native_stack_' q.runId];
    reply=struct('id',q.id,'ok',false,'error','','configurationAttempted',false,'startAttempted',false,'taskCopiesCreated',false);
    try
        if abs(posixtime(datetime('now','TimeZone','UTC'))-q.createdAt)>20,error('NativeCentered:Expired','Fresh request required');end
        if ~Singleton.exists('Task_SM')||~Singleton.exists('DefaultAO'),error('NativeCentered:Absent','Existing MES required');end
        sm=Singleton.getInstance('Task_SM');ao=Singleton.getInstance('DefaultAO');t=plain(ao,'zStackTask');focus=[];
        if isequal(plain(sm,'state'),TaskStates.Stopped),focus=mes_cached_focus();end
        if strcmp(q.action,'configure')
            if isappdata(groot,key)||isfile(fullfile(q.runFolder,'configuration_attempt.json')),error('NativeCentered:Replay','Configuration already consumed');end
            if ~isequal(plain(sm,'state'),TaskStates.Stopped)||~ao_mode()||~isequal(plain(sm,'validatorTask'),t)
                error('NativeCentered:State','Stopped native stack tab in AO2P required');
            end
            reply.focusReceiptComparison=struct('rawEqual',isequal(focus,q.expectedFocus),'jsonNormalizedEqual',isequal(canonical(focus),canonical(q.expectedFocus)));
            if ~reply.focusReceiptComparison.jsonNormalizedEqual||~isempty(plain(t,'evalAtEnd')),error('NativeCentered:Changed','Focus changed or native end callback is nonempty');end
            g=geometry(t);beforeProfile=profile(t);library=serialized(ao,'scanPatterns');
            if ~isequal(g.rotationWXYZ,[1;0;0;0])||abs(g.secondaryZ-focus.sumUm)>1e-7||g.stepUm~=4||g.layers~=7
                error('NativeCentered:Geometry','Require existing axis-aligned 7-plane/4um source at current focus');
            end
            if ~isequal(g.deviceStart,g.deviceInterm)||~isequal(g.deviceStart,g.deviceStop)||g.average~=g.secondaryAverage||g.average<1||g.average>50
                error('NativeCentered:Profile','Variable/unknown acquisition profile');
            end
            endpoints=focus.fastZUm+[-12 12];native_bounds(endpoints);
            s=struct('task',t,'focus',focus,'profile',beforeProfile,'library',library,'beforeGeometry',g, ...
                'expiresAt',q.expiresAt,'runFolder',q.runFolder,'started',false,'minAO',endpoints(1),'maxAO',endpoints(2));
            setappdata(groot,key,s);
            write(fullfile(q.runFolder,'configuration_attempt.json'),struct('focus',focus,'beforeGeometry',g,'firstZUm',focus.sumUm-12,'lastZUm',focus.sumUm+12));
            reply.configurationAttempted=true;
            % User explicitly requested runtime configuration of the native stack.
            % These verified public setters change the displayed native plan, not
            % the installation/config files or any source acquisition task copy.
            t.disableAutoZMode();t.setZMode(ZStackModes.Fast);t.setStartDistance(-12);
            actual=geometry(t);
            if ~strcmp(actual.mode,'Fast')||actual.autoZ||actual.stepUm~=4||actual.layers~=7||abs(actual.firstZ-(focus.sumUm-12))>1e-7|| ...
                    ~isequal(profile(t),beforeProfile)||~isequal(serialized(ao,'scanPatterns'),library)||~isequal(mes_cached_focus(),focus)
                error('NativeCentered:Readback','Native plan or collateral state differs; no start/retry/restore');
            end
            s.configured=actual;setappdata(groot,key,s);reply.configured=actual;reply.focus=focus;
        elseif any(strcmp(q.action,{'start','status','release'}))
            if ~isappdata(groot,key),error('NativeCentered:Owner','Missing one-shot native task receipt');end
            s=getappdata(groot,key);if ~isequal(s.task,t),error('NativeCentered:TaskChanged','Native task identity changed');end
            if strcmp(q.action,'start')
                if s.started||isfile(fullfile(s.runFolder,'start_attempt.json')),error('NativeCentered:Replay','Start already consumed');end
                if posixtime(datetime('now','TimeZone','UTC'))>s.expiresAt||~isequal(focus,s.focus)||~isequal(geometry(t),s.configured)|| ...
                        ~isequal(profile(t),s.profile)||~isequal(serialized(ao,'scanPatterns'),s.library)|| ...
                        ~isequal(plain(sm,'state'),TaskStates.Stopped)||~isequal(plain(sm,'validatorTask'),t)||~ao_mode()
                    error('NativeCentered:Changed','Prepared plan/pose/profile/state changed; no start');
                end
                if ~isempty(plain(t,'evalAtEnd')),error('NativeCentered:Callback','End callback changed');end
                old=plain(t,'result');s.baselineUnit=[];if ~isempty(old),s.baselineUnit=plain(old,'mUnitHandle');end
                s.started=true;setappdata(groot,key,s);write(fullfile(s.runFolder,'start_attempt.json'),struct('runId',q.runId,'plan',s.configured,'focus',s.focus));
                reply.startAttempted=true;accepted=t.start();reply.accepted=accepted;
                if ~isequal(accepted,true),error('NativeCentered:Unknown','Native start did not acknowledge true; no retry');end
            end
            reply.state=char(plain(sm,'state'));reply.finished=false;
            if isequal(plain(sm,'state'),TaskStates.Stopped),reply.focus=mes_cached_focus();
            else,reply.focus=struct('readDeferredUntilStopped',true);end
            if strcmp(q.action,'status')||strcmp(q.action,'release')
                if ~s.started,error('NativeCentered:NotStarted','No start attempt');end
                if isequal(plain(sm,'state'),TaskStates.Stopped)
                    if abs(reply.focus.objectiveUm-s.focus.objectiveUm)>.051||reply.focus.fastZUm<s.minAO-.051||reply.focus.fastZUm>s.maxAO+.051
                        error('NativeCentered:Focus','Focus outside accepted AO stack envelope; no correction');
                    end
                    result=plain(t,'result');unit=plain(result,'mUnitHandle');
                    active=plain(sm,'activeTask');knownHandoff=isequal(active,plain(ao,'rasterScanTask'))||isequal(active,plain(t,'secondaryTask'));
                    reply.nativeReturnedToRaster=~isequal(active,t)&&knownHandoff;
                    if (~isequal(active,t)&&~knownHandoff)||isempty(unit)||isequal(unit,s.baselineUnit)||~isequal(plain(result,'stopReason'),Kpm2StopReasons.Finished)
                        error('NativeCentered:Result','No exact new Finished native stack result');
                    end
                    if ~isequal(profile(t),s.profile)||~isequal(serialized(ao,'scanPatterns'),s.library)
                        error('NativeCentered:Collateral','Acquisition profile or ROI library changed');
                    end
                    reply.finished=true;reply.unitHandle=unit;reply.stopReason='Finished';reply.plan=s.configured;reply.nativeOwnedTask=true;
                    if strcmp(q.action,'release'),rmappdata(groot,key);reply.projectReferenceReleased=true;end
                elseif strcmp(q.action,'release'),error('NativeCentered:Busy','No release while running');end
            end
        else,error('NativeCentered:Action','Unsupported action');end
        reply.ok=true;
    catch e,reply.error=[e.identifier ': ' e.message];reply.stack=e.stack;end
    write(fullfile(folder,'reply.json'),reply);
end
function g=geometry(t)
    p=plain(t,'zStackParams');vp=plain(p,'firstLayer');gt=plain(vp,'geomTrans');r=plain(t,'secondaryTask');sv=plain(r,'viewport');sg=plain(sv,'geomTrans');
    first=plain(gt,'m_transl');secondary=plain(sg,'m_transl');q=plain(plain(gt,'m_rot'),'e');
    g=struct('firstZ',first(3),'firstXY',first(1:2),'secondaryZ',secondary(3),'rotationWXYZ',q(:),'stepUm',plain(plain(p,'stepSize'),'value'), ...
        'nx',plain(vp,'pixelNumberX'),'ny',plain(vp,'pixelNumberY'),'widthUm',plain(vp,'width'),'heightUm',plain(vp,'height'), ...
        'layers',plain(plain(p,'layerNumber'),'value'),'mode',char(plain(p,'mode')),'autoZ',plain(t,'autoZModeEnabled'), ...
        'average',plain(plain(plain(t,'params'),'average'),'value'),'secondaryAverage',plain(plain(plain(r,'params'),'average'),'value'), ...
        'deviceStart',plain(p,'deviceValuesStart'),'deviceInterm',plain(p,'deviceValuesInterm'),'deviceStop',plain(p,'deviceValuesStop'));
end
function p=profile(t)
    z=plain(t,'zStackParams');r=plain(t,'secondaryTask');p=struct('task',serialized(t,'params'), ...
        'secondary',serialized(r,'params'),'deviceStart',plain(z,'deviceValuesStart'),'deviceInterm',plain(z,'deviceValuesInterm'),'deviceStop',plain(z,'deviceValuesStop'), ...
        'callbackEnabled',plain(t,'doCallbackEnabled'),'startOnTriggerEnabled',plain(t,'startOnTriggerEnabled'));
end
function native_bounds(points)
    if any(points<-1000)||any(points>1000),error('NativeCentered:Bounds','AO exceeds existing user envelope');end
    hs=findall(groot,'Type','uicontrol','Tag','vfAbsoluteFastZ','Style','edit');
    if isempty(hs),error('NativeCentered:Bounds','No native AO validation fields');end
    for k=1:numel(hs)
        w=getappdata(hs(k),'objdata');if ~strcmp(class(w),'valuefield'),error('NativeCentered:Bounds','Unknown native AO validation widget');end
        d=builtin('struct',w);if any(points<d.min)||any(points>d.max),error('NativeCentered:Bounds','AO exceeds native validation bounds');end
    end
end
function v=canonical(v),v=jsondecode(jsonencode(v));end
function v=serialized(o,key),p=plain(o,key);v=canonical(p.toStruct());end
function yes=ao_mode(),m=mes_match_mode();yes=m.ao2pConfirmed;end
function v=plain(o,key)
    mc=metaclass(o);p=mc.PropertyList(strcmp({mc.PropertyList.Name},key));
    if isempty(p)||any(strcmp({mc.MethodList.Name},'subsref'))||~ischar(p.GetAccess)||~strcmp(p.GetAccess,'public')||p.Dependent||p.GetObservable||~isempty(p.GetMethod),error('NativeCentered:Stored','Unsafe stored read');end
    v=o.(key);
end
function write(path,value)
    if isfile(path),error('NativeCentered:Replay','Audit already exists');end
    fid=fopen(path,'w','n','UTF-8');if fid<0,error('NativeCentered:Audit','Cannot persist audit');end
    c=onCleanup(@()fclose(fid));fprintf(fid,'%s',jsonencode(value));
end
