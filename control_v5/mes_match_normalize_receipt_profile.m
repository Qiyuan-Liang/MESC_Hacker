function p=mes_match_normalize_receipt_profile(p)
% Mandatory: Do not modify ANY existing MES program, code, or installation file.
% Normalize ONLY known JSON representation losses in the APPROVED receipt.
% Never substitute any current setting or change channel/shutter/device values.
% The caller still requires exact isequal against the native pinned profile.
if isfield(p,'channels')&&iscell(p.channels)&&isvector(p.channels)
    p.channels=reshape(p.channels,1,[]);
end
if isfield(p,'shutters')&&isnumeric(p.shutters)&&isempty(p.shutters)
    p.shutters=cell(0,0);
end
end
