% Mandatory: Do not modify ANY existing MES program, code, or installation file.
% Explicit operator-reviewed restoration only. No acquisition, focus/axis/laser,
% serial access, task copy/delete, display-average setter or vendor-file write.
mesroi_reviewed_restore(mesRoiRecoveryPlan);
function mesroi_reviewed_restore(path)
    folder=fileparts(path);root=fileparts(mfilename('fullpath'));
    if ~startsWith(folder,[fullfile(root,'runtime','roi_recovery_')]),error('MESROI:Path','Project recovery plan required');end
    if isfile(fullfile(folder,'consumed.json')),error('MESROI:Replay','Recovery already consumed; never repeat');end
    plan=jsondecode(fileread(path));write(fullfile(folder,'consumed.json'),struct('scope',plan.scope));
    report=struct('ok',false,'attempted',false,'error','','motionSent',false,'acquisitionStarted',false);
    try
        [~,t,c]=objects();before=canonical(c.toStruct());
        if ~isequal(before,plan.expectedCollection)||stored(t,'alignToSpaceViewportEnabled')~=plan.expectedAlignment
            error('MESROI:Changed','Pattern state differs from reviewed state; no write');
        end
        focus=ready(plan);patterns=stored(c,'patterns');p=patterns(1);
        if ~strcmp(class(p),'LineScanPattern'),error('MESROI:Type','Existing Line slot required');end
        if iscell(plan.originalCollection.patterns),target=plan.originalCollection.patterns{1};else,target=plan.originalCollection.patterns(1);end
        if iscell(before.patterns),current=before.patterns{1};else,current=before.patterns(1);end
        if target.displayAverage~=current.displayAverage,error('MESROI:Average','Average changed; no guessed setter allowed');end
        guides=guide_cells(target.guideLine);
        write(fullfile(folder,'before.json'),struct('collection',before,'focus',focus));
        report.attempted=true;
        t.disableAlignToSpaceViewport();p.disableKeepSampleNumberPerCycle();
        t.setPatternGuideLine(1,guides);t.setPatternPixelSize(1,target.pixelSize);t.setPatternDriftLength(1,target.driftLength);
        if target.keepSampleNumberPerCycle,p.enableKeepSampleNumberPerCycle();end
        if ~isequal(canonical(c.toStruct()),plan.originalCollection),error('MESROI:Readback','Collection differs after recovery; no retry');end
        if plan.originalAlignment,t.enableAlignToSpaceViewport();end
        after=canonical(c.toStruct());final=ready(plan);
        if ~isequal(after,plan.originalCollection)||stored(t,'alignToSpaceViewportEnabled')~=plan.originalAlignment||~isequal(final,focus)
            error('MESROI:Final','Final restoration differs; stop for review');
        end
        report.ok=true;report.exactOriginalCollectionRestored=true;report.originalAlignmentRestored=true;
        report.guideCount=numel(guides);report.focus=final;report.collection=after;
    catch e
        report.error=[e.identifier ': ' e.message];report.stack=e.stack;
    end
    write(fullfile(folder,'result.json'),report);disp(jsonencode(rmfield_if_exists(report,'collection')));
end
function [ao,t,c]=objects()
    if ~Singleton.exists('Task_SM')||~Singleton.exists('DefaultAO'),error('MESROI:Absent','Existing MES required');end
    sm=Singleton.getInstance('Task_SM');if ~isequal(stored(sm,'state'),TaskStates.Stopped),error('MESROI:Busy','MES must remain stopped');end
    ao=Singleton.getInstance('DefaultAO');t=stored(ao,'specialScanTask');c=stored(ao,'scanPatterns');
end
function s=ready(plan)
    objects();mode=mes_match_mode();if ~mode.ao2pConfirmed,error('MESROI:Mode','AO 2P required');end
    tags={'vfAbsoluteObjective','vfAbsoluteFastZ','labelPMTInfo'};values=cell(1,3);
    figs=findall(groot,'Type','figure');fig=[];
    for j=1:numel(figs),if ~isempty(regexp(get(figs(j),'Name'),'^MES v8','once')),fig=figs(j);end;end
    if isempty(fig),error('MESROI:Figure','MES figure missing');end
    for j=1:3
        hs=findall(fig,'Type','uicontrol','Tag',tags{j});visible=gobjects(0);
        for k=1:numel(hs)
            h=hs(k);ok=true;while isgraphics(h),if isprop(h,'Visible')&&strcmp(get(h,'Visible'),'off'),ok=false;break;end;h=get(h,'Parent');end
            if ok,visible(end+1)=hs(k);end
        end
        if numel(visible)~=1,error('MESROI:Control','Require one visible focusing/PMT control');end
        if j<3,values{j}=get(visible,'Value');else,values{j}=strcmp(strtrim(get(visible,'String')),'PMT is OFF');end
    end
    s=struct('objectiveUm',values{1},'fastZUm',values{2},'pmtOff',values{3});
    if ~s.pmtOff||s.objectiveUm~=plan.expectedObjectiveUm||s.fastZUm~=plan.expectedFastZUm,error('MESROI:Focus','Readiness/focus changed; no write');end
end
function cells=guide_cells(value)
    if iscell(value),cells=value(:)';
    elseif isnumeric(value)&&ismatrix(value)&&size(value,1)==3,cells={value};
    elseif isnumeric(value)&&ndims(value)==3,cells=cell(1,size(value,1));for j=1:size(value,1),cells{j}=squeeze(value(j,:,:));end
    else,error('MESROI:Shape','Unknown recorded guides');end
end
function v=stored(o,name)
    mc=metaclass(o);p=mc.PropertyList(strcmp({mc.PropertyList.Name},name));
    if any(strcmp({mc.MethodList.Name},'subsref'))||isempty(p)||~ischar(p.GetAccess)||~strcmp(p.GetAccess,'public')||p.Dependent||p.GetObservable||~isempty(p.GetMethod),error('MESROI:Stored','Unsafe stored read');end
    v=o.(name);
end
function value=rmfield_if_exists(value,key)
    if isfield(value,key),value=rmfield(value,key);end
end
function value=canonical(value)
    value=jsondecode(jsonencode(value));
end
function write(path,value)
    if isfile(path),error('MESROI:Replay','Recovery audit already exists');end
    f=fopen(path,'w','n','UTF-8');if f<0,error('MESROI:Write','Cannot write audit');end
    cleanup=onCleanup(@()fclose(f));fprintf(f,'%s',jsonencode(value));
end
