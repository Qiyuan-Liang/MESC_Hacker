% Mandatory: Do not modify ANY existing MES program, code, or installation file.
% Configure only the independently checked project-owned task copy.
% No start/stop, hardware getter, illumination, or native GUI callback.
mesz5_parameters();
function mesz5_parameters()
    sm=Singleton.getInstance('Task_SM');
    if ~isequal(read(sm,'state'),TaskStates.Stopped),error('MESZ5:Busy','MES not stopped.');end
    source=read(sm,'validatorTask');t=getappdata(groot,'mesz5_owned_probe_copy');
    if isempty(t)||~strcmp(class(t),'AOZStackTask')||t==source,error('MESZ5:Copy','Require independent retained copy.');end
    before=geometry(source);
    report=struct('hardwareCommandsSent',false,'sourceBefore',before,'trials',{{}});
    report.trials{end+1}=geometry(t);
    t.disableAutoZMode();t.disableAlignToSpaceViewport();
    t.setStepSize(2,false);report.trials{end+1}=geometry(t);
    t.setLayerNumber(3,false);report.trials{end+1}=geometry(t);
    old=t.getStartDistance();t.setStartDistance(old+1);report.trials{end+1}=geometry(t);
    t.setStartDistance(old);report.trials{end+1}=geometry(t);
    report.sourceAfter=geometry(source);
    if ~isequal(report.sourceBefore,report.sourceAfter),error('MESZ5:Shared','Source changed during copy configuration.');end
    report.sourceUnchanged=true;
    f=fopen(fullfile(fileparts(mfilename('fullpath')),'copy_parameters.json'),'w','n','UTF-8');
    c=onCleanup(@()fclose(f));fprintf(f,'%s',jsonencode(report));clear c;
    fprintf('Independent copy parameter trials completed. Source unchanged; no acquisition.\n');
end
function g=geometry(t)
    p=read(t,'zStackParams');vp=read(p,'firstLayer');gt=read(vp,'geomTrans');
    sec=read(t,'secondaryTask');sv=read(sec,'viewport');sg=read(sv,'geomTrans');
    g=struct('startDistance',t.getStartDistance(),'firstCenter',read(gt,'m_transl'), ...
        'secondaryCenter',read(sg,'m_transl'),'normal',vp.getNormalDirection(), ...
        'step',read(read(p,'stepSize'),'value'),'layers',read(read(p,'layerNumber'),'value'), ...
        'mode',read(p,'mode'),'autoZ',read(t,'autoZModeEnabled'), ...
        'align',read(t,'alignToSpaceViewportEnabled'));
end
function v=read(o,key)
    mc=metaclass(o);if any(strcmp({mc.MethodList.Name},'subsref')),error('MESZ5:Index','Custom indexing.');end
    p=findprop(o,key);
    if isempty(p)||~ischar(p.GetAccess)||~strcmp(p.GetAccess,'public')||p.Dependent||p.GetObservable||~isempty(p.GetMethod)
        error('MESZ5:Property','Unsafe stored read.');
    end
    v=o.(key);
end
