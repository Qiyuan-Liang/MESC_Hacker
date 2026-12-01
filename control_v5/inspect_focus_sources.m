% Mandatory: Do not modify ANY existing MES program, code, or installation file.
% Metadata and non-observable stored fields only. No getter/callback/hardware call.
mes_focus_sources();
function mes_focus_sources()
    out=struct('classes',struct(),'existing',struct(),'hardwareCommandsSent',false);
    for name={'AOFocusingPanelController','AOFocusingPanelModel','PES_SM','MesDeviceManager','MesDeviceWithNumericPosition','zSetter','AORasterScanTask','SpecialScanProtocol','ScanPatternCollection','ScanPattern'}
        mc=meta.class.fromName(name{1});rows={};methods={};
        if isempty(mc),continue;end
        for i=1:numel(mc.PropertyList)
            p=mc.PropertyList(i);rows{end+1}=struct('name',p.Name,'public',ischar(p.GetAccess)&&strcmp(p.GetAccess,'public'),'dependent',p.Dependent,'observable',p.GetObservable,'getter',~isempty(p.GetMethod));
        end
        for i=1:numel(mc.MethodList)
            m=mc.MethodList(i);if ischar(m.Access)&&strcmp(m.Access,'public')&&strcmp(m.DefiningClass.Name,name{1})
                methods{end+1}=struct('name',m.Name,'inputs',{m.InputNames},'static',m.Static);
            end
        end
        out.classes.(name{1})=struct('properties',{rows},'methods',{methods});
        if Singleton.exists(name{1})
            obj=Singleton.getInstance(name{1});data=struct();
            if ~any(strcmp({mc.MethodList.Name},'subsref'))
                for i=1:numel(mc.PropertyList)
                    p=mc.PropertyList(i);if ischar(p.GetAccess)&&strcmp(p.GetAccess,'public')&&~p.Dependent&&~p.GetObservable&&isempty(p.GetMethod)
                        v=obj.(p.Name);item=struct('class',class(v),'size',size(v));if (isnumeric(v)||islogical(v))&&numel(v)<10,item.value=v;end
                        data.(p.Name)=item;
                    end
                end
            end
            out.existing.(name{1})=data;
        end
    end
    out.loadPatterns=struct('nargin',nargin('loadPatterns'),'help',help('loadPatterns'));
    root=fileparts(mfilename('fullpath'));folder=fullfile(root,'runtime',['focus_sources_' strrep(char(java.util.UUID.randomUUID()),'-','')]);mkdir(folder);
    f=fopen(fullfile(folder,'report.json'),'w','n','UTF-8');cleanup=onCleanup(@()fclose(f));fprintf(f,'%s',jsonencode(out));disp(folder);
end
