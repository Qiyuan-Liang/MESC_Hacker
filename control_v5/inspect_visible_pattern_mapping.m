% Mandatory: Do not modify ANY existing MES program, code, or installation file.
% Passive GUI/metadata/collection inspection. No callbacks, setters or hardware getters.
mesroi_mapping();
function mesroi_mapping()
    out=struct('callbacksExecuted',false,'hardwareCommandsSent',false,'figures',{{}},'controls',{{}},'classes',struct());
    figs=findall(groot,'Type','figure');
    for i=1:numel(figs)
        out.figures{end+1}=struct('name',get(figs(i),'Name'),'tag',get(figs(i),'Tag'),'windowStyle',get(figs(i),'WindowStyle'));
    end
    hs=findall(groot,'Type','uicontrol');
    for i=1:numel(hs)
        txt=get(hs(i),'String');if ischar(txt),strings=cellstr(txt);elseif iscell(txt),strings=txt;else,continue;end
        joined=strjoin(strings,' | ');
        if isempty(regexpi(joined,'Pattern [0-9]|^Line.scan$|^Chessboard.scan$|Load all selected|^Patterns$|^Cancel$','once')),continue;end
        item=struct('tag',get(hs(i),'Tag'),'style',get(hs(i),'Style'),'text',{strings},'value',get(hs(i),'Value'),'enable',get(hs(i),'Enable'),'visible',visible(hs(i)),'callback',struct());
        cb=get(hs(i),'Callback');if isa(cb,'function_handle'),f=functions(cb);item.callback=struct('function',f.function,'file',f.file,'type',f.type);elseif ischar(cb),item.callback.text=cb;end
        ud=get(hs(i),'UserData');item.userDataClass=class(ud);if (isnumeric(ud)||islogical(ud))&&numel(ud)<40,item.userData=ud;end
        out.controls{end+1}=item;
    end
    if Singleton.exists('DefaultAO')
        ao=Singleton.getInstance('DefaultAO');c=stored(ao,'scanPatterns');t=stored(ao,'specialScanTask');
        p=stored(c,'protocol');out.collection=c.toStruct();out.protocol=p.toStruct();out.mainPatternStored=stored(p,'mainPatternIndex');out.patternClasses={};out.modes={};
        ps=stored(c,'patterns');for i=1:numel(ps)
            out.patternClasses{end+1}=class(ps(i));v=stored(ps(i),'scanMode');mc=metaclass(v);
            item=struct('class',class(v),'numeric',double(v),'text',char(v),'path',which(class(v)),'enumNames',{{}});
            if ~isempty(mc)&&~isempty(mc.EnumerationMemberList),item.enumNames={mc.EnumerationMemberList.Name};end
            out.modes{end+1}=item;
        end
        out.alignmentEnabled=stored(t,'alignToSpaceViewportEnabled');out.mode=mes_match_mode();
    end
    for name={'ScanPatternCollection','SpecialScanProtocol','ChessboardScanPattern','LineScanPattern','AOSpecialScanTask'}
        mc=meta.class.fromName(name{1});rows={};
        for j=1:numel(mc.MethodList)
            m=mc.MethodList(j);if ischar(m.Access)&&strcmp(m.Access,'public')
                if isempty(regexpi(m.Name,'set.*[Pp]attern|mainPattern|set.*[Mm]ode|[Cc]opyFrom|fromStruct','once')),continue;end
                rows{end+1}=struct('name',m.Name,'inputs',{m.InputNames},'outputs',{m.OutputNames},'definingClass',m.DefiningClass.Name);
            end
        end
        out.classes.(name{1})=rows;
    end
    out.loadPatterns=struct('path',which('loadPatterns'),'help',help('loadPatterns'),'nargin',nargin('loadPatterns'),'nargout',nargout('loadPatterns'));
    root=fileparts(mfilename('fullpath'));folder=fullfile(root,'runtime',['pattern_mapping_' strrep(char(java.util.UUID.randomUUID()),'-','')]);mkdir(folder);
    fid=fopen(fullfile(folder,'report.json'),'w','n','UTF-8');cleanup=onCleanup(@()fclose(fid));fprintf(fid,'%s',jsonencode(out));disp(folder);
end
function flag=visible(h)
    flag=true;while isgraphics(h),if isprop(h,'Visible')&&strcmp(get(h,'Visible'),'off'),flag=false;return;end;h=get(h,'Parent');end
end
function v=stored(o,name)
    mc=metaclass(o);p=mc.PropertyList(strcmp({mc.PropertyList.Name},name));
    if any(strcmp({mc.MethodList.Name},'subsref'))||isempty(p)||~ischar(p.GetAccess)||~strcmp(p.GetAccess,'public')||p.Dependent||p.GetObservable||~isempty(p.GetMethod),error('MESROI:Stored','Unsafe stored read');end
    v=o.(name);
end
