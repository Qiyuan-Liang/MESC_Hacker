% Mandatory: Do not modify ANY existing MES program, code, or installation file.
% Static analyzer only; does not execute the configuration bridge.
mesroi_check();
function mesroi_check()
    root=fileparts(mfilename('fullpath'));items=checkcode(fullfile(root,'mes_roi_config_v2.m'),'-id');
    path=fullfile(root,'runtime',['roi_codecheck_' strrep(char(java.util.UUID.randomUUID()),'-','') '.json']);
    f=fopen(path,'w','n','UTF-8');cleanup=onCleanup(@()fclose(f));fprintf(f,'%s',jsonencode(items));disp(path);
end
