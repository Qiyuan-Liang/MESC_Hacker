% Mandatory: Do not modify ANY existing MES program, code, or installation file.
% Inspect the public MATLAB method contract without invoking the method.
show_live_image_contract();

function show_live_image_contract()
    mc=meta.class.fromName('AORasterScanTask');
    methods=mc.MethodList;
    m=methods(strcmp({methods.Name},'getLastImage'));
    if numel(m)~=1,error('LiveInspect:Method','Method is absent or ambiguous.');end
    disp(jsonencode(struct('access',m.Access,'inputs',{m.InputNames},'outputs',{m.OutputNames})));
    disp(help('AORasterScanTask.getLastImage'));
end
