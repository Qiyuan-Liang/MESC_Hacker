% Mandatory: Do not modify ANY existing MES program, code, or installation file.
% Read existing UI properties only. No callback, getter, setter, start or move.
mes113_probe();
function mes113_probe()
    rows={};figs=findall(groot,'Type','figure');
    for j=1:numel(figs)
        if isempty(regexp(get(figs(j),'Name'),'^MES v8','once')),continue;end
        controls=findall(figs(j),'Type','uicontrol');
        for k=1:numel(controls)
            h=controls(k);tag=get(h,'Tag');text=get(h,'String');parent=get(h,'Parent');pt='';
            if isprop(parent,'Tag'),pt=get(parent,'Tag');end
            if strcmp(tag,'textInfo')||contains(pt,'HardwareState')||contains(tag,'Average')
                rows{end+1}=struct('tag',tag,'text',{text},'value',get(h,'Value'),'style',get(h,'Style'),'parent',pt); %#ok<AGROW>
            end
        end
    end
    out=struct('hardwareCommandsSent',false,'controls',{rows},'time',datestr(now,30));
    target=fullfile(fileparts(mfilename('fullpath')),'runtime','acquisition_probe_113.json');
    if isfile(target),error('Project probe already exists; do not overwrite evidence.');end
    f=fopen(target,'w','n','UTF-8');cleanup=onCleanup(@()fclose(f));fprintf(f,'%s',jsonencode(out));
    disp('Saved read-only acquisition/mode UI probe. No hardware commands sent.');
end
