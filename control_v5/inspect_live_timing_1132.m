% Mandatory: Do not modify ANY existing MES program, code, or installation file.
% Passive stored timing/parameter inspection. No task/device getters or commands.
inspect_timing_local();
function inspect_timing_local()
    ao=Singleton.getInstance('DefaultAO');sm=Singleton.getInstance('Task_SM');
    raster=stored(ao,'rasterScanTask');stack=stored(ao,'zStackTask');secondary=stored(stack,'secondaryTask');
    report=struct('state',char(stored(sm,'state')),'sameRaster',isequal(raster,secondary));
    for pair={{'raster',raster},{'secondary',secondary}}
        item=pair{1};t=item{2};p=stored(t,'params');
        v=struct('average',stored(stored(p,'average'),'value'), ...
            'statistics',describe(stored(t,'statistics')),'lowLevelParams',describe(stored(t,'lowLevelParams')));
        report.(item{1})=v;
    end
    disp(['LIVE_TIMING_STORED ' jsonencode(report)]);
end
function out=describe(obj)
    out=struct('class',class(obj),'scalars',struct());
    if isstruct(obj),names=fieldnames(obj);else
        mc=metaclass(obj);names={mc.PropertyList.Name};
    end
    for k=1:numel(names)
        try
            if isstruct(obj),v=obj.(names{k});else,v=stored(obj,names{k});end
            if (isnumeric(v)||islogical(v))&&numel(v)<=12
                out.scalars.(names{k})=v;
            end
        catch
            % Do not invoke unverified properties merely to inspect a value.
        end
    end
end
function v=stored(obj,key)
    mc=metaclass(obj);p=mc.PropertyList(strcmp({mc.PropertyList.Name},key));
    if any(strcmp({mc.MethodList.Name},'subsref'))||numel(p)~=1||~ischar(p.GetAccess)|| ...
            ~strcmp(p.GetAccess,'public')||p.Dependent||p.GetObservable||~isempty(p.GetMethod)
        error('LiveTiming:Stored','Unverified stored property %s.',key);
    end
    v=obj.(key);
end
