% Mandatory: Do not modify ANY existing MES program, code, or installation file.
% Parse project source only; do not run/construct any MES object or command.
mesc_check_live_match_syntax();
function mesc_check_live_match_syntax()
root=fileparts(mfilename('fullpath'));
messages=checkcode(fullfile(root,'mes_live_match_dispatch.m'),'-struct');
disp(jsonencode(messages));
end
