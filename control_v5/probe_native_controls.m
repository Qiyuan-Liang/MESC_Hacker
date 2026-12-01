% Mandatory: Do not modify ANY existing MES program, code, or installation file.
% One short read-only automation call. No timers, loops, hardware getters,
% callbacks, setters, constructors or private controller access.
mesz5_probe();

function mesz5_probe()
    root = fileparts(mfilename('fullpath'));
    report = struct('version', version, 'matlabRoot', matlabroot, ...
        'hardwareCommandsSent', false, 'controls', {{}}, 'contracts', struct());
    figs = findall(groot, 'Type', 'figure');
    found = gobjects(0);
    for k=1:numel(figs)
        if ~isempty(regexp(get(figs(k),'Name'), '^MES v8', 'once'))
            found(end+1)=figs(k); %#ok<AGROW>
        end
    end
    if numel(found)~=1, error('MESZ5:Figure','Require exactly one existing MES figure.'); end
    report.figureName=get(found,'Name');
    controls=findall(found,'Type','uicontrol');
    for k=1:numel(controls)
        h=controls(k); if ~visible(h), continue; end
        tag=get(h,'Tag'); if isempty(tag), continue; end
        item=struct('tag',tag,'style',get(h,'Style'),'string',{get(h,'String')}, ...
            'value',get(h,'Value'),'enabled',get(h,'Enable'),'callback',describe(get(h,'Callback')));
        widget=getappdata(h,'objdata');
        if any(strcmp(class(widget),{'valuefield','radiolist'})) && isempty(meta.class.fromName(class(widget)))
            data=builtin('struct',widget); item.widgetClass=class(widget);
            item.widgetFields=fieldnames(data);
            for name={'min','max','value','callback','userdata','tag'}
                key=name{1}; if ~isfield(data,key),continue;end
                item.(['widget_' key])=describe(data.(key));
            end
        end
        widget2=getappdata(h,'objdata_valuefield2');
        if strcmp(class(widget2),'valuefield2') && isempty(meta.class.fromName('valuefield2'))
            data2=builtin('struct',widget2);item.widget2Fields=fieldnames(data2);
            if isfield(data2,'callback'),item.widget2Callback=describe(data2.callback);end
        end
        radio=getappdata(h,'objdata_radiolist');
        if strcmp(class(radio),'radiolist') && isempty(meta.class.fromName('radiolist'))
            rd=builtin('struct',radio);item.radioFields=fieldnames(rd);
            if isfield(rd,'callback'),item.radioCallback=describe(rd.callback);end
        end
        report.controls{end+1}=item;
    end
    for name={'Task_SM','Singleton','AOZStackTask','ZStackParams','TaskResult','Task_SMStates','TaskStates','Microscope_SM','Viewport','GeomTransRotTransl','SmartParamDouble','SmartParamInt','StopReasons','TaskStopReasons','radiolist','valuefield2'}
        key=name{1}; mc=meta.class.fromName(key); item=struct('path',which(key),'methods',{{}},'properties',{{}},'enums',{{}});
        if ~isempty(mc)
            for k=1:numel(mc.MethodList)
                m=mc.MethodList(k); if iscell(m),m=m{1};end
                if strcmp(m.DefiningClass.Name,key)
                    item.methods{end+1}=struct('name',m.Name,'static',m.Static,'access',describe(m.Access),'inputs',{m.InputNames});
                end
            end
            for k=1:numel(mc.PropertyList)
                p=mc.PropertyList(k); if iscell(p),p=p{1};end
                getter=false; if isprop(p,'GetMethod'),getter=~isempty(p.GetMethod);end
                item.properties{end+1}=struct('name',p.Name,'access',describe(p.GetAccess), ...
                    'dependent',p.Dependent,'observable',p.GetObservable,'customGetter',getter);
            end
            for k=1:numel(mc.EnumerationMemberList)
                e=mc.EnumerationMemberList(k);if iscell(e),e=e{1};end
                item.enums{end+1}=e.Name;
            end
        end
        report.contracts.(key)=item;
    end
    dest=fullfile(root,'probe_native_controls.json');
    f=fopen(dest,'w','n','UTF-8'); if f<0,error('MESZ5:Write','Cannot write report.');end
    guard=onCleanup(@()fclose(f));fprintf(f,'%s',jsonencode(report));clear guard;
    fprintf('MESZ5 passive report: %s\nNo hardware commands or callbacks.\n',dest);
end

function yes=visible(h)
    yes=true;
    while isgraphics(h)
        if isprop(h,'Visible') && strcmp(get(h,'Visible'),'off'),yes=false;return;end
        h=get(h,'Parent');
    end
end

function out=describe(value)
    if ischar(value)||isstring(value)||isnumeric(value)||islogical(value)
        out=value;
    elseif isa(value,'function_handle')
        d=functions(value);out=struct('function',d.function,'file',d.file);
    else
        out=struct('class',class(value));
    end
end
