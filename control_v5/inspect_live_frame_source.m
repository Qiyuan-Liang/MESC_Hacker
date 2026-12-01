% Mandatory: Do not modify ANY existing MES program, code, or installation file.
% Read the existing Live display and stored task metadata only. No image export,
% callback, timer, task construction, focus, illumination, or acquisition command.
inspect_live_frame_source_readonly();

function inspect_live_frame_source_readonly()
    report=struct('hardwareCommandSent',false,'state','','activeClass','','mode','', ...
        'matlabPid',feature('getpid'),'display',mes_match_mode(),'liveWindows',{{}},'contracts',struct(),'pool',struct());
    if Singleton.exists('Task_SM')
        sm=Singleton.getInstance('Task_SM');
        report.state=char(read_field(sm,'state'));
        task=read_field(sm,'activeTask');report.activeClass=class(task);
        if strcmp(report.activeClass,'AORasterScanTask')
            report.mode=char(read_field(task,'mode'));
            report.rasterAverage=read_field(read_field(read_field(task,'params'),'average'),'value');
            if strcmp(report.state,'Running')&&strcmp(report.mode,'Live')&&report.display.ao2pConfirmed
                mc=metaclass(task);m=mc.MethodList(strcmp({mc.MethodList.Name},'getLastImage'));
                if numel(m)==1&&strcmp(m.Access,'public')&&isequal(m.InputNames,{'obj'})&&isequal(m.OutputNames,{'images'})
                    latest=task.getLastImage();
                    if ~isequal(read_field(sm,'activeTask'),task)||~strcmp(char(read_field(task,'mode')),'Live')|| ...
                            ~strcmp(char(read_field(sm,'state')),'Running')
                        error('LiveInspect:Changed','Native Live operation changed during the buffer read.');
                    end
                    report.latest=describe_latest(latest);
                end
            end
        end
    end
    if Singleton.exists('BackgroundPool')
        elems=read_field(Singleton.getInstance('BackgroundPool'),'elements');
        report.pool=struct('size',size(elems),'class',class(elems),'elements',{{}});
        for i=1:min(numel(elems),16)
            if iscell(elems),element=elems{i};else,element=elems(i);end
            if ~strcmp(class(element),'BackgroundPoolElement'),continue;end
            img=read_field(element,'image');stamp=read_field(element,'time');
            info=struct('timeClass',class(stamp),'time',[],'z',[],'shape',[]);
            if isnumeric(stamp)&&isscalar(stamp),info.time=stamp;end
            if strcmp(class(img),'MultiChannelImageWithViewport')
                view=read_field(img,'viewport');origin=read_field(read_field(view,'geomTrans'),'m_transl');
                info.z=origin(3);info.shape=size(read_field(img,'image'));
            end
            report.pool.elements{end+1}=info;
        end
    end
    names={'BackgroundPool','BackgroundPoolElement','LiveWindowManager','liveWindow', ...
        'MultiChannelImageWithViewport','AORasterScanTask'};
    for idx=1:numel(names)
        mc=meta.class.fromName(names{idx});
        if ~isempty(mc)
            p=mc.PropertyList;m=mc.MethodList;
            public=arrayfun(@(q)ischar(q.GetAccess)&&strcmp(q.GetAccess,'public')&&~q.Dependent&&isempty(q.GetMethod),p);
            report.contracts.(names{idx})=struct('storedProperties',{{p(public).Name}}, ...
                'methodNames',{{m.Name}},'existingSingleton',Singleton.exists(names{idx}));
        end
    end
    windows=findall(groot,'Type','figure','Name','Live window');
    for i=1:numel(windows)
        win=windows(i);record=struct('label',{{}},'images',{{}});
        labels=findall(win,'Type','text');
        for j=1:numel(labels)
            value=get(labels(j),'String');
            if ischar(value)&&contains(value,'age:'),record.label{end+1}=value;end
        end
        imgs=findall(win,'Type','image');
        for j=1:numel(imgs)
            data=get(imgs(j),'CData');ax=get(imgs(j),'Parent');
            if isempty(data)||~isnumeric(data),continue;end
            step=max(1,floor(numel(data)/1024));sample=double(data(1:step:end));
            record.images{end+1}=struct('size',size(data),'class',class(data),'visibleChain',visible(imgs(j)), ...
                'axesTag',get(ax,'Tag'),'tag',get(imgs(j),'Tag'),'appdataFields',{fieldnames(getappdata(imgs(j)))}, ...
                'summary',[sum(sample) sum(sample.^2)],'xdata',get(imgs(j),'XData'),'ydata',get(imgs(j),'YData'));
        end
        report.liveWindows{end+1}=record;
    end
    disp(['LIVE_FRAME_REPORT ' jsonencode(report)]);
end

function out=describe_latest(latest)
    out=struct('class',class(latest),'size',size(latest),'count',numel(latest),'items',{{}});
    for i=1:min(numel(latest),8)
        if iscell(latest),item=latest{i};else,item=latest(i);end
        part=struct('class',class(item),'size',size(item));
        if isstruct(item)
            part.fields=fieldnames(item);
        elseif strcmp(class(item),'MultiChannelImageWithViewport')
            data=read_field(item,'image');view=read_field(item,'viewport');
            part.pixelType=class(data);part.channels=read_field(item,'channelList');part.pixelShape=size(data);
            part.origin=read_field(read_field(view,'geomTrans'),'m_transl');
            stride=max(1,floor(numel(data)/1024));sample=double(data(1:stride:end));
            part.summary=[sum(sample) sum(sample.^2)];
        end
        out.items{end+1}=part;
    end
end

function value=read_field(obj,key)
    mc=metaclass(obj);p=mc.PropertyList(strcmp({mc.PropertyList.Name},key));
    if any(strcmp({mc.MethodList.Name},'subsref'))||isempty(p)||~ischar(p.GetAccess)|| ...
            ~strcmp(p.GetAccess,'public')||p.Dependent||p.GetObservable||~isempty(p.GetMethod)
        error('LiveInspect:Stored','Field %s is not verified stored state.',key);
    end
    value=obj.(key);
end

function yes=visible(h)
    yes=true;
    while isgraphics(h)
        if isprop(h,'Visible')&&strcmp(get(h,'Visible'),'off'),yes=false;return;end
        h=get(h,'Parent');
    end
end
