% Mandatory: Do not modify ANY existing MES program, code, or installation file.
% Reconcile the ORIGINAL accepted native stack after the operator's dialog.
% No start/stop, focus, stage, intensity, task deletion or callback replacement.
% release_reference removes only this project's proven-completed appdata pointer.
read_reconciled_stack(mesReconcileNativeStackRequestFile);
function read_reconciled_stack(path)
    q=jsondecode(fileread(path));folder=fileparts(path);out=struct('id',q.id,'ok',false,'error','','hardwareCommandsSent',false);
    try
        if abs(posixtime(datetime('now','TimeZone','UTC'))-q.createdAt)>20,error('ReconcileStack:Fresh','Fresh read required');end
        key=['mesz_native_stack_' q.runId];if ~isappdata(groot,key),error('ReconcileStack:Owner','Original project reference absent');end
        s=getappdata(groot,key);sm=Singleton.getInstance('Task_SM');ao=Singleton.getInstance('DefaultAO');task=plain(ao,'zStackTask');
        out.state=char(plain(sm,'state'));out.sameNativeTask=isequal(task,s.task);out.matlabPid=feature('getpid');
        out.focus=mes_cached_focus();out.mode=mes_match_mode();out.nativeStarted=s.started;out.plan=s.configured;
        result=plain(task,'result');if isempty(result),error('ReconcileStack:NoResult','Original task has no result');end
        out.unitHandle=plain(result,'mUnitHandle');out.stopReason=char(plain(result,'stopReason'));
        out.freshResult=~isempty(out.unitHandle)&&~isequal(out.unitHandle,s.baselineUnit);
        z=plain(task,'zStackParams');secondary=plain(task,'secondaryTask');p=struct('task',serialized(task,'params'),'secondary',serialized(secondary,'params'), ...
            'deviceStart',plain(z,'deviceValuesStart'),'deviceInterm',plain(z,'deviceValuesInterm'),'deviceStop',plain(z,'deviceValuesStop'), ...
            'callbackEnabled',plain(task,'doCallbackEnabled'),'startOnTriggerEnabled',plain(task,'startOnTriggerEnabled'));
        out.profileUnchanged=isequal(p,s.profile);out.libraryUnchanged=isequal(serialized(ao,'scanPatterns'),s.library);
        out.expectedProfile=s.profile;out.actualProfile=p;
        out.objectiveUnchanged=abs(out.focus.objectiveUm-s.focus.objectiveUm)<=.051;
        out.aoReturnedToOrigin=abs(out.focus.fastZUm-s.focus.fastZUm)<=.051;
        active=plain(sm,'activeTask');out.activeTaskClass=class(active);out.activeIsStack=isequal(active,task);
        out.activeIsNativeRaster=isequal(active,plain(ao,'rasterScanTask'));out.activeIsSecondaryRaster=isequal(active,secondary);
        out.terminalIdentityConfirmed=strcmp(out.state,'Stopped')&&out.sameNativeTask&&out.nativeStarted&&out.freshResult&& ...
            isequal(plain(result,'stopReason'),Kpm2StopReasons.Finished)&&out.libraryUnchanged&&out.objectiveUnchanged&&out.aoReturnedToOrigin&&out.mode.ao2pConfirmed;
        approved=s.profile;approved.deviceStart.AO=10;approved.deviceInterm.AO=10;approved.deviceStop.AO=10;
        out.onlyOperatorAO15To10=s.profile.deviceStart.AO==15&&s.profile.deviceInterm.AO==15&&s.profile.deviceStop.AO==15&&isequal(canonical(p),canonical(approved));
        out.canReconcileFinished=out.terminalIdentityConfirmed&&out.profileUnchanged;
        if strcmp(q.action,'release_reference')
            if ~out.canReconcileFinished||~isequal(canonical(out.unitHandle),canonical(q.expectedUnit)),error('ReconcileStack:Changed','Original terminal result changed');end
            rmappdata(groot,key);out.projectReferenceReleased=true;
        elseif strcmp(q.action,'release_reference_operator_power10')
            if ~out.terminalIdentityConfirmed||~out.onlyOperatorAO15To10||~isequal(canonical(out.unitHandle),canonical(q.expectedUnit)),error('ReconcileStack:Changed','Terminal outcome or exact approved AO15to10 change differs');end
            rmappdata(groot,key);out.projectReferenceReleased=true;out.operatorApprovedCurrentAOPower=10;
        elseif ~strcmp(q.action,'read'),error('ReconcileStack:Action','Read or proven reference release only');end
        out.ok=true;
    catch e,out.error=[e.identifier ': ' e.message];end
    f=fopen(fullfile(folder,'report.json'),'w','n','UTF-8');c=onCleanup(@()fclose(f));fprintf(f,'%s',jsonencode(out));disp(fullfile(folder,'report.json'));
end
function v=canonical(v),v=jsondecode(jsonencode(v));end
function v=serialized(o,key),p=plain(o,key);v=canonical(p.toStruct());end
function v=plain(o,key)
    mc=metaclass(o);p=mc.PropertyList(strcmp({mc.PropertyList.Name},key));
    if isempty(p)||any(strcmp({mc.MethodList.Name},'subsref'))||~ischar(p.GetAccess)||~strcmp(p.GetAccess,'public')||p.Dependent||p.GetObservable||~isempty(p.GetMethod),error('ReconcileStack:Stored','Unsafe stored read');end
    v=o.(key);
end
