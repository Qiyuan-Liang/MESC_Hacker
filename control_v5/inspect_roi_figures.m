% Mandatory: Do not modify ANY existing MES program, code, or installation file.
% Existing figure/control descriptions only; no callbacks or hardware operations.
mesroi_figures();
function mesroi_figures()
    figs=findall(groot,'Type','figure');out={};
    for j=1:numel(figs)
        out{j}=struct('name',get(figs(j),'Name'),'tag',get(figs(j),'Tag'),'visible',get(figs(j),'Visible'));
    end
    sm=[];if Singleton.exists('Task_SM'),sm=Singleton.getInstance('Task_SM');end
    status=struct('figures',{out},'hardwareCommandsSent',false,'taskClass',class(sm));
    if ~isempty(sm),p=findprop(sm,'state');if ~p.Dependent&&isempty(p.GetMethod),status.state=char(sm.state);end;end
    path=fullfile(fileparts(mfilename('fullpath')),'runtime',['roi_figures_' strrep(char(java.util.UUID.randomUUID()),'-','') '.json']);
    f=fopen(path,'w','n','UTF-8');cleanup=onCleanup(@()fclose(f));fprintf(f,'%s',jsonencode(status));disp(status);disp(path);
end
