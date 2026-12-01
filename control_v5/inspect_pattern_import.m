% Mandatory: Do not modify ANY existing MES program, code, or installation file.
% Passive existing-state/metadata audit only. No constructor, callback, setter,
% hardware getter, task copy, acquisition, axis, illumination or serial command.
mes_import_inspect(mesImportAuditRequestFile);
function mes_import_inspect(path)
    q=jsondecode(fileread(path));folder=fileparts(path);
    r=struct('id',q.id,'ok',false,'error','','hardwareCommandsSent',false,'callbacksExecuted',false,'objectsConstructed',false);
    try
        if ~strcmp(q.action,'inspect')||abs(posixtime(datetime('now','TimeZone','UTC'))-q.createdAt)>20,error('ImportAudit:Request','Fresh passive inspect required');end
        if ~Singleton.exists('Task_SM')||~Singleton.exists('DefaultAO'),error('ImportAudit:Absent','Existing MES required');end
        sm=Singleton.getInstance('Task_SM');r.taskState=char(plain(sm,'state'));
        ao=Singleton.getInstance('DefaultAO');c=plain(ao,'scanPatterns');t=plain(ao,'specialScanTask');
        p=plain(c,'protocol');r.collection=c.toStruct();r.protocol=p.toStruct();r.alignmentEnabled=plain(t,'alignToSpaceViewportEnabled');
        r.focus=mes_cached_focus();r.hardwareMode=mes_match_mode();r.patterns={};
        ps=plain(c,'patterns');
        for j=1:numel(ps)
            row=struct('nativeIndex',j,'class',class(ps(j)),'stored',struct());
            props=metaclass(ps(j)).PropertyList;
            for k=1:numel(props)
                pp=props(k);
                if ischar(pp.GetAccess)&&strcmp(pp.GetAccess,'public')&&~pp.Dependent&&~pp.GetObservable&&isempty(pp.GetMethod)
                    v=plain(ps(j),pp.Name);
                    if isnumeric(v)||islogical(v)||ischar(v),row.stored.(pp.Name)=v;end
                end
            end
            r.patterns{end+1}=row;
        end
        r.classes=struct();
        for name={'ScanPatternCollection','AOSpecialScanTask','SpecialScanProtocol','ScanPattern','LineScanPattern','ChessboardScanPattern'}
            mc=meta.class.fromName(name{1});rows={};
            for k=1:numel(mc.MethodList)
                m=mc.MethodList(k);
                if ischar(m.Access)&&strcmp(m.Access,'public')&&~isempty(regexpi(m.Name,'load|import|struct|pattern|sample|drift|calculate|copyFrom','once'))
                    rows{end+1}=struct('name',m.Name,'inputs',{m.InputNames},'outputs',{m.OutputNames},'static',m.Static);
                end
            end
            r.classes.(name{1})=rows;
        end
        r.importFunctions=struct();
        for name={'loadPatterns','loadMultipleSettings','loadMultipleSettingsDlg'}
            r.importFunctions.(name{1})=struct('path',which(name{1}),'help',help(name{1}),'nargin',nargin(name{1}),'nargout',nargout(name{1}));
        end
        r.modalFigures={};figs=findall(groot,'Type','figure');
        for j=1:numel(figs),if strcmp(get(figs(j),'WindowStyle'),'modal'),r.modalFigures{end+1}=get(figs(j),'Name');end;end
        r.controls={};hs=findall(groot,'Type','uicontrol');
        for j=1:numel(hs)
            txt=get(hs(j),'String');if ischar(txt),texts=cellstr(txt);elseif iscell(txt),texts=txt;else,continue;end
            if isempty(regexpi(strjoin(texts,' | '),'Patterns|Pattern [0-9]|PMT is|Load all selected|Device positions|Scanning parameters','once')),continue;end
            row=struct('tag',get(hs(j),'Tag'),'style',get(hs(j),'Style'),'text',{texts},'value',get(hs(j),'Value'),'visible',visible(hs(j)),'enable',get(hs(j),'Enable'));
            cb=get(hs(j),'Callback');if isa(cb,'function_handle'),f=functions(cb);row.callback=struct('function',f.function,'file',f.file);elseif ischar(cb),row.callback=cb;end
            r.controls{end+1}=row;
        end
        r.ok=true;
    catch e,r.error=[e.identifier ': ' e.message];r.stack=e.stack;end
    out=fullfile(folder,'report.json');if isfile(out),error('ImportAudit:Replay','Audit exists');end
    f=fopen(out,'w','n','UTF-8');cleanup=onCleanup(@()fclose(f));fprintf(f,'%s',jsonencode(r));disp(out);
end
function v=plain(o,key)
    mc=metaclass(o);p=mc.PropertyList(strcmp({mc.PropertyList.Name},key));
    if isempty(p)||any(strcmp({mc.MethodList.Name},'subsref'))||~ischar(p.GetAccess)||~strcmp(p.GetAccess,'public')||p.Dependent||p.GetObservable||~isempty(p.GetMethod),error('ImportAudit:Stored','Unsafe stored read');end
    v=o.(key);
end
function flag=visible(h)
    flag=true;while isgraphics(h),if isprop(h,'Visible')&&strcmp(get(h,'Visible'),'off'),flag=false;return;end;h=get(h,'Parent');end
end
