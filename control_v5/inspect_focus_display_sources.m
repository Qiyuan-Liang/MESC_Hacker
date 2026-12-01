% Mandatory: Do not modify ANY existing MES program, code, or installation file.
% Read only the existing focus control values and their parent visibility.
inspect_display_sources();
function inspect_display_sources()
    rows = {};
    for tag = {'vfAbsoluteObjective','vfAbsoluteFastZ'}
        controls = findall(groot,'Type','uicontrol','Tag',tag{1},'Style','edit');
        for h = reshape(controls,1,[])
            row = struct('tag',tag{1},'value',get(h,'Value'),'parents',{{}});
            parent = get(h,'Parent');
            while isgraphics(parent) && ~isequal(parent,groot)
                row.parents{end+1} = struct('tag',get(parent,'Tag'),'type',get(parent,'Type'), ...
                    'visible',get(parent,'Visible'));
                if strcmp(get(parent,'Type'),'figure'), break; end
                parent = get(parent,'Parent');
            end
            rows{end+1} = row;
        end
    end
    disp(jsonencode(rows));
end
