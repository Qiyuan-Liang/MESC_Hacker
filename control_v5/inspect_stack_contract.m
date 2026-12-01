% Mandatory: Do not modify ANY existing MES program, code, or installation file.
% Existing public stored task fields only. No copy, setter, callback or getter.
mesz5_stack_contract();
function mesz5_stack_contract()
    if ~Singleton.exists('Task_SM'),error('MESZ5:State','No existing task state.');end
    sm=Singleton.getInstance('Task_SM');
    report=struct('stopped',isequal(read(sm,'state'),TaskStates.Stopped), ...
        'running',isequal(read(sm,'state'),TaskStates.Running), ...
        'active',walk(read(sm,'activeTask'),0), ...
        'validator',walk(read(sm,'validatorTask'),0),'hardwareCommandsSent',false);
    f=fopen(fullfile(fileparts(mfilename('fullpath')),'stack_contract.json'),'w','n','UTF-8');
    c=onCleanup(@()fclose(f));fprintf(f,'%s',jsonencode(report));clear c;
    fprintf('Stack public stored contract written. No callbacks or hardware commands.\n');
end
function v=read(o,key)
    mc=metaclass(o);
    if any(strcmp({mc.MethodList.Name},'subsref')),error('MESZ5:Index','Custom indexing.');end
    p=findprop(o,key);
    if isempty(p)||~ischar(p.GetAccess)||~strcmp(p.GetAccess,'public')||p.Dependent||p.GetObservable||~isempty(p.GetMethod)
        error('MESZ5:Property','Unsafe %s.%s.',class(o),key);
    end
    v=o.(key);
end
function result=walk(value,depth)
    result=struct('class',class(value));
    if isnumeric(value)||islogical(value)||ischar(value)
        if numel(value)<=300,result.value=value;else,result.size=size(value);end
    elseif isstruct(value)&&isscalar(value)&&depth<4
        names=fieldnames(value);result.fields=struct();
        for k=1:numel(names),result.fields.(names{k})=walk(value.(names{k}),depth+1);end
    elseif isobject(value)&&isscalar(value)&&depth<7
        allow={'zStackParams','secondaryTask','alignToSpaceViewportEnabled','autoZModeEnabled', ...
            'paramsWarningMessage','stackCounter','mUnitHandle','channelHandles', ...
            'params','viewport','protocol','mode','firstLayer','stepSize','layerNumber', ...
            'deviceValuesStart','deviceValuesInterm','deviceValuesStop','intermDistance', ...
            'average','inChannels','outChannels','result','startOnTriggerEnabled','evalAtEnd', ...
            'alpha','beta','gamma','x','y','z','width','height','nx','ny','stopReason','value','geomTrans','pixelNumberX','pixelNumberY','name','backgroundPoolElement','rot','transl','m_rot','m_transl'};
        result.fields=struct();mc=metaclass(value);
        for k=1:numel(allow)
            key=allow{k};if ~isprop(value,key),continue;end
            try,result.fields.(key)=walk(read(value,key),depth+1);catch,end
        end
        if strcmp(class(value),'ZStackModes')
            result.fast=isequal(value,ZStackModes.Fast);result.slow=isequal(value,ZStackModes.Slow);
        end
        result.methods={mc.MethodList.Name};
    end
end
