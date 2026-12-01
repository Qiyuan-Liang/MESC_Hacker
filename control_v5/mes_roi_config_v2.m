% Mandatory: Do not modify ANY existing MES program, code, or installation file.
% v2 after exact operator-approved restoration. Keep the faulted v1 audit intact.
% Existing Line-pattern configuration only. No task copies/start, hardware/laser
% mode switch, axis command, protocol import, native file save or serial access.
mesroi_dispatch(mesRoiRequestFile);
function mesroi_dispatch(path)
    persistent S;
    q=jsondecode(fileread(path));folder=fileparts(path);root=fileparts(mfilename('fullpath'));
    if ~startsWith(folder,[fullfile(root,'runtime') filesep])||isempty(regexp(q.id,'^[a-f0-9]{32}$','once')),error('MESROI:Path','Invalid project request');end
    if isfile(fullfile(folder,'consumed.json')),error('MESROI:Replay','Consumed request; no action repeated');end
    write(fullfile(folder,'consumed.json'),struct('id',q.id,'action',q.action));
    reply=struct('id',q.id,'ok',false,'attempted',false,'error','');
    try
        age=posixtime(datetime('now','TimeZone','UTC'))-q.createdAt;
        if age<0||age>15,error('MESROI:Expired','Expired request');end
        if strcmp(q.action,'inspect')
            if ~isempty(S)&&S.uncertain,error('MESROI:Unknown','Previous configuration uncertain; inspect native state manually');end
            ensure_special();[snap,task,col]=snapshot();data=col.toStruct();
            if isempty(S)
                S=struct('token',strrep(char(java.util.UUID.randomUUID()),'-',''),'expires',now+10/1440, ...
                    'before',data,'beforeAlign',stored(task,'alignToSpaceViewportEnabled'),'expected',data,'uncertain',false,'loaded',false);
            end
            reply.token=S.token;reply.snapshot=snap;reply.collection=data;reply.align=S.beforeAlign;
        else
            if isempty(S)||~strcmp(q.token,S.token),error('MESROI:Identity','No current configuration session');end
            if S.uncertain,error('MESROI:Unknown','No retry/restore after uncertain configuration');end
            if strcmp(q.action,'close')
                if S.loaded,error('MESROI:Loaded','Restore the verified loaded pattern before releasing this session');end
                S=[];reply.ok=true;write(fullfile(folder,'reply.json'),reply);return;
            end
            if now>S.expires&&~strcmp(q.action,'restore'),error('MESROI:Expired','Configuration load session expired');end
            [snap,task,col]=snapshot();data=col.toStruct();
            if ~isequal(data,S.expected),error('MESROI:Changed','Native patterns changed externally; no overwrite');end
            if ~ismember(q.action,{'load_line','restore'}),error('MESROI:Scope','Unsupported operation');end
            if ~snap.mode.ao2pConfirmed||~snap.pmtOff,error('MESROI:Readiness','Require AO 2P, PMT OFF and idle MES');end
            slot=q.parameters.slot;
            if slot~=1,error('MESROI:Slot','This first test supports backed-up Line slot 1 only');end
            patterns=stored(col,'patterns');p=patterns(slot);
            if ~strcmp(class(p),'LineScanPattern'),error('MESROI:Type','Existing slot must already be Line; no new native objects');end
            if iscell(data.patterns),current=data.patterns{slot};else,current=data.patterns(slot);end
            if strcmp(q.action,'restore')
                if ~S.loaded,error('MESROI:Restore','No verified load to restore');end
                if iscell(S.before.patterns),target=S.before.patterns{slot};else,target=S.before.patterns(slot);end
            else
                if S.loaded,error('MESROI:Loaded','Restore/review the first load before another');end
                target=q.parameters.pattern;
                if target.scanMode~=5||norm(target.rotation(:)-current.rotation(:))>1e-8||target.ribbonOrientation~=current.ribbonOrientation
                    error('MESROI:Pattern','Line mode/orientation must match the existing slot');
                end
            end
            guides=guide_cells(target.guideLine);
            if target.displayAverage~=current.displayAverage
                error('MESROI:Average','This Line loader preserves native display average; configure it manually before inspection');
            end
            if isempty(guides)||numel(guides)>200||~isfinite(target.pixelSize)||target.pixelSize<.1||target.pixelSize>20|| ...
                    ~isfinite(target.driftLength)||target.driftLength<=0||target.driftLength>100||target.displayAverage<1||target.displayAverage>50
                error('MESROI:Geometry','Invalid bounded Line-pattern geometry');
            end
            points=cat(2,guides{:});
            if ~all(isfinite(points(:)))||any(cellfun(@(g)size(g,1)~=3||size(g,2)<2,guides)),error('MESROI:Coordinates','Invalid XYZ guide segments');end
            if strcmp(q.action,'load_line')
                local=snap.rotation'*(points-snap.translation(:));
                margin=target.driftLength/2+target.pixelSize;
                if any(local(1,:)<margin|local(1,:)>snap.width-margin|local(2,:)<margin|local(2,:)>snap.height-margin)|| ...
                        any(abs(points(3,:)-snap.objectiveUm)>1000-margin)
                    error('MESROI:Bounds','Proposal lies outside current viewport or +/-1000 um objective-relative AO envelope');
                end
            end
            write(fullfile(folder,'before.json'),struct('collection',data,'snapshot',snap,'alignment',stored(task,'alignToSpaceViewportEnabled')));
            S.uncertain=true;reply.attempted=true;reply.before=snap;
            task.disableAlignToSpaceViewport();
            p.disableKeepSampleNumberPerCycle();
            task.setPatternGuideLine(slot,guides);
            task.setPatternPixelSize(slot,target.pixelSize);task.setPatternDriftLength(slot,target.driftLength);
            % Installed task setter rejects Line displayAverage even though its
            % serialized field exists. Preserve the verified current value.
            if target.keepSampleNumberPerCycle,p.enableKeepSampleNumberPerCycle();else,p.disableKeepSampleNumberPerCycle();end
            after=col.toStruct();if iscell(after.patterns),actual=after.patterns{slot};else,actual=after.patterns(slot);end
            got=guide_cells(actual.guideLine);
            if numel(got)~=numel(guides)||any(cellfun(@(a,b)~isequal(size(a),size(b))||max(abs(a(:)-b(:)))>1e-6,got,guides))|| ...
                    abs(actual.pixelSize-target.pixelSize)>1e-8||abs(actual.driftLength-target.driftLength)>1e-8||actual.displayAverage~=target.displayAverage
                error('MESROI:Readback','Native geometry differs; no retry/automatic rollback');
            end
            for j=2:16
                if iscell(data.patterns),a=data.patterns{j};b=after.patterns{j};else,a=data.patterns(j);b=after.patterns(j);end
                if ~isequal(a,b),error('MESROI:Other','Another pattern changed; no automatic rollback');end
            end
            if strcmp(q.action,'restore')&&S.beforeAlign,task.enableAlignToSpaceViewport();end
            [final,~,~]=snapshot();
            if abs(final.objectiveUm-snap.objectiveUm)>.051||abs(final.fastZUm-snap.fastZUm)>.051||final.pmtOff~=snap.pmtOff
                error('MESROI:Focus','Focus/PMT state changed; review before further actions');
            end
            S.expected=col.toStruct();S.loaded=strcmp(q.action,'load_line');S.uncertain=false;
            if strcmp(q.action,'restore')&&~isequal(S.expected,S.before),S.uncertain=true;error('MESROI:RestoreMismatch','Full pattern collection not restored exactly');end
            reply.snapshot=final;reply.pattern=actual;reply.guideCount=numel(got);reply.alignment=stored(task,'alignToSpaceViewportEnabled');
        end
        reply.ok=true;reply.uncertain=S.uncertain;
    catch e
        reply.error=[e.identifier ': ' e.message];if ~isempty(S),reply.uncertain=S.uncertain;end
    end
    write(fullfile(folder,'reply.json'),reply);
