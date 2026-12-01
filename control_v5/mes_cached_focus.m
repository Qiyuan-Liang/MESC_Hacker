function result=mes_cached_focus()
% Mandatory: Do not modify ANY existing MES program, code, or installation file.
% Calibrated raw MES model readback. No device getters, queries or commands.
% Restart evidence: .position can contain raw counts, not micrometres. Use the
% explicit raw cache and stored native calibration; never guess scale or sign.
% Cross-check the selected native page, even when its Focusing section is
% collapsed. Inactive pages can retain earlier values in either lightpath.
    mgr=Singleton.getInstance('MesDeviceManager');map=plain(mgr,'deviceMap');keys={'ObjectiveArm','FastZ'};tags={'vfAbsoluteObjective','vfAbsoluteFastZ'};v=zeros(1,2);raw=zeros(1,2);scales=zeros(1,2);
    mode=mes_match_mode();
    for k=1:2
        o=map(keys{k});if ~plain(o,'present'),error('MESFocus:Absent','MES device is not present');end
        raw(k)=plain(o,'cachedPositionRaw');idx=plain(o,'conversionIdx');conversions=plain(o,'conversions');
        if ~strcmp(class(conversions),'calib')||~isempty(meta.class.fromName('calib'))||~isscalar(idx)||idx~=floor(idx)||idx<1||idx>numel(conversions)
            error('MESFocus:Calibration','Unknown native calibration storage/index');
        end
        data=builtin('struct',conversions);cal=data(idx);
        % With an identity conversion, raw/converted .position has the same
        % physical units. Use its current model value for the external AO device;
        % a PES-only feedback cache need not update for an internal AO command.
        if strcmp(class(o),'MesExternalPesDevice')&&cal.scale==1&&cal.offset==0
            raw(k)=plain(o,'position');
        end
        v(k)=mes_focus_linear_cache(raw(k),cal);scales(k)=cal.scale;
        hs=findall(groot,'Type','uicontrol','Tag',tags{k},'Style','edit');
        selected = arrayfun(@(h) is_selected_focus(h,mode.ao2pConfirmed),hs);
        hs = hs(selected);
        if numel(hs) ~= 1
            error('MESFocus:GUI','Require one focus display on the selected MES page.');
        end
        displayed = get(hs,'Value');
        if ~isnumeric(displayed)||~isscalar(displayed)||~isfinite(displayed)||abs(displayed-v(k))>.051
            error('MESFocus:Mismatch','Calibrated %s %.3f um differs from the selected MES display %.3f um.',keys{k},v(k),displayed);
        end
        if k == 1
            focusSection = get(hs,'Parent');
        elseif ~isequal(get(hs,'Parent'),focusSection)
            error('MESFocus:GUI','Objective and FastZ displays belong to different MES pages.');
        end
    end
    result=struct('objectiveUm',v(1),'fastZUm',v(2),'sumUm',sum(v), ...
        'source','MES calibrated raw cache / identity external model; native display cross-check', ...
        'rawCache',raw,'nativeScaleUmPerRawUnit',scales,'nativeGuiCrossChecked',true, ...
        'hardwareQueried',false,'independentEncoderVerified',false);
end
function yes=is_selected_focus(h,ao2pConfirmed)
    yes=false;
    section=get(h,'Parent');
    knownAO = {'tabSpecialScan_cpFocusing','tabZStack_cpFocusing','tabHSAFS_cpFocusing'};
    if ao2pConfirmed
        known = knownAO;
    else
        known = [knownAO, {'tabCamera_cpFocusing'}];
    end
    if ~any(strcmp(get(section,'Tag'),known)),return;end
    page=section;
    parent=get(page,'Parent');
    while isgraphics(parent) && ~strcmp(get(parent,'Type'),'figure')
        page=parent;parent=get(page,'Parent');
    end
    yes=isgraphics(parent,'figure') && strcmp(get(parent,'Tag'),'mainhandle') && ...
        ~isempty(regexp(get(parent,'Name'),'^MES v8','once')) && ...
        strcmp(get(page,'Type'),'uipanel') && strcmp(get(page,'Visible'),'on');
end
function v=plain(o,key)
    mc=metaclass(o);p=mc.PropertyList(strcmp({mc.PropertyList.Name},key));
    if isempty(p)||any(strcmp({mc.MethodList.Name},'subsref'))||~ischar(p.GetAccess)||~strcmp(p.GetAccess,'public')||p.Dependent||p.GetObservable||~isempty(p.GetMethod),error('MESFocus:Stored','Not a validated plain field');end
    v=o.(key);
end
