% Mandatory: Do not modify ANY existing MES program, code, or installation file.
% Documented task copy only. No setter, start, hardware getter or callback.
% Retain this project-owned copy under a project-only root appdata key.
mesz5_copy_probe();
function mesz5_copy_probe()
    if ~Singleton.exists('Task_SM'),error('MESZ5:State','No existing Task_SM.');end
    sm=Singleton.getInstance('Task_SM');
    if ~isequal(read(sm,'state'),TaskStates.Stopped),error('MESZ5:Busy','MES not stopped.');end
    source=read(sm,'validatorTask');
    if ~strcmp(class(source),'AOZStackTask'),error('MESZ5:Task','Require native stack validator.');end
    key='mesz5_owned_probe_copy';
    if isappdata(groot,key),error('MESZ5:Repeat','Copy probe already retained; do not create duplicates.');end
    target=copy(source);setappdata(groot,key,target);
    paths={{'zStackParams'},{'zStackParams','firstLayer'}, ...
        {'zStackParams','firstLayer','geomTrans'},{'zStackParams','stepSize'}, ...
        {'zStackParams','layerNumber'},{'params'},{'params','average'}, ...
        {'secondaryTask'},{'secondaryTask','params'},{'secondaryTask','viewport'}, ...
        {'secondaryTask','protocol'}};
    report=struct('hardwareCommandsSent',false,'independence',{{}});
    for k=1:numel(paths)
        a=source;b=target;
        for j=1:numel(paths{k}),a=read(a,paths{k}{j});b=read(b,paths{k}{j});end
        report.independence{end+1}=struct('path',strjoin(paths{k},'.'), ...
            'class',class(a),'sourceIsHandle',isa(a,'handle'),'sameReference',isa(a,'handle')&&a==b);
    end
    f=fopen(fullfile(fileparts(mfilename('fullpath')),'copy_contract.json'),'w','n','UTF-8');
    c=onCleanup(@()fclose(f));fprintf(f,'%s',jsonencode(report));clear c;
    fprintf('Project task copy retained. Independence report written; no setters/start.\n');
end
function v=read(o,key)
    mc=metaclass(o);if any(strcmp({mc.MethodList.Name},'subsref')),error('MESZ5:Index','Custom indexing.');end
    p=findprop(o,key);
    if isempty(p)||~ischar(p.GetAccess)||~strcmp(p.GetAccess,'public')||p.Dependent||p.GetObservable||~isempty(p.GetMethod)
        error('MESZ5:Property','Unsafe stored read.');
    end
    v=o.(key);
end
