function value=mes_focus_linear_cache(raw,cal)
% Mandatory: Do not modify ANY existing MES program, code, or installation file.
% Pure calculation on saved numeric calibration; no object methods or hardware.
% Only the observed zero-offset linear native calibration is commissioned.
    if ~isstruct(cal)||~isscalar(cal)||~all(isfield(cal,{'type','scale','offset','unit','min','max','datatype'}))|| ...
            ~strcmp(cal.type,'linear')||~strcmp(cal.datatype,'double')||~any(strcmp(cal.unit,{'um',[char(181) 'm'],[char(956) 'm']}))
        error('MESFocus:Calibration','Unsupported calibration type, datatype or physical unit');
    end
    values={raw,cal.scale,cal.offset,cal.min,cal.max};
    for k=1:numel(values)
        v=values{k};if ~isnumeric(v)||~isscalar(v)||~isreal(v)||~isfinite(v),error('MESFocus:Calibration','Finite scalar calibration required');end
    end
    if cal.scale==0||cal.offset~=0||cal.min>=cal.max,error('MESFocus:Calibration','Uncommissioned offset/scale/bounds');end
    value=double(raw)*cal.scale;
    if value<cal.min||value>cal.max,error('MESFocus:Bounds','Calibrated native cache outside its stored limits');end
end
