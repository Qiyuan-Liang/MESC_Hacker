% Mandatory: Do not modify ANY existing MES program, code, or installation file.
% Class metadata only: no objects, live getters, callbacks or hardware commands.
mesc_native_capture_contracts();

function mesc_native_capture_contracts()
% Local scope prevents diagnostic names from shadowing MATLAB packages/MES data.
if evalin('base','exist(''meta'',''var'')&&isstruct(meta)&&isfield(meta,''imageFile'')&&strcmp(meta.imageFile,''C:\codes_softwares\MESC Hacker _v1.0\control_v5\runtime\operation_dff923f37b06458da536684168d744d4\capture.mat'')')
    evalin('base','clear meta'); % Remove only the earlier diagnostic's identified value.
end
names={'Viewport','MultiChannelImageWithViewport'};report=struct();
for i=1:numel(names)
    mc=meta.class.fromName(names{i});p=mc.PropertyList;m=mc.MethodList;
    ps=struct('name',{},'setAccess',{},'dependent',{});ms=struct('name',{},'inputs',{},'outputs',{});
    for j=1:numel(p)
        if ~isempty(regexpi(p(j).Name,'pixel|axis|image|size'))
            ps(end+1)=struct('name',p(j).Name,'setAccess',char(p(j).SetAccess),'dependent',p(j).Dependent); %#ok<SAGROW>
        end
    end
    for j=1:numel(m)
        if ~isempty(regexpi(m(j).Name,'pixel|axis|image|size|dim|convert'))
            ms(end+1)=struct('name',m(j).Name,'inputs',{m(j).InputNames},'outputs',{m(j).OutputNames}); %#ok<SAGROW>
        end
    end
    report.(names{i})=struct('properties',ps,'methods',ms);
end
root=fileparts(mfilename('fullpath'));f=fopen(fullfile(root,'runtime','native_capture_contracts.json'),'w');
fprintf(f,'%s',jsonencode(report));fclose(f);disp(jsonencode(report));
end
