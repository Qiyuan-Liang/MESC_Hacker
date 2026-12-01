% Mandatory: Do not modify ANY existing MES program, code, or installation file.
% Pure local structs only. No MES objects, getters or hardware commands.
mesc_test_receipt_profile();
function mesc_test_receipt_profile()
native=struct('channels',{{'UG','UR'}},'shutters',{{}},'average',3,'speed',3, ...
    'deviceStart',struct('power',10),'deviceIntermediate',struct('power',10),'deviceStop',struct('power',10));
approved=jsondecode(jsonencode(native));normalized=mes_match_normalize_receipt_profile(approved);
assert(isequal(normalized,native),'Known JSON shape/type loss did not normalize.');
changed=native;changed.channels={'UR','UG'};assert(~isequal(normalized,changed),'Channel reordering was incorrectly accepted.');
changed=native;changed.shutters={'Sh1'};assert(~isequal(normalized,changed),'Shutter change was incorrectly accepted.');
changed=native;changed.deviceStart.power=11;assert(~isequal(normalized,changed),'Power change was incorrectly accepted.');
changed=native;changed.average=4;assert(~isequal(normalized,changed),'Average change was incorrectly accepted.');
disp('PASS: receipt representation normalized; channel/shutter/power/average changes still rejected. No hardware commands.');
end
