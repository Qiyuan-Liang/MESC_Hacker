function out=mes_match_mode()
% Mandatory: Do not modify ANY existing MES program, code, or installation file.
% Existing UI state only. Never select a lightpath or switch hardware.
    ao=[];camera=[];average=[];frameSeconds=[];
    figs=findall(groot,'Type','figure');
    for j=1:numel(figs)
        if isempty(regexp(get(figs(j),'Name'),'^MES v8','once')),continue;end
        controls=findall(figs(j),'Type','uicontrol');
        for k=1:numel(controls)
            h=controls(k);p=get(h,'Parent');pt='';if isprop(p,'Tag'),pt=get(p,'Tag');end
            text=get(h,'String');tag=get(h,'Tag');
            if contains(pt,'HardwareState')&&ischar(text)
                if strcmpi(strtrim(text),'AO 2p mode'),ao(end+1)=get(h,'Value');end %#ok<AGROW>
                if strcmpi(strtrim(text),'Camera mode'),camera(end+1)=get(h,'Value');end %#ok<AGROW>
            end
            if strcmp(tag,'vfXYAverage')&&strcmp(pt,'tabZStack_cpSettings'),average=get(h,'Value');end
            if strcmp(tag,'textInfo')
                if ischar(text),text=cellstr(text);end
                if iscell(text)
                    for n=1:numel(text)
                        match=regexp(text{n},'Frame scan time:\s*([0-9.]+)\s*(ms|s)','tokens','once');
                        if ~isempty(match),frameSeconds=str2double(match{1});if strcmp(match{2},'ms'),frameSeconds=frameSeconds/1000;end;end
                    end
                end
            end
        end
    end
    out=struct('ao2pConfirmed',~isempty(ao)&&~isempty(camera)&&all(ao==1)&&all(camera==0), ...
        'aoSelections',ao,'cameraSelections',camera,'displayAverage',average,'frameSeconds',frameSeconds);
end
