% Mandatory: Do not modify ANY existing MES program, code, or installation file.
% Read existing pattern data only; no task copies, device getters, setters or scan.
mesroi_state();
function mesroi_state()
    if ~Singleton.exists('DefaultAO'),error('No existing DefaultAO');end
    ao=Singleton.getInstance('DefaultAO');collection=field(ao,'scanPatterns');task=field(ao,'specialScanTask');
    patterns=field(collection,'patterns');rows={};
    for j=1:numel(patterns)
        if iscell(patterns),p=patterns{j};else,p=patterns(j);end
        rows{j}=struct('index',j,'class',class(p),'size',size(p));
    end
    out=struct('patternsClass',class(patterns),'patternsSize',size(patterns),'patternObjects',{rows}, ...
        'collection',collection.toStruct(),'alignmentEnabled',field(task,'alignToSpaceViewportEnabled'), ...
        'hardwareMode',mes_match_mode(),'hardwareCommandsSent',false);
    figs=findall(groot,'Type','figure');out.focus={};
    for j=1:numel(figs)
        if isempty(regexp(get(figs(j),'Name'),'^MES v8','once')),continue;end
        for name={'vfAbsoluteObjective','vfAbsoluteFastZ'}
            hs=findall(figs(j),'Type','uicontrol','Tag',name{1});
            for k=1:numel(hs),out.focus{end+1}=struct('tag',name{1},'value',get(hs(k),'Value'),'text',get(hs(k),'String'));end
        end
    end
    root=fileparts(mfilename('fullpath'));folder=fullfile(root,'runtime',['roi_state_' strrep(char(java.util.UUID.randomUUID()),'-','')]);mkdir(folder);
    f=fopen(fullfile(folder,'state.json'),'w','n','UTF-8');cleanup=onCleanup(@()fclose(f));fprintf(f,'%s',jsonencode(out));disp(folder);
end
function v=field(o,name)
    mc=metaclass(o);p=mc.PropertyList(strcmp({mc.PropertyList.Name},name));
    if any(strcmp({mc.MethodList.Name},'subsref'))||isempty(p)||~ischar(p.GetAccess)||~strcmp(p.GetAccess,'public')||p.Dependent||p.GetObservable||~isempty(p.GetMethod),error('Unsafe stored property');end
    v=o.(name);
end
