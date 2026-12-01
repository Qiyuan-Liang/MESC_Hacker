% Mandatory: Do not modify ANY existing MES program, code, or installation file.
% Read graphics CData/axis directions only; no callbacks, task/device getters,
% focus, capture or illumination commands. Compare private cached frame layout.
mesc_inspect_capture_axes();

function mesc_inspect_capture_axes()
root=fileparts(mfilename('fullpath'));
folder=fullfile(fileparts(root),'fov_motion','runtime','spleen_direction_20261113_b');
meta=jsondecode(fileread(fullfile(folder,'baseline_result.json')));
raw=load(meta.imageFile,'pixels');a=double(raw.pixels(:,:,1));
handles=findall(groot,'Type','image');report=struct('items',[],'hardwareCommandsSent',false);
for k=1:numel(handles)
    h=handles(k);c=get(h,'CData');
    if ~isnumeric(c)||size(c,1)~=size(a,1)||size(c,2)~=size(a,2),continue;end
    c=double(c(:,:,1));if std(c(:))==0,continue;end
    ax=ancestor(h,'axes');fig=ancestor(h,'figure');
    direct=corrcoef(a(:),c(:));at=a';transposed=corrcoef(at(:),c(:));
    item=struct('figure',get(fig,'Name'),'tag',get(h,'Tag'), ...
        'directCorrelation',direct(1,2),'transposeCorrelation',transposed(1,2), ...
        'xData',get(h,'XData'),'yData',get(h,'YData'),'xDir',get(ax,'XDir'),'yDir',get(ax,'YDir'));
    report.items=[report.items item]; %#ok<AGROW>
end
f=fopen(fullfile(folder,'graphics_axis_contract.json'),'w');
fprintf(f,'%s',jsonencode(report));fclose(f);
disp(jsonencode(report));
end
