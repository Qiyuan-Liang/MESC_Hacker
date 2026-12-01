function out=mes_roi_ao_envelope_1137(points,objectiveUm)
% Mandatory: Do not modify ANY existing MES program, code, or installation file.
% Native calibrated geometry query on detached viewports, no scan/device command.
% Space returns allowed centers for the supplied footprint, not image boundaries.
    if ~isnumeric(points)||size(points,1)~=3||isempty(points)||any(~isfinite(points(:)))|| ...
            ~isscalar(objectiveUm)||~isfinite(objectiveUm)
        error('MatchedROI:Geometry','Require finite absolute XYZ coordinates');
    end
    lower=[-inf;-inf];upper=[inf;inf];depths=unique([min(points(3,:)),max(points(3,:))]);
    for z=depths
        a=limits_at(z,1);b=limits_at(z,2);
        if max(abs(a(:)-b(:)))>1e-6
            error('MatchedROI:ScanEnvelope','Native XY limits do not describe a consistent absolute scan envelope.');
        end
        lower=max(lower,a(:,1));upper=min(upper,a(:,2));
    end
    mgr=Singleton.getInstance('MesDeviceManager');map=stored(mgr,'deviceMap');device=map('FastZ');
    conversions=stored(device,'conversions');idx=stored(device,'conversionIdx');
    if ~strcmp(class(conversions),'calib')||~isempty(meta.class.fromName('calib'))|| ...
            ~isscalar(idx)||idx~=floor(idx)||idx<1||idx>numel(conversions)
        error('MatchedROI:ScanEnvelope','Unknown stored AO Z calibration.');
    end
    data=builtin('struct',conversions);cal=data(idx);
    mes_focus_linear_cache(0,cal); % Validate the established physical-unit contract.
    zLimits=[max(-1000,cal.min),min(1000,cal.max)]+objectiveUm;
    out=struct('lowerUm',[lower;zLimits(1)],'upperUm',[upper;zLimits(2)], ...
        'source','native Space.getXYLimitsForViewport detached-footprint queries and stored AO Z calibration', ...
        'displayedViewportUsedAsLimit',false,'objectiveUm',objectiveUm);
    if any(~isfinite([out.lowerUm;out.upperUm]))||any(out.lowerUm>=out.upperUm)
        error('MatchedROI:ScanEnvelope','Invalid calibrated AO scan envelope.');
    end
end
function limits=limits_at(z,width)
    view=Viewport(0,0,z,width,width,0,0,0,2,2);
    [x,y]=Space.getXYLimitsForViewport(view);
    limits=[x(:)';y(:)']+[-width/2,width/2];
    if ~isequal(size(limits),[2 2])||any(~isfinite(limits(:)))
        error('MatchedROI:ScanEnvelope','Native absolute XY limit query failed.');
    end
end
function v=stored(obj,key)
    mc=metaclass(obj);p=mc.PropertyList(strcmp({mc.PropertyList.Name},key));
    if numel(p)~=1||any(strcmp({mc.MethodList.Name},'subsref'))||~ischar(p.GetAccess)|| ...
            ~strcmp(p.GetAccess,'public')||p.Dependent||p.GetObservable||~isempty(p.GetMethod)
        error('MatchedROI:ScanEnvelope','Unverified stored calibration field.');
    end
    v=obj.(key);
end
