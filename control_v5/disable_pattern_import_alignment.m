% Mandatory: Do not modify ANY existing MES program, code, or installation file.
% One reviewed runtime flag change on the existing special task. No pattern
% import, task copy, motion, acquisition, illumination, serial or vendor-file write.
mes_import_alignment_off(mesImportAlignmentRequestFile);
function mes_import_alignment_off(path)
    q=jsondecode(fileread(path));folder=fileparts(path);r=struct('id',q.id,'ok',false,'attempted',false,'uncertain',false,'error','');
    try
        if isfile(fullfile(folder,'consumed.json')),error('ImportAlign:Replay','Consumed request; never repeat');end
        write(fullfile(folder,'consumed.json'),struct('id',q.id));
        if ~strcmp(q.action,'disable_alignment_once')||abs(posixtime(datetime('now','TimeZone','UTC'))-q.createdAt)>20,error('ImportAlign:Request','Fresh reviewed request required');end
        sm=Singleton.getInstance('Task_SM');if ~isequal(plain(sm,'state'),TaskStates.Stopped),error('ImportAlign:Busy','MES must be stopped');end
        mode=mes_match_mode();if ~mode.ao2pConfirmed,error('ImportAlign:Mode','AO2P must remain selected');end
        ao=Singleton.getInstance('DefaultAO');task=plain(ao,'specialScanTask');col=plain(ao,'scanPatterns');protocol=plain(col,'protocol');
        collection=canonical(col.toStruct());pr=canonical(protocol.toStruct());focus=mes_cached_focus();
        if ~isequal(collection,q.expected.collection)||~isequal(pr,q.expected.protocol)||~isequal(focus,q.expected.focus)|| ...
                ~plain(task,'alignToSpaceViewportEnabled')||~q.expected.alignmentEnabled
            error('ImportAlign:Changed','Current state differs from the reviewed post-import baseline; no write');
        end
        r.attempted=true;r.uncertain=true;
        task.disableAlignToSpaceViewport();
        r.alignmentEnabled=plain(task,'alignToSpaceViewportEnabled');
        r.collectionUnchanged=isequal(canonical(col.toStruct()),collection);
        r.protocolUnchanged=isequal(canonical(protocol.toStruct()),pr);r.focusUnchanged=isequal(mes_cached_focus(),focus);
        if r.alignmentEnabled||~r.collectionUnchanged||~r.protocolUnchanged||~r.focusUnchanged
            error('ImportAlign:Readback','Unexpected state after flag change; no retry or automatic restore');
        end
        r.ok=true;r.uncertain=false;r.patternImportSent=false;r.hardwareCommandsSent=false;
    catch e,r.error=[e.identifier ': ' e.message];r.stack=e.stack;end
    write(fullfile(folder,'reply.json'),r);
end
function v=plain(o,key)
    mc=metaclass(o);p=mc.PropertyList(strcmp({mc.PropertyList.Name},key));
    if isempty(p)||any(strcmp({mc.MethodList.Name},'subsref'))||~ischar(p.GetAccess)||~strcmp(p.GetAccess,'public')||p.Dependent||p.GetObservable||~isempty(p.GetMethod),error('ImportAlign:Stored','Unsafe stored read');end
    v=o.(key);
end
function value=canonical(value),value=jsondecode(jsonencode(value));end
function write(path,value)
    if isfile(path),error('ImportAlign:Replay','Audit exists');end
    fid=fopen(path,'w','n','UTF-8');if fid<0,error('ImportAlign:Audit','Cannot write audit');end
    cleanup=onCleanup(@()fclose(fid));fprintf(fid,'%s',jsonencode(value));
end
