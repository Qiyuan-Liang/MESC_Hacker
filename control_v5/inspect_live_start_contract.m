% Mandatory: Do not modify ANY existing MES program, code, or installation file.
% Passive public method metadata plus the existing read-only Live probe.
% No task construction, focus, scan, stop, settings or illumination command.
inspect_live_start_contract_local();
run(fullfile(fileparts(mfilename('fullpath')),'inspect_live_frame_source.m'));
function inspect_live_start_contract_local()
    report=struct();
    mc=meta.class.fromName('AORasterScanTask');
    if isempty(mc),error('MESLiveContract:Absent','Start MES normally first.');end
    names={'startLive','stop','getLastImage'};
    for k=1:numel(names)
        m=mc.MethodList(strcmp({mc.MethodList.Name},names{k}));
        if numel(m)~=1,error('MESLiveContract:Ambiguous','Unexpected method metadata.');end
        report.(names{k})=struct('inputs',{m.InputNames},'outputs',{m.OutputNames}, ...
            'access',m.Access,'definingClass',m.DefiningClass.Name);
    end
    if Singleton.exists('DefaultAO')&&Singleton.exists('Task_SM')
        ao=Singleton.getInstance('DefaultAO');sm=Singleton.getInstance('Task_SM');
        stack=stored(ao,'zStackTask');raster=stored(ao,'rasterScanTask');
        secondary=stored(stack,'secondaryTask');active=stored(sm,'activeTask');validator=stored(sm,'validatorTask');
        report.nativeOwnership=struct('matlabPid',feature('getpid'),'state',char(stored(sm,'state')), ...
            'activeClass',class(active),'activeMode',char(stored(active,'mode')), ...
            'activeIsStackSecondary',isequal(active,secondary),'activeIsRaster',isequal(active,raster), ...
            'validatorIsStack',isequal(validator,stack),'validatorIsSecondary',isequal(validator,secondary), ...
            'validatorIsRaster',isequal(validator,raster));
        controls=findall(groot,'Type','uicontrol','Style','edit');
        for tag={'vfAbsoluteObjective','vfAbsoluteFastZ'}
            values=[];
            for h=reshape(controls,1,[])
                if strcmp(get(h,'Tag'),tag{1}),values(end+1)=get(h,'Value');end %#ok<AGROW>
            end
            report.nativeOwnership.(tag{1})=values;
        end
    end
    disp(['LIVE_START_CONTRACT ' jsonencode(report)]);
end
function value=stored(obj,key)
    mc=metaclass(obj);p=mc.PropertyList(strcmp({mc.PropertyList.Name},key));
    if any(strcmp({mc.MethodList.Name},'subsref'))||numel(p)~=1|| ...
            ~ischar(p.GetAccess)||~strcmp(p.GetAccess,'public')||p.Dependent||p.GetObservable||~isempty(p.GetMethod)
        error('MESLiveContract:Stored','Unverified stored property.');
    end
    value=obj.(key);
end
