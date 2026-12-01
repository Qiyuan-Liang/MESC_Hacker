% Mandatory: Do not modify ANY existing MES program, code, or installation file.
% Explicitly authorized test preparation only. Stop the existing native Live
% raster once, never a recording/sequence, and never repeat an uncertain stop.
stop_existing_live_local(meszLiveStopRequestFile);
function stop_existing_live_local(requestFile)
    request=jsondecode(fileread(requestFile));folder=fileparts(requestFile);
    root=fileparts(mfilename('fullpath'));
    if ~startsWith(folder,[fullfile(root,'runtime') filesep])||~request.authorizedStopLive
        error('MESLiveStop:Scope','Require explicit project test authorization.');
    end
    age=posixtime(datetime('now','TimeZone','UTC'))-request.createdAt;
    if age<0||age>15,error('MESLiveStop:Expired','Expired stop request.');end
    marker=fullfile(folder,'stop_consumed.json');
    if isfile(marker),error('MESLiveStop:Replay','Stop request already consumed.');end
    fid=fopen(marker,'w');if fid<0,error('MESLiveStop:Audit','Cannot consume stop request.');end
    fprintf(fid,'{"consumed":true}');fclose(fid);
    out=struct('attempted',false,'stopped',false,'error','','matlabPid',feature('getpid'));
    try
        mode=mes_match_mode();
        if ~mode.ao2pConfirmed,error('MESLiveStop:Mode','Require AO 2P mode.');end
        sm=Singleton.getInstance('Task_SM');task=stored(sm,'activeTask');
        if ~strcmp(char(stored(sm,'state')),'Running')|| ...
                ~strcmp(class(task),'AORasterScanTask')||~strcmp(char(stored(task,'mode')),'Live')
            error('MESLiveStop:Scope','Current task is not a native Live raster. No stop sent.');
        end
        out.attempted=true;
        task.stop();
        out.stopped=strcmp(char(stored(sm,'state')),'Stopped');
        if ~out.stopped,error('MESLiveStop:Pending','Native stop not finished; no retry.');end
    catch failure
        out.error=[failure.identifier ': ' failure.message];
    end
    replyFile=fullfile(folder,'stop_reply.json');
    if isfile(replyFile),error('MESLiveStop:Replay','Stop result already exists.');end
    fid=fopen(replyFile,'w');
    if fid<0,error('MESLiveStop:Audit','Cannot save stop result.');end
    fprintf(fid,'%s',jsonencode(out));fclose(fid);
    disp(['LIVE_STOP_REPORT ' jsonencode(out)]);
end
function value=stored(obj,key)
    mc=metaclass(obj);p=mc.PropertyList(strcmp({mc.PropertyList.Name},key));
    if any(strcmp({mc.MethodList.Name},'subsref'))||numel(p)~=1|| ...
            ~ischar(p.GetAccess)||~strcmp(p.GetAccess,'public')||p.Dependent||p.GetObservable||~isempty(p.GetMethod)
        error('MESLiveStop:Stored','Unverified stored property.');
    end
    value=obj.(key);
end
