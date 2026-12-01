% Mandatory: Do not modify ANY existing MES program, code, or installation file.
% Export existing stopped raster pixels only. No capture, task copy, setters,
% hardware queries, illumination, motion, serial or native-file writes.
mes_inspect_cached_background();
function mes_inspect_cached_background()
    if ~Singleton.exists('Task_SM')||~Singleton.exists('DefaultAO'),error('CachedRead:Absent','Existing MES required');end
    sm=Singleton.getInstance('Task_SM');
    if ~isequal(plain(sm,'state'),TaskStates.Stopped),error('CachedRead:Busy','MES must be stopped');end
    before=mes_cached_focus();ao=Singleton.getInstance('DefaultAO');task=plain(ao,'rasterScanTask');
    result=plain(task,'result');if isempty(result),error('CachedRead:Absent','No stored raster result');end
    pool=plain(result,'backgroundPoolElement');if isempty(pool),error('CachedRead:Absent','No stored background');end
    image=plain(pool,'image');
    if ~strcmp(class(image),'MultiChannelImageWithViewport'),error('CachedRead:Type','Unsupported stored image');end
    pixels=plain(image,'image');channelNames=plain(image,'channelList');
    if ~isnumeric(pixels)||~isreal(pixels)||isempty(pixels)||ndims(pixels)>3||~all(isfinite(pixels(:))),error('CachedRead:Pixels','Invalid stored pixels');end
    vp=plain(image,'viewport');gt=plain(vp,'geomTrans');
    viewport=struct('widthUm',plain(vp,'width'),'heightUm',plain(vp,'height'), ...
        'pixelNumberX',plain(vp,'pixelNumberX'),'pixelNumberY',plain(vp,'pixelNumberY'), ...
        'translationUm',plain(gt,'m_transl'),'rotationQuaternion',plain(plain(gt,'m_rot'),'e'),'axisOrder',plain(vp,'axisOrder'));
    if ~isequal(plain(sm,'state'),TaskStates.Stopped)||~isequal(mes_cached_focus(),before)||~isequal(plain(task,'result'),result)
        error('CachedRead:Changed','Stored state changed during snapshot');
    end
    folder=fullfile(fileparts(mfilename('fullpath')),'runtime',['cached_background_' strrep(char(java.util.UUID.randomUUID()),'-','')]);mkdir(folder);
    save(fullfile(folder,'cached.mat'),'pixels','channelNames','viewport','-v7');
    report=struct('source','existing stopped native raster background','stopReason',char(plain(result,'stopReason')), ...
        'focusAtInspection',before,'viewport',viewport,'pixelShape',size(pixels),'channels',{channelNames}, ...
        'freshAcquisitionVerified',false,'hardwareCommandsSent',false,'configurationChanged',false);
    fid=fopen(fullfile(folder,'report.json'),'w','n','UTF-8');if fid<0,error('CachedRead:Output','Cannot write private report');end
    cleanup=onCleanup(@()fclose(fid));fprintf(fid,'%s',jsonencode(report));disp(folder);
end
function v=plain(o,key)
    mc=metaclass(o);p=mc.PropertyList(strcmp({mc.PropertyList.Name},key));
    if isempty(p)||any(strcmp({mc.MethodList.Name},'subsref'))||~ischar(p.GetAccess)||~strcmp(p.GetAccess,'public')||p.Dependent||p.GetObservable||~isempty(p.GetMethod),error('CachedRead:Stored','Unsafe stored read');end
    v=o.(key);
end
