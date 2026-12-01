% Mandatory: Do not modify ANY existing MES program, code, or installation file.
% User-requested visible Pattern2 runtime load and KEEP. No acquisition/focus,
% illumination/serial command, task create/copy/delete or native-file write.
mesroi_pattern2(mesRoiPattern2Request);
function mesroi_pattern2(path)
    root=fileparts(mfilename('fullpath'));folder=fileparts(path);q=jsondecode(fileread(path));
    if ~startsWith(folder,[fullfile(root,'runtime') filesep])||isempty(regexp(q.id,'^[a-f0-9]{32}$','once')),error('MESROI:Path','Project request required');end
    if isfile(fullfile(folder,'consumed.json')),error('MESROI:Replay','Consumed request; never repeat');end
    write(fullfile(folder,'consumed.json'),struct('id',q.id,'action',q.action));
    reply=struct('id',q.id,'ok',false,'attempted',false,'uncertain',false,'error','','scanStarted',false,'movementSent',false);
    try
        age=posixtime(datetime('now','TimeZone','UTC'))-q.createdAt;
        if age<0||age>20,error('MESROI:Expired','Request expired');end
        [snap,t,c,p]=snapshot();data=canonical(c.toStruct());protocol=canonical(p.toStruct());
        if strcmp(q.action,'inspect')
            reply.snapshot=snap;reply.collection=data;reply.protocol=protocol;reply.alignment=stored(t,'alignToSpaceViewportEnabled');
        elseif strcmp(q.action,'load_keep')
            if ~isequal(data,q.beforeCollection)||~isequal(protocol,q.beforeProtocol)|| ...
                    ~isequal(snap,q.beforeSnapshot)||stored(t,'alignToSpaceViewportEnabled')~=q.beforeAlignment
                error('MESROI:Changed','MES differs from accepted baseline; no write');
            end
            if ~snap.mode.ao2pConfirmed||~snap.pmtOff,error('MESROI:Readiness','Require idle AO 2P, PMT OFF');end
            if snap.selectedPattern~=2||snap.mainPatternStored~=2,error('MESROI:Selection','Require visible Pattern2 already selected');end
            target=q.pattern;if target.scanMode~=5,error('MESROI:Mode','Require Line source');end
            current=pattern(data,2);
            if target.displayAverage~=current.displayAverage||norm(target.rotation(:)-current.rotation(:))>1e-8
                error('MESROI:Profile','Average and orientation must match; no guessed setter');
            end
            guides=guide_cells(target.guideLine);points=cat(2,guides{:});
            if numel(guides)~=20||any(cellfun(@(g)size(g,1)~=3||size(g,2)<2,guides))||~all(isfinite(points(:)))|| ...
                    ~isfinite(target.pixelSize)||target.pixelSize<.1||target.pixelSize>20|| ...
                    ~isfinite(target.driftLength)||target.driftLength<=0||target.driftLength>100
                error('MESROI:Geometry','Require bounded finite20-line geometry');
            end
            margin=target.driftLength/2+target.pixelSize;local=snap.rotation'*(points-snap.translation(:));
            if any(local(1,:)<margin|local(1,:)>snap.width-margin|local(2,:)<margin|local(2,:)>snap.height-margin)||any(abs(points(3,:)-snap.objectiveUm)>1000-margin)
                error('MESROI:Bounds','Geometry outside viewport/AO configuration envelope');
            end
            write(fullfile(folder,'before.json'),struct('collection',data,'protocol',protocol,'snapshot',snap,'alignment',q.beforeAlignment));
            reply.attempted=true;reply.uncertain=true;
            t.disableAlignToSpaceViewport();
            if current.scanMode~=5,t.setPatternMode(2,AOSpecialScanModes.Line);end
            ps=stored(c,'patterns');native=ps(2);
            if ~isa(native,'LineScanPattern'),error('MESROI:Type','Native Pattern2 did not become Line');end
            native.disableKeepSampleNumberPerCycle();
            t.setPatternGuideLine(2,guides);t.setPatternPixelSize(2,target.pixelSize);t.setPatternDriftLength(2,target.driftLength);
            if target.keepSampleNumberPerCycle,native.enableKeepSampleNumberPerCycle();end
            after=canonical(c.toStruct());actual=pattern(after,2);got=guide_cells(actual.guideLine);
            if numel(got)~=20||any(cellfun(@(a,b)~isequal(size(a),size(b))||max(abs(a(:)-b(:)))>1e-6,got,guides))|| ...
                    actual.scanMode~=5||abs(actual.pixelSize-target.pixelSize)>1e-8||abs(actual.driftLength-target.driftLength)>1e-8|| ...
                    actual.displayAverage~=current.displayAverage||actual.keepSampleNumberPerCycle~=target.keepSampleNumberPerCycle|| ...
                    norm(actual.rotation(:)-target.rotation(:))>1e-8||actual.ribbonOrientation~=target.ribbonOrientation
                error('MESROI:Readback','Pattern2 differs from proposal; no retry/rollback');
            end
            for j=[1 3:16]
                if ~isequal(pattern(data,j),pattern(after,j)),error('MESROI:Other','Another pattern changed');end
            end
            if ~isequal(canonical(p.toStruct()),protocol),error('MESROI:Protocol','Protocol changed');end
            [final,~,~,~]=snapshot();
            if final.objectiveUm~=snap.objectiveUm||final.fastZUm~=snap.fastZUm||~final.pmtOff|| ...
                    ~final.mode.ao2pConfirmed||final.selectedPattern~=2||final.mainPatternStored~=2||~final.lineModeSelected
                error('MESROI:Final','Focus/mode/visible Pattern2 selection not verified');
            end
            reply.snapshot=final;reply.pattern=actual;reply.guideCount=20;reply.collection=after;
            reply.protocolUnchanged=true;reply.otherPatternsUnchanged=true;reply.keptLoaded=true;reply.visiblePattern=2;
            reply.alignment=stored(t,'alignToSpaceViewportEnabled');reply.uncertain=false;
        else,error('MESROI:Scope','Unsupported operation');end
        reply.ok=true;
    catch e
        reply.error=[e.identifier ': ' e.message];reply.stack=e.stack;
    end
    write(fullfile(folder,'reply.json'),reply);