end
function cells=guide_cells(value)
    if iscell(value),cells=value(:)';
    elseif isnumeric(value)&&ismatrix(value)&&size(value,1)==3,cells={value};
    elseif isnumeric(value)&&ndims(value)==3
        cells=cell(1,size(value,1));for j=1:size(value,1),cells{j}=squeeze(value(j,:,:));end
    else,error('MESROI:Shape','Unknown guide-line JSON shape');end
end
function [s,t,c]=snapshot()
    if ~Singleton.exists('Task_SM')||~Singleton.exists('DefaultAO'),error('MESROI:Unavailable','Existing MES required');end
    sm=Singleton.getInstance('Task_SM');if ~isequal(stored(sm,'state'),TaskStates.Stopped),error('MESROI:Busy','Stop Live/recording first');end
    ao=Singleton.getInstance('DefaultAO');t=stored(ao,'specialScanTask');c=stored(ao,'scanPatterns');
    figs=findall(groot,'Type','figure');fig=[];
    for j=1:numel(figs),if ~isempty(regexp(get(figs(j),'Name'),'^MES v8','once')),fig=figs(j);end;end
    if isempty(fig),error('MESROI:Figure','MES window unavailable');end
    o=ctrl(fig,'vfAbsoluteObjective');a=ctrl(fig,'vfAbsoluteFastZ');pm=ctrl(fig,'labelPMTInfo');
    raster=stored(ao,'rasterScanTask');v=stored(raster,'viewport');g=stored(v,'geomTrans');q=stored(stored(g,'m_rot'),'e');
    % Existing native quaternion is WXYZ, unlike owner-API XYZW.
    e=q(:);w=e(1);x=e(2);y=e(3);z=e(4);
    r=[1-2*(y*y+z*z),2*(x*y-z*w),2*(x*z+y*w);2*(x*y+z*w),1-2*(x*x+z*z),2*(y*z-x*w);2*(x*z-y*w),2*(y*z+x*w),1-2*(x*x+y*y)];
    s=struct('objectiveUm',get(o,'Value'),'fastZUm',get(a,'Value'),'pmtOff',strcmp(strtrim(get(pm,'String')),'PMT is OFF'), ...
        'mode',mes_match_mode(),'translation',stored(g,'m_transl'),'rotation',r,'width',stored(v,'width'),'height',stored(v,'height'),'stopped',true);
