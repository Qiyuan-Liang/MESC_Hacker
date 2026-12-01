% Mandatory: Do not modify ANY existing MES program, code, or installation file.
% One same-profile, two-center Chessboard configuration mock. Keep the verified
% result; no retry/rollback, acquisition, motion, illumination or serial commands.
mes_chessboard_mock(mesChessboardMockRequestFile);
function mes_chessboard_mock(path)
    q=jsondecode(fileread(path));folder=fileparts(path);r=struct('id',q.id,'ok',false,'attempted',false,'uncertain',false,'error','');
    try
        if isfile(fullfile(folder,'consumed.json')),error('ChessMock:Replay','Consumed request; never repeat');end
        write(fullfile(folder,'consumed.json'),struct('id',q.id));
        if ~strcmp(q.action,'two_center_translation_mock')||abs(posixtime(datetime('now','TimeZone','UTC'))-q.createdAt)>20,error('ChessMock:Request','Fresh explicit mock required');end
        sm=Singleton.getInstance('Task_SM');mode=mes_match_mode();if ~isequal(plain(sm,'state'),TaskStates.Stopped)||~mode.ao2pConfirmed,error('ChessMock:Readiness','Stopped AO2P required');end
        ao=Singleton.getInstance('DefaultAO');task=plain(ao,'specialScanTask');col=plain(ao,'scanPatterns');pr=plain(col,'protocol');focus=mes_cached_focus();
        before=canonical(col.toStruct());protocol=canonical(pr.toStruct());
        if ~isequal(before,q.expected.collection)||~isequal(protocol,q.expected.protocol)||~isequal(focus,q.expected.focus)||plain(task,'alignToSpaceViewportEnabled')
            error('ChessMock:Changed','Profile/protocol/focus/alignment differs; no write');
        end
        if iscell(before.patterns),p=before.patterns{2};else,p=before.patterns(2);end
        if p.scanMode~=3||p.keepSampleNumberPerCycle||~isequal(size(p.centerPoints),[3 2])||~isequal(size(q.proposal.targetCenters),[3 2])
            error('ChessMock:Profile','Only imported fixed-pixel two-center Chessboard profile allowed');
        end
        points=q.proposal.targetCenters;delta=points-p.centerPoints;
        if ~all(isfinite(points(:)))||max(abs(delta(:,1)-delta(:,2)))>1e-8,error('ChessMock:Rigid','Translation only; preserve spacing');end
        viewport=plain(plain(ao,'rasterScanTask'),'viewport');geom=plain(viewport,'geomTrans');e=plain(plain(geom,'m_rot'),'e');e=e(:);w=e(1);x=e(2);y=e(3);z=e(4);
        vr=[1-2*(y*y+z*z),2*(x*y-z*w),2*(x*z+y*w);2*(x*y+z*w),1-2*(x*x+z*z),2*(y*z-x*w);2*(x*z-y*w),2*(y*z+x*w),1-2*(x*x+y*y)];
        qt=p.rotation(:);x=qt(1);y=qt(2);z=qt(3);w=qt(4);
        rr=[1-2*(y*y+z*z),2*(x*y-z*w),2*(x*z+y*w);2*(x*y+z*w),1-2*(x*x+z*z),2*(y*z-x*w);2*(x*z-y*w),2*(y*z+x*w),1-2*(x*x+y*y)];
        h=p.edgeSize/2;offsets=[-h h h -h;-h -h h h;0 0 0 0];corners=[points(:,1)+rr*offsets points(:,2)+rr*offsets];
        tr=plain(geom,'m_transl');local=vr'*(corners-tr(:));margin=2*max(p.pixelSizeX,p.pixelSizeY);
        if any(local(1,:)<margin|local(1,:)>plain(viewport,'width')-margin|local(2,:)<margin|local(2,:)>plain(viewport,'height')-margin)|| ...
                any(abs(corners(3,:)-focus.objectiveUm)>1000-margin),error('ChessMock:Bounds','Whole tilted ROI footprint out of envelope');end
        predicted=before;if iscell(predicted.patterns),predicted.patterns{2}.centerPoints=points;else,predicted.patterns(2).centerPoints=points;end
        write(fullfile(folder,'before.json'),struct('collection',before,'protocol',protocol,'focus',focus,'alignmentEnabled',false));
        r.attempted=true;r.uncertain=true;
        task.setPatternCenterPoints(2,points);
        actual=canonical(col.toStruct());r.entireCollectionMatchesPrediction=isequal(actual,predicted);
        r.protocolUnchanged=isequal(canonical(pr.toStruct()),protocol);r.focusUnchanged=isequal(mes_cached_focus(),focus);
        r.alignmentDisabled=~plain(task,'alignToSpaceViewportEnabled');r.collection=actual;
        if ~r.entireCollectionMatchesPrediction||~r.protocolUnchanged||~r.focusUnchanged||~r.alignmentDisabled,error('ChessMock:Readback','Unexpected native state; no retry/restore');end
        r.ok=true;r.uncertain=false;r.roiCount=2;r.keptLoaded=true;r.samplingAndOrientationUnchanged=true;r.otherPatternsUnchanged=true;
        r.physicalMotionSent=false;r.scanStarted=false;r.cellIdentityVerified=false;r.placement='No-specimen centroid-to-focus configuration mock';
    catch e,r.error=[e.identifier ': ' e.message];r.stack=e.stack;end
    write(fullfile(folder,'reply.json'),r);
end
function v=plain(o,key)
    mc=metaclass(o);p=mc.PropertyList(strcmp({mc.PropertyList.Name},key));
    if isempty(p)||any(strcmp({mc.MethodList.Name},'subsref'))||~ischar(p.GetAccess)||~strcmp(p.GetAccess,'public')||p.Dependent||p.GetObservable||~isempty(p.GetMethod),error('ChessMock:Stored','Unsafe stored read');end
    v=o.(key);
end
function v=canonical(v),v=jsondecode(jsonencode(v));end
function write(path,v)
    if isfile(path),error('ChessMock:Replay','Audit exists');end
    fid=fopen(path,'w','n','UTF-8');if fid<0,error('ChessMock:Audit','Cannot write audit');end
    cleanup=onCleanup(@()fclose(fid));fprintf(fid,'%s',jsonencode(v));
end
