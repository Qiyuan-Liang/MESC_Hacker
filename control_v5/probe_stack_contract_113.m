% Mandatory: Do not modify ANY existing MES program, code, or installation file.
% Public stored metadata only; no task copies, callbacks, getters or commands.
mes113_contract();
function mes113_contract()
    out=struct('mode',mes_match_mode(),'hardwareCommandsSent',false);
    mc=meta.class.fromName('ZStackModes');out.modes={mc.EnumerationMemberList.Name};
    if ~Singleton.exists('Task_SM'),error('No existing Task_SM');end
    sm=Singleton.getInstance('Task_SM');out.state=char(field(sm,'state'));
    task=field(sm,'validatorTask');out.taskClass=class(task);
    if strcmp(class(task),'AOZStackTask')
        out.taskAverage=field(field(field(task,'params'),'average'),'value');
        raster=field(task,'secondaryTask');out.rasterAverage=field(field(field(raster,'params'),'average'),'value');
        zp=field(task,'zStackParams');out.zMode=char(field(zp,'mode'));
    end
    target=fullfile(fileparts(mfilename('fullpath')),'runtime','stack_contract_113.json');
    if isfile(target),error('Probe evidence exists');end
    f=fopen(target,'w','n','UTF-8');cleanup=onCleanup(@()fclose(f));fprintf(f,'%s',jsonencode(out));disp(out);
end
function v=field(o,name)
    mc=metaclass(o);p=mc.PropertyList(strcmp({mc.PropertyList.Name},name));
    if any(strcmp({mc.MethodList.Name},'subsref'))||isempty(p)||~ischar(p.GetAccess)||~strcmp(p.GetAccess,'public')||p.Dependent||p.GetObservable||~isempty(p.GetMethod)
        error('Unsafe stored property');
    end
    v=o.(name);
end
