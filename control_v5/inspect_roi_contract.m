% Mandatory: Do not modify ANY existing MES program, code, or installation file.
% Class metadata and public stored existing objects only. No copies or commands.
mesroi_inspect();
function mesroi_inspect()
    names={'ScanPatternCollection','ScanPattern','LineScanPattern','LineBasedScanPattern','MultiCubeScanPattern','ChessboardScanPattern', ...
        'DefaultAO','AOSpecialScanTask','SpecialScanProtocolManager','SpecialScanProtocol','LineMagic','LineMagicGUI'};
    report=struct('hardwareCommandsSent',false,'classes',struct(),'existing',struct());
    for j=1:numel(names)
        name=names{j};mc=meta.class.fromName(name);item=struct('path',which(name),'methods',{{}},'properties',{{}});
        if ~isempty(mc)
            for k=1:numel(mc.MethodList)
                m=mc.MethodList(k);
                if ischar(m.Access)&&strcmp(m.Access,'public')&&strcmp(m.DefiningClass.Name,name)
                    item.methods{end+1}=struct('name',m.Name,'inputs',{m.InputNames},'outputs',{m.OutputNames},'static',m.Static);
                end
            end
            for k=1:numel(mc.PropertyList)
                p=mc.PropertyList(k);item.properties{end+1}=struct('name',p.Name,'public',ischar(p.GetAccess)&&strcmp(p.GetAccess,'public'), ...
                    'dependent',p.Dependent,'getter',~isempty(p.GetMethod),'observable',p.GetObservable);
            end
        end
        report.classes.(name)=item;
        if Singleton.exists(name)
            obj=Singleton.getInstance(name);public=struct();props=metaclass(obj).PropertyList;
            for k=1:numel(props)
                p=props(k);
                if ischar(p.GetAccess)&&strcmp(p.GetAccess,'public')&&~p.Dependent&&~p.GetObservable&&isempty(p.GetMethod)&&~any(strcmp({metaclass(obj).MethodList.Name},'subsref'))
                    value=obj.(p.Name);public.(p.Name)=struct('class',class(value),'size',size(value));
                    if (isnumeric(value)||islogical(value))&&numel(value)<10,public.(p.Name).value=value;end
                end
            end
            report.existing.(name)=public;
        end
    end
    root=fileparts(mfilename('fullpath'));folder=fullfile(root,'runtime',['roi_contract_' strrep(char(java.util.UUID.randomUUID()),'-','')]);mkdir(folder);
    f=fopen(fullfile(folder,'report.json'),'w','n','UTF-8');cleanup=onCleanup(@()fclose(f));fprintf(f,'%s',jsonencode(report));disp(folder);
end
