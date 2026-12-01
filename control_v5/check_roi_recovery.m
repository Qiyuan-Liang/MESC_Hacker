% Mandatory: Do not modify ANY existing MES program, code, or installation file.
% Static code analysis only. No recovery execution or MES access.
mesroi_recovery_check();
function mesroi_recovery_check()
    root=fileparts(mfilename('fullpath'));
    items=checkcode(fullfile(root,'restore_reviewed_roi_config.m'),'-id');disp(jsonencode(items));
end
