% Mandatory: Do not modify ANY existing MES program, code, or installation file.
% Read-only comparison: no receipt restoration, profile replacement or hardware.
mesc_compare_tissue_profile();

function mesc_compare_tissue_profile()
root=fileparts(mfilename('fullpath'));folder=fullfile(fileparts(root),'fov_motion','runtime');
original=jsondecode(fileread(fullfile(folder,'spleen_direction_20261113_a','authorize.json')));
approved=original.approval.tissueApproval.profile;
if ~Singleton.exists('Task_SM'),error('MESMATCH:Missing','No existing task state.');end
sm=Singleton.getInstance('Task_SM');stack=read_stored(sm,'validatorTask');
if ~strcmp(class(stack),'AOZStackTask'),error('MESMATCH:Task','Expected existing stack validator.');end
z=read_stored(stack,'zStackParams');r=read_stored(stack,'secondaryTask');rp=read_stored(r,'params');
current=struct('channels',{read_stored(read_stored(rp,'channels'),'value')}, ...
    'shutters',{read_stored(read_stored(rp,'shutters'),'value')}, ...
    'average',read_stored(read_stored(rp,'average'),'value'), ...
    'speed',read_stored(read_stored(rp,'speedSetting'),'value'), ...
    'deviceStart',read_stored(z,'deviceValuesStart'),'deviceIntermediate',read_stored(z,'deviceValuesInterm'), ...
    'deviceStop',read_stored(z,'deviceValuesStop'));
names=fieldnames(current);fields=struct();
for k=1:numel(names)
    n=names{k};a=approved.(n);b=current.(n);
    fields.(n)=struct('approvedClass',class(a),'currentClass',class(b), ...
        'approvedSize',size(a),'currentSize',size(b),'exactEqual',isequal(a,b), ...
        'jsonEqual',strcmp(jsonencode(a),jsonencode(b)));
end
report=struct('approved',approved,'current',current,'fields',fields, ...
    'currentProfileJSON',jsonencode(current), ...
    'jsonEqual',strcmp(jsonencode(approved),jsonencode(current)), ...
    'exactEqual',isequal(approved,current),'hardwareCommandsSent',false);
f=fopen(fullfile(folder,'tissue_profile_comparison.json'),'w');fprintf(f,'%s',jsonencode(report));fclose(f);
disp(jsonencode(struct('fields',fields,'jsonEqual',report.jsonEqual,'exactEqual',report.exactEqual)));
end

function v=read_stored(o,key)
if isstruct(o),v=o.(key);return;end
mc=metaclass(o);p=mc.PropertyList(strcmp({mc.PropertyList.Name},key));
if any(strcmp({mc.MethodList.Name},'subsref'))||isempty(p)||~ischar(p.GetAccess)|| ...
        ~strcmp(p.GetAccess,'public')||p.Dependent||p.GetObservable||~isempty(p.GetMethod)
    error('MESMATCH:Read','Stored getter-free public property required.');
end
v=o.(key);
end
