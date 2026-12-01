% Mandatory: Do not modify ANY existing MES program, code, or installation file.
% Offline numeric tests only. No native device, getter, movement or acquisition.
focus_linear_cache_tests();
function focus_linear_cache_tests()
    cal=struct('type','linear','scale',-.01,'offset',0,'unit',[char(181) 'm'],'min',-48000,'max',0,'datatype','double');
    assert(abs(mes_focus_linear_cache(1730465,cal)+17304.65)<1e-9);
    assert(mes_focus_linear_cache(0,cal)==0);
    ao=cal;ao.scale=1;ao.min=-1000;ao.max=1000;
    assert(mes_focus_linear_cache(-12,ao)==-12);assert(mes_focus_linear_cache(12,ao)==12);
    bad=cal;bad.offset=1;reject(1,bad);bad=cal;bad.type='lookup';reject(1,bad);
    bad=cal;bad.unit='counts';reject(1,bad);reject(NaN,cal);reject(-1,cal);
    receipt=struct('rawCache',[1730465 0],'scale',[-.01 1],'checked',true);decoded=jsondecode(jsonencode(receipt));
    assert(~isequal(receipt,decoded)); % MATLAB JSON vectors are decoded as columns.
    assert(isequal(jsondecode(jsonencode(receipt)),jsondecode(jsonencode(decoded))));
    decoded.rawCache(1)=decoded.rawCache(1)+1;
    assert(~isequal(jsondecode(jsonencode(receipt)),jsondecode(jsonencode(decoded))));
    folder=fullfile(fileparts(mfilename('fullpath')),'runtime',['focus_linear_tests_' strrep(char(java.util.UUID.randomUUID()),'-','')]);mkdir(folder);
    fid=fopen(fullfile(folder,'report.json'),'w','n','UTF-8');c=onCleanup(@()fclose(fid));fprintf(fid,'%s',jsonencode(struct('passed',12,'hardwareCommandsSent',false)));disp(folder);
end
function reject(raw,cal)
    caught=false;try,mes_focus_linear_cache(raw,cal);catch,caught=true;end
    assert(caught,'Unsafe conversion should reject');
end
