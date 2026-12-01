function out=mes_live_focus_model_1133(displayObjectiveUm,displayFastZUm)
% Mandatory: Do not modify ANY existing MES program, code, or installation file.
% Precise stored native model only. No device getter, query, motion or setter.
% Keep rounded display coordinates for the existing command grid and bounds.
    mgr=Singleton.getInstance('MesDeviceManager');map=stored(mgr,'deviceMap');
    keys={'ObjectiveArm','FastZ'};display=[displayObjectiveUm displayFastZUm];values=zeros(1,2);
    for k=1:2
        obj=map(keys{k});
        if ~stored(obj,'present'),error('MESFocus:Absent','Native focus device is not present.');end
        raw=stored(obj,'cachedPositionRaw');idx=stored(obj,'conversionIdx');conversion=stored(obj,'conversions');
        if ~strcmp(class(conversion),'calib')||~isempty(meta.class.fromName('calib'))|| ...
                ~isscalar(idx)||idx~=floor(idx)||idx<1||idx>numel(conversion)
            error('MESFocus:Calibration','Unknown native focus calibration storage.');
        end
        c=builtin('struct',conversion);c=c(idx);
        if strcmp(class(obj),'MesExternalPesDevice')&&c.scale==1&&c.offset==0,raw=stored(obj,'position');end
        values(k)=mes_focus_linear_cache(raw,c);
        if abs(values(k)-display(k))>.051
            error('MESFocus:Mismatch','Native %s %.4f um differs from the displayed %.4f um.',keys{k},values(k),display(k));
        end
    end
    out=struct('objectiveUm',values(1),'fastZUm',values(2),'sumUm',sum(values), ...
        'source','calibrated stored MES model; display cross-check within native 0.1 um rounding', ...
        'hardwareQueried',false,'independentEncoderVerified',false);
end
function v=stored(obj,key)
    persistent contracts;
    if isempty(contracts),contracts=containers.Map('KeyType','char','ValueType','logical');end
    name=[class(obj) '|' key];
    if ~isKey(contracts,name)
        mc=metaclass(obj);p=mc.PropertyList(strcmp({mc.PropertyList.Name},key));
        if numel(p)~=1||any(strcmp({mc.MethodList.Name},'subsref'))||~ischar(p.GetAccess)|| ...
                ~strcmp(p.GetAccess,'public')||p.Dependent||p.GetObservable||~isempty(p.GetMethod)
            error('MESFocus:Stored','Unverified stored focus property.');
        end
        contracts(name)=true;
    end
    v=obj.(key);
end
