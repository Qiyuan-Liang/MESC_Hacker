% Mandatory: Do not modify ANY existing MES program, code, or installation file.
% Passive public stored conversion metadata only. No conversion method/getter,
% hardware query, callback, setter, acquisition, stage or illumination command.
inspect_focus_units_report();
function inspect_focus_units_report()
    mgr=Singleton.getInstance('MesDeviceManager');map=stored(mgr,'deviceMap');out=struct('devices',{{}},'hardwareCommandsSent',false);
    for name={'ObjectiveArm','FastZ'}
        o=map(name{1});mc=metaclass(o);r=struct('name',name{1},'class',class(o),'path',which(class(o)),'methods',{{}},'properties',{{}},'stored',struct());
        for k=1:numel(mc.MethodList)
            m=mc.MethodList(k);
            if ~isempty(regexpi(m.Name,'convert|position|value|unit|cache','once'))
                r.methods{end+1}=struct('name',m.Name,'inputs',{m.InputNames},'outputs',{m.OutputNames},'class',m.DefiningClass.Name);
            end
        end
        for k=1:numel(mc.PropertyList)
            p=mc.PropertyList(k);r.properties{end+1}=struct('name',p.Name,'dependent',p.Dependent,'getter',~isempty(p.GetMethod));
            try
                v=stored(o,p.Name);
                if isnumeric(v)||islogical(v)||ischar(v),r.stored.(p.Name)=v;
                elseif iscell(v)||isstruct(v)||isa(v,'function_handle')||strcmp(class(v),'calib'),r.stored.(p.Name)=describe(v,0);
                else,r.stored.(p.Name)=struct('class',class(v),'size',size(v));end
            catch,end
        end
        out.devices{end+1}=r;
    end
    folder=fullfile(fileparts(mfilename('fullpath')),'runtime',['focus_units_' strrep(char(java.util.UUID.randomUUID()),'-','')]);mkdir(folder);
    f=fopen(fullfile(folder,'report.json'),'w','n','UTF-8');c=onCleanup(@()fclose(f));fprintf(f,'%s',jsonencode(out));disp(folder);
end
function r=describe(v,depth)
    r=struct('class',class(v),'size',size(v));if depth>4,return;end
    if isa(v,'function_handle')
        d=functions(v);r.function=d.function;r.file=d.file;
        if strcmp(d.type,'anonymous')&&isfield(d,'workspace'),r.workspace=describe(d.workspace,depth+1);end
    elseif iscell(v)
        r.items=cell(size(v));for k=1:numel(v),r.items{k}=describe(v{k},depth+1);end
    elseif isstruct(v)
        if isscalar(v),names=fieldnames(v);for k=1:numel(names),r.fields.(names{k})=describe(v.(names{k}),depth+1);end
        else,r.items=cell(size(v));for k=1:numel(v),r.items{k}=describe(v(k),depth+1);end;end
    elseif strcmp(class(v),'calib')&&isempty(meta.class.fromName('calib'))
        % Legacy calibration value storage only; bypass all overloaded methods.
        r.storage=describe(builtin('struct',v),depth+1);
    elseif isnumeric(v)||islogical(v)||ischar(v),r.value=v;
    end
end
function v=stored(o,key)
    mc=metaclass(o);p=mc.PropertyList(strcmp({mc.PropertyList.Name},key));
    if isempty(p)||any(strcmp({mc.MethodList.Name},'subsref'))||~ischar(p.GetAccess)||~strcmp(p.GetAccess,'public')||p.Dependent||p.GetObservable||~isempty(p.GetMethod),error('FocusUnits:Stored','Unsafe stored read');end
    v=o.(key);
end
