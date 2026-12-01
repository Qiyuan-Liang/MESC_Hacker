% Mandatory: Do not modify ANY existing MES program, code, or installation file.
% Passive native stack fields/widgets only. No getters, callbacks, setters,
% copies, acquisition, focusing, illumination or serial access.
mes_native_stack_gui_inspect();
function mes_native_stack_gui_inspect()
    if ~Singleton.exists('Task_SM')||~Singleton.exists('DefaultAO'),error('NativeStack:Absent','Existing MES required');end
    sm=Singleton.getInstance('Task_SM');ao=Singleton.getInstance('DefaultAO');t=plain(ao,'zStackTask');p=plain(t,'zStackParams');r=plain(t,'secondaryTask');vp=plain(p,'firstLayer');sv=plain(r,'viewport');
    rparams=plain(r,'params');tp=plain(t,'params');
    report=struct('state',char(plain(sm,'state')),'focus',mes_cached_focus(),'mode',mes_match_mode(), ...
        'firstViewport',view(vp),'secondaryViewport',view(sv),'autoZ',plain(t,'autoZModeEnabled'),'align',plain(t,'alignToSpaceViewportEnabled'), ...
        'stepUm',plain(plain(p,'stepSize'),'value'),'layers',plain(plain(p,'layerNumber'),'value'),'zMode',char(plain(p,'mode')), ...
        'deviceStart',plain(p,'deviceValuesStart'),'deviceInterm',plain(p,'deviceValuesInterm'),'deviceStop',plain(p,'deviceValuesStop'), ...
        'average',plain(plain(tp,'average'),'value'),'secondaryAverage',plain(plain(rparams,'average'),'value'), ...
        'channels',{plain(plain(tp,'channels'),'value')},'shutters',{plain(plain(tp,'shutters'),'value')},'hardwareCommandsSent',false,'controls',{{}});
    report.endCallbacksEmpty=isempty(plain(t,'evalAtEnd'));
    report.matlabPid=feature('getpid');
    report.callbackEnabled=plain(t,'doCallbackEnabled');
    report.startOnTrigger=plain(t,'startOnTriggerEnabled');
    report.validatorIsNativeStack=isequal(plain(sm,'validatorTask'),t);
    hs=findall(groot,'Type','uicontrol');
    for k=1:numel(hs)
        h=hs(k);tag=get(h,'Tag');text=get(h,'String');
        if ~ischar(text)||isempty(text)||~isrow(text),continue;end
        if isempty(regexpi(tag,'tabZStack|vfStepSize|vfLayerNumber|vfStartDistance|radioListZMode|rlModes|btnStartStop|vfAbsoluteFastZ|cb.*Focusing|cpFocusing','once'))&&isempty(regexpi(text,'^Focusing$','once')),continue;end
        row=struct('tag',tag,'text',text,'style',get(h,'Style'),'enabled',get(h,'Enable'),'visible',visible(h),'value',get(h,'Value'),'callback',callback_info(get(h,'Callback')));
        for key={'objdata','objdata_radiolist'}
            if ~isappdata(h,key{1}),continue;end
            w=getappdata(h,key{1});
            if ~any(strcmp(class(w),{'valuefield','radiolist'}))||~isempty(meta.class.fromName(class(w))),continue;end
            data=builtin('struct',w);out=struct('class',class(w));
            for name={'min','max','callback'}
                if ~isfield(data,name{1}),continue;end
                if strcmp(name{1},'callback'),out.callback=callback_info(data.callback);else,out.(name{1})=data.(name{1});end
            end
            row.(key{1})=out;
        end
        report.controls{end+1}=row;
    end
    folder=fullfile(fileparts(mfilename('fullpath')),'runtime',['native_stack_gui_' strrep(char(java.util.UUID.randomUUID()),'-','')]);mkdir(folder);
    fid=fopen(fullfile(folder,'report.json'),'w','n','UTF-8');c=onCleanup(@()fclose(fid));fprintf(fid,'%s',jsonencode(report));disp(folder);
end
function v=view(vp)
    g=plain(vp,'geomTrans');v=struct('translationUm',plain(g,'m_transl'),'rotationWXYZ',plain(plain(g,'m_rot'),'e'), ...
        'widthUm',plain(vp,'width'),'heightUm',plain(vp,'height'),'nx',plain(vp,'pixelNumberX'),'ny',plain(vp,'pixelNumberY'));
end
function v=callback_info(cb)
    if isa(cb,'function_handle'),d=functions(cb);v=struct('function',d.function,'file',d.file);elseif ischar(cb),v=cb;else,v=class(cb);end
end
function yes=visible(h)
    yes=true;while isgraphics(h),if isprop(h,'Visible')&&strcmp(get(h,'Visible'),'off'),yes=false;return;end;h=get(h,'Parent');end
end
function v=plain(o,key)
    mc=metaclass(o);p=mc.PropertyList(strcmp({mc.PropertyList.Name},key));
    if isempty(p)||any(strcmp({mc.MethodList.Name},'subsref'))||~ischar(p.GetAccess)||~strcmp(p.GetAccess,'public')||p.Dependent||p.GetObservable||~isempty(p.GetMethod),error('NativeStack:Stored','Unsafe stored read');end
    v=o.(key);
end
