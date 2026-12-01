% Mandatory: Do not modify ANY existing MES program, code, or installation file.
% Static code analysis only; no MES access or pattern setter execution.
disp(jsonencode(checkcode(fullfile(fileparts(mfilename('fullpath')),'mes_roi_pattern2.m'),'-id')));
