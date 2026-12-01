% Mandatory: Do not modify ANY existing MES program, code, or installation file.
% Read MES-owned cached device fields only. No hardware getters or GUI dependency.
focus_cache();
function focus_cache()
    mgr=Singleton.getInstance('MesDeviceManager');map=safe(mgr,'deviceMap');names=keys(map);out=struct('devices',{{}},'gui',{{}},'hardwareCommandsSent',false);
    for i=1:numel(names)
        if isempty(regexpi(names{i},'FastZ|Objective','once')),continue;end
        o=map(names{i});r=struct('key',names{i},'class',class(o),'fields',struct());
        for key={'position','labelingOrigin','present','name','hasPositionFeedback','conversionIdx','resolution'}
            try,v=safe(o,key{1});if isnumeric(v)||islogical(v)||ischar(v),r.fields.(key{1})=v;end;catch e,r.fields.([key{1} 'Unavailable'])=e.message;end
        end
        out.devices{end+1}=r;
    end
    for tag={'vfAbsoluteObjective','vfAbsoluteFastZ'}
        hs=findall(groot,'Type','uicontrol','Tag',tag{1});for j=1:numel(hs),out.gui{end+1}=struct('tag',tag{1},'value',get(hs(j),'Value'));end
    end
    folder=fullfile(fileparts(mfilename('fullpath')),'runtime',['focus_cache_' strrep(char(java.util.UUID.randomUUID()),'-','')]);mkdir(folder);
    f=fopen(fullfile(folder,'report.json'),'w','n','UTF-8');cleanup=onCleanup(@()fclose(f));fprintf(f,'%s',jsonencode(out));disp(folder);
end
function v=safe(o,name)
    mc=metaclass(o);p=mc.PropertyList(strcmp({mc.PropertyList.Name},name));
    if isempty(p)||any(strcmp({mc.MethodList.Name},'subsref'))||~ischar(p.GetAccess)||~strcmp(p.GetAccess,'public')||p.Dependent||p.GetObservable||~isempty(p.GetMethod),error('MESFocus:Unsafe','Not a plain public stored field');end
    v=o.(name);
end
