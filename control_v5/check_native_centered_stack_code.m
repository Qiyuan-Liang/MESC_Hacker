% Mandatory: Do not modify ANY existing MES program, code, or installation file.
% MATLAB static analysis only. Does not execute the acquisition helper.
mes_native_code_check();
function mes_native_code_check()
    path=fullfile(fileparts(mfilename('fullpath')),'mes_native_centered_stack.m');
    findings=checkcode(path,'-id');disp(findings);
    folder=fullfile(fileparts(path),'runtime',['native_stack_codecheck_' strrep(char(java.util.UUID.randomUUID()),'-','')]);mkdir(folder);
    fid=fopen(fullfile(folder,'report.json'),'w','n','UTF-8');cleanup=onCleanup(@()fclose(fid));fprintf(fid,'%s',jsonencode(findings));disp(folder);
end
