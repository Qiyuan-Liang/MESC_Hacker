% Mandatory: Do not modify ANY existing MES program, code, or installation file.
% Select the existing native stack tab only. No hardware-mode switch, task copy,
% acquisition, focusing, illumination, callback replacement or serial command.
select_existing_stack_tab();
function select_existing_stack_tab()
    sm=Singleton.getInstance('Task_SM');mode=mes_match_mode();before=mes_cached_focus();
    if ~isequal(stored(sm,'state'),TaskStates.Stopped)||~mode.ao2pConfirmed,error('StackTab:State','Stopped AO2P required');end
    hs=findall(groot,'Type','uicontrol','Tag','tabZStack');h=gobjects(0);
    for k=1:numel(hs),if visible(hs(k)),h(end+1)=hs(k);end;end
    if numel(h)~=1||~strcmp(get(h,'Enable'),'on'),error('StackTab:Unavailable','One enabled native stack tab required');end
    attempted=false;
    if get(h,'Value')~=1
        cb=get(h,'Callback');d=functions(cb);
        if ~strcmp(d.function,'@(src,ev)obj.selectTab()')||~strcmpi(d.file,'C:\MES\MES8_released\main\GUI\Tab\TabController.p'),error('StackTab:Callback','Native callback differs');end
        attempted=true;feval(cb,h,[]);
    end
    after=mes_cached_focus();if ~isequal(before,after),error('StackTab:Changed','Unexpected focus change');end
    folder=fullfile(fileparts(mfilename('fullpath')),'runtime',['native_stack_selection_' strrep(char(java.util.UUID.randomUUID()),'-','')]);mkdir(folder);
    f=fopen(fullfile(folder,'report.json'),'w','n','UTF-8');c=onCleanup(@()fclose(f));fprintf(f,'%s',jsonencode(struct('selected',get(h,'Value')==1,'nativeTabCallbackInvoked',attempted,'focusUnchanged',true,'acquisitionSent',false)));disp(folder);
end
function yes=visible(h)
    yes=true;while isgraphics(h),if isprop(h,'Visible')&&strcmp(get(h,'Visible'),'off'),yes=false;return;end;h=get(h,'Parent');end
end
function v=stored(o,key)
    mc=metaclass(o);p=mc.PropertyList(strcmp({mc.PropertyList.Name},key));
    if isempty(p)||any(strcmp({mc.MethodList.Name},'subsref'))||~ischar(p.GetAccess)||~strcmp(p.GetAccess,'public')||p.Dependent||p.GetObservable||~isempty(p.GetMethod),error('StackTab:Stored','Unsafe stored read');end
    v=o.(key);
end