end
function ensure_special()
    if ~Singleton.exists('Task_SM')||~isequal(stored(Singleton.getInstance('Task_SM'),'state'),TaskStates.Stopped),error('MESROI:Busy','MES must be idle');end
    hs=findall(groot,'Type','uicontrol','Tag','tabSpecialScan');
    if numel(hs)~=1,error('MESROI:Tab','Require the native AO Special scan tab');end
    if get(hs,'Value')==1,return;end
    cb=get(hs,'Callback');info=functions(cb);
    if ~strcmp(info.function,'@(src,ev)obj.selectTab()')||~strcmpi(info.file,'C:\MES\MES8_released\main\GUI\Tab\TabController.p'),error('MESROI:Callback','Native tab callback changed');end
    feval(cb,hs,[]);
end
function h=ctrl(fig,tag)
    hs=findall(fig,'Type','uicontrol','Tag',tag);h=gobjects(0);
    for j=1:numel(hs),p=hs(j);visible=true;while isgraphics(p),if isprop(p,'Visible')&&strcmp(get(p,'Visible'),'off'),visible=false;break;end;p=get(p,'Parent');end
        if visible,h(end+1)=hs(j);end
    end
    if numel(h)~=1,error('MESROI:Control','Expand the native Focusing panel; require one visible %s',tag);end
end
function v=stored(o,name)
    mc=metaclass(o);p=mc.PropertyList(strcmp({mc.PropertyList.Name},name));
    if any(strcmp({mc.MethodList.Name},'subsref'))||isempty(p)||~ischar(p.GetAccess)||~strcmp(p.GetAccess,'public')||p.Dependent||p.GetObservable||~isempty(p.GetMethod),error('MESROI:Property','Unsafe stored read');end
    v=o.(name);
end
function write(path,value)
    if isfile(path),error('MESROI:Replay','Audit exists');end
    f=fopen(path,'w','n','UTF-8');if f<0,error('MESROI:Write','Cannot write audit');end
    cleanup=onCleanup(@()fclose(f));fprintf(f,'%s',jsonencode(value));
end