end
function [s,t,c,p]=snapshot()
    if ~Singleton.exists('Task_SM')||~Singleton.exists('DefaultAO'),error('MESROI:Absent','Existing MES required');end
    sm=Singleton.getInstance('Task_SM');if ~isequal(stored(sm,'state'),TaskStates.Stopped),error('MESROI:Busy','MES must remain stopped');end
    figs=findall(groot,'Type','figure');fig=[];
    for j=1:numel(figs)
        if strcmp(get(figs(j),'WindowStyle'),'modal'),error('MESROI:Dialog','Close the native modal dialog first');end
        if ~isempty(regexp(get(figs(j),'Name'),'^MES v8','once')),fig=figs(j);end
    end
    if isempty(fig),error('MESROI:Figure','MES figure missing');end
    sel=ctrl(fig,'popupPatternSelector');labels=get(sel,'String');
    if ischar(labels),labels=cellstr(labels);end
    if numel(labels)~=16||~strcmp(strtrim(labels{1}),'for background')||isempty(regexp(labels{2},'Pattern 2','once'))
        error('MESROI:Mapping','Visible pattern mapping changed');
    end
    o=ctrl(fig,'vfAbsoluteObjective');a=ctrl(fig,'vfAbsoluteFastZ');pm=ctrl(fig,'labelPMTInfo');
    modes=findall(fig,'Type','uicontrol','Tag','modeListRight');line=[];
    for j=1:numel(modes),if strcmp(get(modes(j),'String'),'Line-scan')&&visible(modes(j)),line=modes(j);end;end
    if numel(line)~=1,error('MESROI:LineUI','Native Line-scan control missing');end
    ao=Singleton.getInstance('DefaultAO');t=stored(ao,'specialScanTask');c=stored(ao,'scanPatterns');p=stored(c,'protocol');
    raster=stored(ao,'rasterScanTask');v=stored(raster,'viewport');g=stored(v,'geomTrans');e=stored(stored(g,'m_rot'),'e');e=e(:);w=e(1);x=e(2);y=e(3);z=e(4);
    r=[1-2*(y*y+z*z),2*(x*y-z*w),2*(x*z+y*w);2*(x*y+z*w),1-2*(x*x+z*z),2*(y*z-x*w);2*(x*z-y*w),2*(y*z+x*w),1-2*(x*x+y*y)];
    s=struct('objectiveUm',get(o,'Value'),'fastZUm',get(a,'Value'),'pmtOff',strcmp(strtrim(get(pm,'String')),'PMT is OFF'), ...
        'mode',mes_match_mode(),'translation',stored(g,'m_transl'),'rotation',r,'width',stored(v,'width'),'height',stored(v,'height'), ...
        'selectedPattern',get(sel,'Value'),'selectedLabel',labels{get(sel,'Value')},'mainPatternStored',stored(p,'mainPatternIndex'), ...
        'lineModeSelected',logical(get(line,'Value')),'stopped',true);
end
function h=ctrl(fig,tag)
    hs=findall(fig,'Type','uicontrol','Tag',tag);h=gobjects(0);
    for j=1:numel(hs),if visible(hs(j)),h(end+1)=hs(j);end;end
    if numel(h)~=1,error('MESROI:Control','Require one visible %s',tag);end
end
function flag=visible(h)
    flag=true;while isgraphics(h),if isprop(h,'Visible')&&strcmp(get(h,'Visible'),'off'),flag=false;return;end;h=get(h,'Parent');end
end
function value=pattern(data,index)
    if iscell(data.patterns),value=data.patterns{index};else,value=data.patterns(index);end
end
function cells=guide_cells(value)
    if iscell(value),cells=value(:)';
    elseif isnumeric(value)&&ismatrix(value)&&size(value,1)==3,cells={value};
    elseif isnumeric(value)&&ndims(value)==3,cells=cell(1,size(value,1));for j=1:size(value,1),cells{j}=squeeze(value(j,:,:));end
    else,error('MESROI:Shape','Unknown guide geometry');end
end
function value=canonical(value)
    value=jsondecode(jsonencode(value));
end
function v=stored(o,name)
    mc=metaclass(o);p=mc.PropertyList(strcmp({mc.PropertyList.Name},name));
    if any(strcmp({mc.MethodList.Name},'subsref'))||isempty(p)||~ischar(p.GetAccess)||~strcmp(p.GetAccess,'public')||p.Dependent||p.GetObservable||~isempty(p.GetMethod),error('MESROI:Stored','Unsafe stored read');end
    v=o.(name);
end
function write(path,value)
    if isfile(path),error('MESROI:Replay','Audit exists');end
    f=fopen(path,'w','n','UTF-8');if f<0,error('MESROI:Write','Cannot write audit');end
    cleanup=onCleanup(@()fclose(f));fprintf(f,'%s',jsonencode(value));
end
