% Mandatory: Do not modify ANY existing MES program, code, or installation file.
% UI-collapse/readback test only. No axis/acquisition/illumination/serial command.
focus_panel_test();
function focus_panel_test()
    before=mes_cached_focus();hs=findall(groot,'Type','uicontrol','Style','checkbox','String','Focusing');
    if numel(hs)~=1,error('FocusPanel:Control','Require one native Focusing toggle');end
    h=hs(1);cb=get(h,'Callback');info=functions(cb);
    if ~strcmp(info.function,'@(src,~)obj.onToggle(src)')||~strcmpi(info.file,'C:\MES\MES8_released\main\GUI\Panel\IClosablePanelView.p'),error('FocusPanel:Callback','Native view callback changed');end
    initial=get(h,'Value');if initial,set(h,'Value',0);feval(cb,h,[]);end
    closed=mes_cached_focus();collapsed=get(h,'Value')==0;
    if initial,set(h,'Value',1);feval(cb,h,[]);end
    after=mes_cached_focus();
    r=struct('passed',collapsed&&isequal(before,closed)&&isequal(before,after),'before',before,'collapsed',closed,'after',after,'panelRestored',get(h,'Value')==initial,'motionSent',false);
    folder=fullfile(fileparts(mfilename('fullpath')),'runtime',['focus_panel_validation_' strrep(char(java.util.UUID.randomUUID()),'-','')]);mkdir(folder);
    f=fopen(fullfile(folder,'result.json'),'w','n','UTF-8');cleanup=onCleanup(@()fclose(f));fprintf(f,'%s',jsonencode(r));disp(folder);disp(jsonencode(r));
end
