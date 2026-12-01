% Mandatory: Do not modify ANY existing MES program, code, or installation file.
% Static MATLAB code analysis only; does not execute the candidate bridge.
mes113_check();
function mes113_check()
    root=fileparts(mfilename('fullpath'));
    messages=checkcode(fullfile(root,'runtime','release_113','mes_live_match_dispatch.m'),'-id');
    f=fopen(fullfile(root,'runtime','release_113','checkcode.json'),'w','n','UTF-8');cleanup=onCleanup(@()fclose(f));fprintf(f,'%s',jsonencode(messages));
    fprintf('Static check returned %d messages. Candidate was not executed.\n',numel(messages));
end
