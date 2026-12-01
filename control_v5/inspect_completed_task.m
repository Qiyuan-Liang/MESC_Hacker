% Mandatory: Do not modify ANY existing MES program, code, or installation file.
% Read-only reconciliation. Does not start/stop/retry any acquisition.
mesz5_completed();
function mesz5_completed()
    sm=Singleton.getInstance('Task_SM');t=read(sm,'activeTask');
    report=struct('state',char(read(sm,'state')),'taskClass',class(t), ...
        'doCallbackEnabled',read(t,'doCallbackEnabled'),'evalCount',numel(read(t,'evalAtEnd')), ...
        'result',struct(),'hardwareCommandsSent',false);
    r=read(t,'result');report.resultClass=class(r);report.resultSize=size(r);
    if ~isempty(r)
        for name={'name','mUnitHandle','stopReason','backgroundPoolElement'}
            key=name{1};v=read(r,key);
            if ischar(v)||isnumeric(v)||islogical(v),report.result.(key)=v;
            else,report.result.(key)=struct('class',class(v),'size',size(v));end
        end
        report.finished=isequal(read(r,'stopReason'),Kpm2StopReasons.Finished);
    end
    if isprop(t,'mUnitHandle'),try,report.taskUnit=read(t,'mUnitHandle');catch,end;end
    if ~isempty(r)
        pool=read(r,'backgroundPoolElement');
        if ~isempty(pool),report.image=describe(read(pool,'image'),0);end
    end
    f=fopen(fullfile(fileparts(mfilename('fullpath')),'completed_task.json'),'w','n','UTF-8');
    c=onCleanup(@()fclose(f));fprintf(f,'%s',jsonencode(report));clear c;
    fprintf('Completed task read-only report written.\n');
end
function out=describe(v,depth)
    out=struct('class',class(v),'size',size(v));
    if depth>3,return;end
    if isnumeric(v)||islogical(v),if numel(v)<20,out.value=v;end
    elseif ischar(v),out.value=v;
    elseif isstruct(v)&&isscalar(v)
        out.fields=struct();n=fieldnames(v);for k=1:numel(n),out.fields.(n{k})=describe(v.(n{k}),depth+1);end
    elseif iscell(v)
        out.items={};for k=1:min(numel(v),8),out.items{end+1}=describe(v{k},depth+1);end
    elseif isobject(v)&&isscalar(v)
        mc=metaclass(v);out.properties={mc.PropertyList.Name};out.fields=struct();
        for k=1:numel(out.properties)
            key=out.properties{k};try,out.fields.(key)=describe(read(v,key),depth+1);catch,end
        end
    end
end
function v=read(o,key)
    if isstruct(o),v=o.(key);return;end
    mc=metaclass(o);if any(strcmp({mc.MethodList.Name},'subsref')),error('MESZ5:Index','Custom indexing.');end
    p=mc.PropertyList(strcmp({mc.PropertyList.Name},key));
    if isempty(p)||~ischar(p.GetAccess)||~strcmp(p.GetAccess,'public')||p.Dependent||p.GetObservable||~isempty(p.GetMethod)
        error('MESZ5:Property','Unsafe stored read.');
    end
    v=o.(key);
end
