% Mandatory: Do not modify ANY existing MES program, code, or installation file.
% Pure numeric regression, no native singleton or hardware access.
validate_bounds();
function validate_bounds()
    e=struct('lowerUm',[-500;-500;-18000],'upperUm',[500;500;-16000]);
    mes_roi_check_bounds_1137([-260 280;0 0;-17000 -17000],12,e);
    mes_roi_check_bounds_1137([-488 488;0 0;-17000 -17000],12,e);
    fail([489;0;-17000],12,e,'X');fail([0;-489;-17000],12,e,'Y');
    fail([0;0;-16010],12,e,'Z');fail([NaN;0;-17000],12,e,'Invalid');
    half=15;angle=pi/4;rotation=[cos(angle),-sin(angle);sin(angle),cos(angle)];
    corners=rotation*[-half half half -half;-half -half half half]+[487;0];
    fail([corners;-17000*ones(1,4)],1,e,'X');
    folder=fullfile(fileparts(mfilename('fullpath')),'runtime',['roi_bounds_numeric_' strrep(char(java.util.UUID.randomUUID()),'-','')]);mkdir(folder);
    f=fopen(fullfile(folder,'report.json'),'w','n','UTF-8');c=onCleanup(@()fclose(f));
    fprintf(f,'%s',jsonencode(struct('passed',7,'nativeQueries',false,'hardwareCommandsSent',false)));clear c;
end
function fail(points,margin,envelope,axis)
    try
        mes_roi_check_bounds_1137(points,margin,envelope);
    catch e
        assert(strcmp(e.identifier,'MatchedROI:Bounds')&&contains(e.message,axis));return;
    end
    error('Test:MissingRejection','Expected a bounds rejection');
end
