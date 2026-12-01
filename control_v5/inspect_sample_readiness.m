% Mandatory: Do not modify ANY existing MES program, code, or installation file.
% Passive stored-state and class-contract inspection only. No getters, copies,
% constructors, callbacks, disposal, focus, acquisition, illumination or serial.
mes_sample_readiness();
function mes_sample_readiness()
    root=fileparts(mfilename('fullpath'));folder=fullfile(root,'runtime',['sample_readiness_' strrep(char(java.util.UUID.randomUUID()),'-','')]);mkdir(folder);
    r=struct('hardwareCommandsSent',false,'objectsCreated',false,'taskCopiesCreated',false,'methodsExecuted',{{'existing serializers only'}});
    r.classes=struct();
    names={'MESSignal','Singleton','Task_SM','Task','FullFrameTaskIF','AORasterScanTask','AOZStackTask','Sequence','AO_HSIOmode','DefaultAO','SpecialScanProtocol'};
    for j=1:numel(names)
        mc=meta.class.fromName(names{j});v=struct('path',which(names{j}),'methods',{{}},'properties',{{}},'events',{{}},'superclasses',{{}});
        if ~isempty(mc)
            v.superclasses={mc.SuperclassList.Name};
            for k=1:numel(mc.MethodList)
                m=mc.MethodList(k);
                if ischar(m.Access)&&strcmp(m.Access,'public')&&~isempty(regexpi(m.Name,'delete|dispose|release|unregister|register|copy|clear|remove|finish|stop|reset|listener|state','once'))
                    v.methods{end+1}=struct('name',m.Name,'definingClass',m.DefiningClass.Name,'inputs',{m.InputNames},'outputs',{m.OutputNames},'static',m.Static);
                end
            end
            for k=1:numel(mc.PropertyList)
                p=mc.PropertyList(k);v.properties{end+1}=struct('name',p.Name,'public',ischar(p.GetAccess)&&strcmp(p.GetAccess,'public'),'dependent',p.Dependent,'getter',~isempty(p.GetMethod),'observable',p.GetObservable);
            end
            v.events={mc.EventList.Name};
        end
        r.classes.(names{j})=v;
    end
    r.focus=mes_cached_focus();r.mode=mes_match_mode();
    sm=Singleton.getInstance('Task_SM');r.state=char(plain(sm,'state'));r.taskReferences=struct();
    for key={'activeTask','validatorTask','lastTask'}
        try,o=plain(sm,key{1});r.taskReferences.(key{1})=describe(o);catch e,r.taskReferences.(key{1})=struct('notRead',e.identifier);end
    end
    ao=Singleton.getInstance('DefaultAO');c=plain(ao,'scanPatterns');p=plain(c,'protocol');
    r.protocol=p.toStruct();r.mainPatternStored=plain(p,'mainPatternIndex');
    special=plain(ao,'specialScanTask');r.alignmentEnabled=plain(special,'alignToSpaceViewportEnabled');
    sr=plain(special,'result');r.specialTask=struct('class',class(special),'result',struct());
    if ~isempty(sr)
        r.specialTask.result=struct('unitHandle',plain(sr,'mUnitHandle'),'stopReason',char(plain(sr,'stopReason')));
        pool=plain(sr,'backgroundPoolElement');r.specialTask.result.pool=struct('class',class(pool),'size',size(pool));
    end
    raster=plain(ao,'rasterScanTask');v=plain(raster,'viewport');g=plain(v,'geomTrans');q=plain(plain(g,'m_rot'),'e');
    r.rasterResult=result_info(raster);r.activeResult=result_info(plain(sm,'activeTask'));
    r.rasterViewport=struct('widthUm',plain(v,'width'),'heightUm',plain(v,'height'),'pixelNumberX',plain(v,'pixelNumberX'),'pixelNumberY',plain(v,'pixelNumberY'),'translationUm',plain(g,'m_transl'),'rotationWXYZ',q);
    r.projectRootAppdata={};keys=fieldnames(getappdata(groot));
    for j=1:numel(keys)
        if startsWith(keys{j},'mesz')||startsWith(keys{j},'mesroi')
            value=getappdata(groot,keys{j});row=struct('key',keys{j},'class',class(value),'size',size(value));
            if isa(value,'handle'),row.reference=describe(value);end
            r.projectRootAppdata{end+1}=row;
        end
    end
    r.captureControls={};hs=findall(groot,'Type','uicontrol');
    for j=1:numel(hs)
        txt=get(hs(j),'String');
        if ~ischar(txt)||isempty(txt)||~isrow(txt),continue;end
        if isempty(regexpi(strtrim(txt),'^(Capture|Start scan|Live)$','once')),continue;end
        cb=get(hs(j),'Callback');row=struct('text',txt,'tag',get(hs(j),'Tag'),'enable',get(hs(j),'Enable'),'visible',get(hs(j),'Visible'));
        if isa(cb,'function_handle'),info=functions(cb);row.callback=struct('function',info.function,'file',info.file);end
        r.captureControls{end+1}=row;
    end
    fid=fopen(fullfile(folder,'report.json'),'w','n','UTF-8');cleanup=onCleanup(@()fclose(fid));fprintf(fid,'%s',jsonencode(r));disp(folder);
end
function r=result_info(task)
    r=struct('class',class(task));v=plain(task,'result');
    if isempty(v),return;end
    r.unitHandle=plain(v,'mUnitHandle');r.stopReason=char(plain(v,'stopReason'));pool=plain(v,'backgroundPoolElement');r.poolClass=class(pool);
    if ~isempty(pool)
        image=plain(pool,'image');r.imageClass=class(image);
        if strcmp(class(image),'MultiChannelImageWithViewport')
            pixels=plain(image,'image');r.pixelShape=size(pixels);r.pixelClass=class(pixels);r.channels=plain(image,'channelList');
        end
    end
end
function d=describe(o)
    d=struct('class',class(o),'size',size(o));
    if isempty(o),return;end
    if ~isobject(o),return;end
    for key={'params','viewport','secondaryTask','sequence','result'}
        try,v=plain(o,key{1});d.(key{1})=struct('class',class(v),'size',size(v));catch,end
    end
end
function v=plain(o,key)
    mc=metaclass(o);p=mc.PropertyList(strcmp({mc.PropertyList.Name},key));
    if isempty(p)||any(strcmp({mc.MethodList.Name},'subsref'))||~ischar(p.GetAccess)||~strcmp(p.GetAccess,'public')||p.Dependent||p.GetObservable||~isempty(p.GetMethod),error('Readiness:Stored','Unsafe stored read');end
    v=o.(key);
end
