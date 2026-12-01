% Mandatory: Do not modify ANY existing MES program, code, or installation file.
% Passive model/display/viewport comparison. No device getters, focus, Live,
% Stop, acquisition, settings, native-file or serial command is sent.
inspect_z_mismatch_local();
function inspect_z_mismatch_local()
    out=struct('hardwareCommandsSent',false,'matlabPid',feature('getpid'),'devices',struct(),'displays',{{}});
    sm=Singleton.getInstance('Task_SM');out.state=char(stored(sm,'state'));
    mgr=Singleton.getInstance('MesDeviceManager');map=stored(mgr,'deviceMap');
    for key={'ObjectiveArm','FastZ'}
        device=map(key{1});part=struct('class',class(device));
        for field={'cachedPositionRaw','position','conversionIdx'}
            try,part.(field{1})=stored(device,field{1});catch failure,part.([field{1} 'Error'])=failure.message;end
        end
        try
            cal=builtin('struct',stored(device,'conversions'));idx=stored(device,'conversionIdx');cal=cal(idx);
            part.calibration=cal;part.rawCalibratedUm=mes_focus_linear_cache(part.cachedPositionRaw,cal);
        catch failure,part.calibrationError=failure.message;end
        out.devices.(key{1})=part;
    end
    for tag={'vfAbsoluteObjective','vfAbsoluteFastZ'}
        controls=findall(groot,'Type','uicontrol','Style','edit','Tag',tag{1});
        for h=reshape(controls,1,[])
            out.displays{end+1}=struct('tag',tag{1},'value',get(h,'Value'),'string',get(h,'String'), ...
                'parentTag',get(get(h,'Parent'),'Tag'),'visible',visible(h));
        end
    end
    try,out.focusCheck=mes_cached_focus();catch failure,out.focusCheckError=[failure.identifier ': ' failure.message];end
    ao=Singleton.getInstance('DefaultAO');raster=stored(ao,'rasterScanTask');
    out.rasterMode=char(stored(raster,'mode'));out.rasterViewport=viewport(stored(raster,'viewport'));
    if strcmp(out.state,'Running')&&strcmp(out.rasterMode,'Live')&&isequal(stored(sm,'activeTask'),raster)
        image=raster.getLastImage();
        if strcmp(class(image),'MultiChannelImageWithViewport')&&isscalar(image)
            out.lastImageViewport=viewport(stored(image,'viewport'));pixels=stored(image,'image');
            out.pixelShape=size(pixels);out.channels=stored(image,'channelList');
        end
    elseif Singleton.exists('BackgroundPool')
        pool=stored(Singleton.getInstance('BackgroundPool'),'elements');
        if ~isempty(pool)
            item=pool(end);if iscell(pool),item=pool{end};end
            image=stored(item,'image');
            if strcmp(class(image),'MultiChannelImageWithViewport')&&isscalar(image)
                out.savedImageViewport=viewport(stored(image,'viewport'));
            end
        end
    end
    folder=fullfile(fileparts(mfilename('fullpath')),'runtime',['live_z_mismatch_' strrep(char(java.util.UUID.randomUUID()),'-','')]);mkdir(folder);
    f=fopen(fullfile(folder,'report.json'),'w','n','UTF-8');c=onCleanup(@()fclose(f));fprintf(f,'%s',jsonencode(out));clear c;
    disp(['LIVE_Z_MISMATCH ' jsonencode(out)]);disp(folder);
end
function v=viewport(obj)
    gt=stored(obj,'geomTrans');v=struct('origin',stored(gt,'m_transl'),'rotation',stored(stored(gt,'m_rot'),'e'), ...
        'width',stored(obj,'width'),'height',stored(obj,'height'));
end
function v=stored(o,key)
    mc=metaclass(o);p=mc.PropertyList(strcmp({mc.PropertyList.Name},key));
    if numel(p)~=1||any(strcmp({mc.MethodList.Name},'subsref'))||~ischar(p.GetAccess)|| ...
            ~strcmp(p.GetAccess,'public')||p.Dependent||p.GetObservable||~isempty(p.GetMethod)
        error('MESZInspect:Stored','Unverified stored field %s.%s.',class(o),key);
    end
    v=o.(key);
end
function value=visible(h)
    value=true;
    while isgraphics(h)
        if isprop(h,'Visible')&&strcmp(get(h,'Visible'),'off'),value=false;return;end
        h=get(h,'Parent');
    end
end
