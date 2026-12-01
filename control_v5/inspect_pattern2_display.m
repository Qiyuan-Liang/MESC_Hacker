% Mandatory: Do not modify ANY existing MES program, code, or installation file.
% Read existing GUI text and plot data only; no callbacks or native setters.
mesroi_display();
function mesroi_display()
    out=struct('text',{{}},'plots',{{}},'callbacksExecuted',false);
    hs=findall(groot,'Type','uicontrol','Style','text');
    for i=1:numel(hs)
        p=hs(i);ok=true;while isgraphics(p),if isprop(p,'Visible')&&strcmp(get(p,'Visible'),'off'),ok=false;break;end;p=get(p,'Parent');end
        if ok,v=get(hs(i),'String');if ischar(v),out.text{end+1}=struct('tag',get(hs(i),'Tag'),'text',v);end;end
    end
    fs=findall(groot,'Type','figure');
    for i=1:numel(fs)
        if ~strcmp(get(fs(i),'Name'),'Live window'),continue;end
        lines=findall(fs(i),'Type','line');
        for j=1:numel(lines)
            x=get(lines(j),'XData');y=get(lines(j),'YData');item=struct('tag',get(lines(j),'Tag'),'visible',get(lines(j),'Visible'),'points',numel(x),'x',[],'y',[]);
            if numel(x)<=2000,item.x=x;item.y=y;end
            out.plots{end+1}=item;
        end
    end
    folder=fullfile(fileparts(mfilename('fullpath')),'runtime',['pattern2_display_' strrep(char(java.util.UUID.randomUUID()),'-','')]);mkdir(folder);
    fid=fopen(fullfile(folder,'report.json'),'w','n','UTF-8');cleanup=onCleanup(@()fclose(fid));fprintf(fid,'%s',jsonencode(out));disp(folder);
end
