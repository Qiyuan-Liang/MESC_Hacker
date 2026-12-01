% Mandatory: Do not modify ANY existing MES program, code, or installation file.
% Normal native tab selection only. No focus/acquisition/illumination command.
mesz5_select();
function mesz5_select()
    figs=findall(groot,'Type','figure');found=gobjects(0);
    for k=1:numel(figs)
        if ~isempty(regexp(get(figs(k),'Name'),'^MES v8','once')),found(end+1)=figs(k);end %#ok<AGROW>
    end
    if numel(found)~=1,error('MESZ5:Figure','Require one MES.');end
    h=findall(found,'Type','uicontrol','Tag','tabZStack');
    if numel(h)~=1||~strcmp(get(h,'Enable'),'on'),error('MESZ5:Tab','Stack tab unavailable.');end
    cb=get(h,'Callback');d=functions(cb);
    if ~strcmp(d.function,'@(src,ev)obj.selectTab()') || ...
            ~strcmpi(d.file,'C:\MES\MES8_released\main\GUI\Tab\TabController.p')
        error('MESZ5:Callback','Tab callback changed.');
    end
    if get(h,'Value')~=1,feval(cb,h,[]);end
    fprintf('Native AO Z-stack panel selected. No motion/acquisition requested.\n');
end
