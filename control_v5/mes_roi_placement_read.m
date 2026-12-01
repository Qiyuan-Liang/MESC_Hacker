% Mandatory: Do not modify ANY existing MES program, code, or installation file.
% Read-only placement metadata; no Focusing controls or task copies/setters.
placement_read(mesRoiRequestFile);
function placement_read(path)
    q=jsondecode(fileread(path));folder=fileparts(path);r=struct('id',q.id,'ok',false,'uncertain',false,'error','');
    try
        if ~strcmp(q.action,'inspect')||abs(posixtime(datetime('now','TimeZone','UTC'))-q.createdAt)>15,error('Placement:Request','Fresh inspect request required');end
        sm=Singleton.getInstance('Task_SM');if ~isequal(plain(sm,'state'),TaskStates.Stopped),error('Placement:Busy','MES must be stopped');end
        f=mes_cached_focus();ao=Singleton.getInstance('DefaultAO');t=plain(ao,'rasterScanTask');v=plain(t,'viewport');g=plain(v,'geomTrans');e=plain(plain(g,'m_rot'),'e');e=e(:);w=e(1);x=e(2);y=e(3);z=e(4);
        rot=[1-2*(y*y+z*z),2*(x*y-z*w),2*(x*z+y*w);2*(x*y+z*w),1-2*(x*x+z*z),2*(y*z-x*w);2*(x*z-y*w),2*(y*z+x*w),1-2*(x*x+y*y)];
        r.snapshot=struct('objectiveUm',f.objectiveUm,'fastZUm',f.fastZUm,'focusSource',f.source,'translation',plain(g,'m_transl'), ...
            'rotation',rot,'width',plain(v,'width'),'height',plain(v,'height'),'stopped',true,'mode',mes_match_mode());r.ok=true;
    catch e,r.error=[e.identifier ': ' e.message];end
    fid=fopen(fullfile(folder,'reply.json'),'w','n','UTF-8');cleanup=onCleanup(@()fclose(fid));fprintf(fid,'%s',jsonencode(r));
end
function v=plain(o,key)
    mc=metaclass(o);p=mc.PropertyList(strcmp({mc.PropertyList.Name},key));
    if isempty(p)||any(strcmp({mc.MethodList.Name},'subsref'))||~ischar(p.GetAccess)||~strcmp(p.GetAccess,'public')||p.Dependent||p.GetObservable||~isempty(p.GetMethod),error('Placement:Stored','Unsafe stored read');end
    v=o.(key);
end
