% Mandatory: Do not modify ANY existing MES program, code, or installation file.
% Passive stored metadata and native control values; no getters or callbacks.
inspect_envelope();
function inspect_envelope()
    if ~Singleton.exists('Task_SM'),error('ROIInspect:State','MES is absent');end
    sm=Singleton.getInstance('Task_SM');
    if ~isequal(sm.state,TaskStates.Stopped),error('ROIInspect:State','MES must be stopped');end
    out=struct('hardwareCommandsSent',false,'classes',struct(),'controls',{{}});
    for name={'DefaultAO','Space','Viewport','AOCoordinateTuning'}
        mc=meta.class.fromName(name{1});item=struct('properties',{{}},'methods',{{}});
        if ~isempty(mc)
            for k=1:numel(mc.PropertyList)
                p=mc.PropertyList(k);
                item.properties{end+1}=struct('name',p.Name,'public',ischar(p.GetAccess)&&strcmp(p.GetAccess,'public'), ...
                    'dependent',p.Dependent,'getter',~isempty(p.GetMethod),'observable',p.GetObservable);
            end
            for k=1:numel(mc.MethodList)
                m=mc.MethodList(k);
                if strcmp(m.DefiningClass.Name,name{1})
                    item.methods{end+1}=struct('name',m.Name,'inputs',{m.InputNames},'outputs',{m.OutputNames}, ...
                        'public',ischar(m.Access)&&strcmp(m.Access,'public'),'static',m.Static);
                end
            end
        end
        out.classes.(name{1})=item;
    end
    figs=findall(groot,'Type','figure');
    for j=1:numel(figs)
        figureName=get(figs(j),'Name');
        if ~ischar(figureName)||~isrow(figureName)||isempty(regexp(figureName,'^MES v8','once')),continue;end
        controls=findall(figs(j),'Type','uicontrol');
        for k=1:numel(controls)
            h=controls(k);text=get(h,'String');tag=get(h,'Tag');
            if (ischar(text)&&isrow(text)&&~isempty(regexp(text,'^Obj_\d+x$','once'))) || ...
                    any(strcmp(tag,{'vfWidth','vfHeight'}))
                p=get(h,'Parent');pt='';if isprop(p,'Tag'),pt=get(p,'Tag');end
                out.controls{end+1}=struct('tag',tag,'parent',pt,'text',{text},'style',get(h,'Style'), ...
                    'value',get(h,'Value'),'minimum',get(h,'Min'),'maximum',get(h,'Max'));
            end
        end
    end
    if Singleton.exists('Space')
        space=Singleton.getInstance('Space');view=space.viewport;
        [x,y]=space.getXYLimits();[vx,vy]=Space.getXYLimitsForViewport(view);
        out.limits=struct('x',x,'y',y,'viewportX',vx,'viewportY',vy, ...
            'width',view.width,'height',view.height,'origin',view.geomTrans.m_transl);
        before=view.toStruct();out.detached={};
        for origin={[0 0],[10 20]}
            a=origin{1};probe=Viewport(a(1),a(2),view.geomTrans.m_transl(3),1,1,0,0,0,2,2);
            [px,py]=Space.getXYLimitsForViewport(probe);
            out.detached{end+1}=struct('origin',probe.geomTrans.m_transl,'width',probe.width,'height',probe.height,'xLimits',px,'yLimits',py);
        end
        assert(isequaln(view.toStruct(),before),'Native viewport changed during detached geometry queries');
    end
    folder=fullfile(fileparts(mfilename('fullpath')),'runtime',['roi_envelope_' strrep(char(java.util.UUID.randomUUID()),'-','')]);mkdir(folder);
    f=fopen(fullfile(folder,'report.json'),'w','n','UTF-8');c=onCleanup(@()fclose(f));fprintf(f,'%s',jsonencode(out));clear c;disp(folder);
end
