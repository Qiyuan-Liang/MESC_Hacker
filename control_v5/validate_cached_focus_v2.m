% Mandatory: Do not modify ANY existing MES program, code, or installation file.
% Authorized finite +/-1um focus test only; no acquisition/illumination/serial access.
focus_trial(mesFocusTrialRequest);
function focus_trial(path)
    persistent S;
    q=jsondecode(fileread(path));folder=fileparts(path);r=struct('ok',false,'id',q.id,'attempted',false,'error','');
    if isfile(fullfile(folder,'consumed.json')),error('FocusTrial:Replay','Consumed request');end
    write(fullfile(folder,'consumed.json'),q);
    try
        if abs(posixtime(datetime('now','TimeZone','UTC'))-q.createdAt)>15,error('FocusTrial:Age','Expired');end
        [s,h]=snapshot();r.snapshot=s;
        if strcmp(q.action,'begin')
            if ~isempty(S),error('FocusTrial:Session','Do not restart a trial');end
            S=struct('origin',s.gui,'expected',s.gui,'moves',0,'uncertain',false,'expiry',now+5/1440);
        elseif strcmp(q.action,'move')
            if isempty(S)||S.uncertain||now>S.expiry||S.moves>=4,error('FocusTrial:State','No further move allowed');end
            if max(abs(s.gui-S.expected))>.051,error('FocusTrial:External','Focus changed externally');end
            axis=q.axis;delta=q.delta;if ~ismember(axis,[1 2])||abs(delta)~=1,error('FocusTrial:Scope','Only one-micrometer steps');end
            target=s.gui(axis)+delta;
            % uicontrol Min/Max are generic widget properties, not device limits.
            % Keep the approved envelope; the unchanged valuefield callback applies
            % MES's native validation. Never enable a disabled field or bypass it.
            if abs(target-S.origin(axis))>2,error('FocusTrial:Bounds','Outside accepted window');end
            widget=getappdata(h(axis),'objdata');d=builtin('struct',widget);info=functions(d.callback);
            names={'@(src,ev)obj.vfAbsoluteObjective_Callback(src)','@(src,ev)obj.vfAbsoluteFastZ_Callback(src)'};
            if ~strcmp(info.function,names{axis})||~strcmpi(info.file,'C:\MES\MES8_released\main\GUI\Panel\FocusingPanel\AOFocusingPanelGUI.p')|| ...
                    ~strcmp(get(h(axis),'Enable'),'on')||~strcmp(get(h(axis),'Callback'),'valuefield_callback(getappdata(gcbo, ''objdata''), ''edit'')')
                error('FocusTrial:Callback','Native callback changed or disabled');
            end
            S.moves=S.moves+1;S.uncertain=true;r.attempted=true;
            set(h(axis),'String',sprintf('%.17g',target));valuefield_callback(widget,'edit');pause(1);
            [after,~]=snapshot();expected=s.gui;expected(axis)=target;
            if max(abs(after.gui-expected))>.051||max(abs(after.cache-expected))>.051,error('FocusTrial:Readback','Cache/display response mismatch; no return/retry');end
            S.expected=after.gui;S.uncertain=false;r.before=s;r.snapshot=after;r.moves=S.moves;
        else,error('FocusTrial:Action','Unsupported action');end
        r.ok=true;
    catch e,r.error=[e.identifier ': ' e.message];end
    write(fullfile(folder,'reply.json'),r);
end
function [s,h]=snapshot()
    sm=Singleton.getInstance('Task_SM');if ~isequal(safe(sm,'state'),TaskStates.Stopped),error('FocusTrial:Busy','MES not stopped');end
    mode=mes_match_mode();if ~mode.ao2pConfirmed,error('FocusTrial:Mode','Require AO2P');end
    tags={'vfAbsoluteObjective','vfAbsoluteFastZ'};h=gobjects(1,2);
    for k=1:2
        a=findall(groot,'Type','uicontrol','Tag',tags{k});if numel(a)~=1,error('FocusTrial:UI','Need one native focus control');end;h(k)=a;
    end
    pm=findall(groot,'Type','uicontrol','Tag','labelPMTInfo');if numel(pm)~=1||~strcmp(strtrim(get(pm,'String')),'PMT is OFF'),error('FocusTrial:PMT','Require PMT OFF');end
    s=struct('gui',[get(h(1),'Value') get(h(2),'Value')],'cache',cached(),'mode',mode);
    if max(abs(s.gui-s.cache))>.051,error('FocusTrial:Initial','Cache/display disagreement');end
end
function values=cached()
    % This function is independent of GUI existence/visibility and executes no getter.
    m=safe(Singleton.getInstance('MesDeviceManager'),'deviceMap');keys={'ObjectiveArm','FastZ'};values=zeros(1,2);
    for k=1:2,o=m(keys{k});if ~safe(o,'present'),error('FocusTrial:Absent','Device absent');end;values(k)=safe(o,'position');end
    if ~all(isfinite(values)),error('FocusTrial:Finite','Unknown cache value');end
end
function v=safe(o,key)
    mc=metaclass(o);p=mc.PropertyList(strcmp({mc.PropertyList.Name},key));
    if isempty(p)||any(strcmp({mc.MethodList.Name},'subsref'))||~ischar(p.GetAccess)||~strcmp(p.GetAccess,'public')||p.Dependent||p.GetObservable||~isempty(p.GetMethod),error('FocusTrial:Stored','Unsafe stored read');end
    v=o.(key);
end
function write(path,value)
    f=fopen(path,'w','n','UTF-8');cleanup=onCleanup(@()fclose(f));fprintf(f,'%s',jsonencode(value));
end
