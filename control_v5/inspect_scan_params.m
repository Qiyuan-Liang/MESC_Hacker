% Mandatory: Do not modify ANY existing MES program, code, or installation file.
% Public stored scan parameters only; no getters, callbacks or hardware calls.
mesz5_params_report();
function mesz5_params_report()
    sm=Singleton.getInstance('Task_SM');t=sm.validatorTask;
    out=describe(t.params,0);
    f=fopen(fullfile(fileparts(mfilename('fullpath')),'scan_params.json'),'w','n','UTF-8');
    c=onCleanup(@()fclose(f));fprintf(f,'%s',jsonencode(out));clear c;
end
function out=describe(v,depth)
    out=struct('class',class(v));if depth>4,return;end
    if isnumeric(v)||islogical(v)||ischar(v),out.value=v;
    elseif iscell(v),out.items=cellfun(@(x)describe(x,depth+1),v,'UniformOutput',false);
    elseif isstruct(v)&&isscalar(v)
        out.fields=struct();n=fieldnames(v);for k=1:numel(n),out.fields.(n{k})=describe(v.(n{k}),depth+1);end
    elseif isobject(v)&&isscalar(v)
        mc=metaclass(v);out.fields=struct();
        if any(strcmp({mc.MethodList.Name},'subsref')),return;end
        for k=1:numel(mc.PropertyList)
            p=mc.PropertyList(k);
            if ~ischar(p.GetAccess)||~strcmp(p.GetAccess,'public')||p.Dependent||p.GetObservable||~isempty(p.GetMethod),continue;end
            if startsWith(class(v),'SmartParam')&&~strcmp(p.Name,'value'),continue;end
            out.fields.(p.Name)=describe(v.(p.Name),depth+1);
        end
    end
end
