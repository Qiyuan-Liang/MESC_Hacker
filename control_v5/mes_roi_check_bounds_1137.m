function mes_roi_check_bounds_1137(points,margin,envelope)
% Mandatory: Do not modify ANY existing MES program, code, or installation file.
% Pure absolute-coordinate footprint check; no vendor object or hardware access.
    lo=envelope.lowerUm(:);hi=envelope.upperUm(:);
    if ~isnumeric(points)||size(points,1)~=3||isempty(points)||any(~isfinite(points(:)))|| ...
            ~isscalar(margin)||~isfinite(margin)||margin<=0||numel(lo)~=3||numel(hi)~=3|| ...
            any(~isfinite([lo;hi]))||any(lo+margin>hi-margin)
        error('MatchedROI:Bounds','Invalid ROI footprint, drift margin or AO limits.');
    end
    names='XYZ';
    for axis=1:3
        requested=[min(points(axis,:))-margin,max(points(axis,:))+margin];
        if requested(1)<lo(axis)-1e-6||requested(2)>hi(axis)+1e-6
            error('MatchedROI:Bounds','%s footprint including %.3f um margin is [%.3f, %.3f] um; calibrated AO range is [%.3f, %.3f] um. The displayed FOV is not a limit.', ...
                names(axis),margin,requested(1),requested(2),lo(axis),hi(axis));
        end
    end
end
