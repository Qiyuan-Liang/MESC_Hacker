% Mandatory: Do not modify ANY existing MES program, code, or installation file.
% Retrieve only an already existing singleton; no constructors or state setters.
mesz5_existing();
function mesz5_existing()
    if ~Singleton.exists('Task_SM'),error('MESZ5:State','No existing Task_SM.');end
    sm=Singleton.getInstance('Task_SM');
    mc=metaclass(sm);
    if any(strcmp({mc.MethodList.Name},'subsref')),error('MESZ5:Getter','Custom indexing.');end
    report=struct('hardwareCommandsSent',false,'fields',struct());
    for name={'state','activeTask','validatorTask'}
        key=name{1};p=findprop(sm,key);
        if isempty(p)||~strcmp(p.GetAccess,'public')||p.Dependent||p.GetObservable||~isempty(p.GetMethod)
            error('MESZ5:Getter','Unsafe property %s.',key);
        end
        value=sm.(key);item=struct('class',class(value),'empty',isempty(value));
        if ischar(value)||isnumeric(value)||islogical(value),item.value=value;end
        vm=metaclass(value);
        if ~isempty(vm)
            item.properties={};item.enums={};
            for k=1:numel(vm.PropertyList)
                vp=vm.PropertyList(k);if iscell(vp),vp=vp{1};end
                item.properties{end+1}=struct('name',vp.Name,'public',ischar(vp.GetAccess)&&strcmp(vp.GetAccess,'public'), ...
                    'dependent',vp.Dependent,'customGetter',~isempty(vp.GetMethod),'observable',vp.GetObservable);
            end
            for k=1:numel(vm.EnumerationMemberList)
                e=vm.EnumerationMemberList(k);if iscell(e),e=e{1};end
                item.enums{end+1}=e.Name;
            end
        end
        report.fields.(key)=item;
    end
    f=fopen(fullfile(fileparts(mfilename('fullpath')),'existing_task.json'),'w','n','UTF-8');
    guard=onCleanup(@()fclose(f));fprintf(f,'%s',jsonencode(report));clear guard;
    fprintf('Existing Task_SM stored-state report written. No hardware commands.\n');
end
