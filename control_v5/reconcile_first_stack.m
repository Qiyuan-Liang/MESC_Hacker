% Mandatory: Do not modify ANY existing MES program, code, or installation file.
% READ-ONLY reconciliation of the one identified initial trial. No callbacks.
mesz5_reconcile_first();
function mesz5_reconcile_first()
    sm=Singleton.getInstance('Task_SM');
    if ~isequal(sm.state,TaskStates.Stopped),error('MESZ5:Busy','Not stopped.');end
    t=sm.activeTask;
    if ~strcmp(class(t),'AOZStackTask')||~isequal(t.mUnitHandle,[11 0 3])
        error('MESZ5:Identity','Task identity no longer matches this trial.');
    end
    r=t.result;
    if ~isequal(r.mUnitHandle,[11 0 3])||~isequal(r.stopReason,Kpm2StopReasons.Finished)
        error('MESZ5:Identity','Expected exact finished result absent.');
    end
    id='36242815c69b4ac58097329ffb605a08';
    dir=fullfile(fileparts(mfilename('fullpath')),'runtime',['operation_' id]);
    dest=fullfile(dir,'terminal.json');if isfile(dest),error('MESZ5:Replay','Terminal already recorded.');end
    out=struct('id',id,'status','task_finished','finished',true,'unitHandle',r.mUnitHandle, ...
        'taskClass',class(t),'stopReason',char(r.stopReason),'error','','imageFile','', ...
        'provenance','read_only_reconciliation_of_pinned_trial');
    f=fopen(dest,'w','n','UTF-8');c=onCleanup(@()fclose(f));fprintf(f,'%s',jsonencode(out));clear c;
    fprintf('Exact initial stack result reconciled read-only. No retry or hardware command.\n');
end
