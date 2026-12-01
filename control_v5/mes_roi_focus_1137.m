function result=mes_roi_focus_1137()
% Mandatory: Do not modify ANY existing MES program, code, or installation file.
% Configuration-only cached focus proof, independent of the visible GUI page.
% No device getters, focus command, acquisition or disabled-control override.
    if ~Singleton.exists('MesDeviceManager')||~Singleton.exists('Space')
        error('MESFocus:Absent','Require the existing MES focus model and Space.');
    end
    mgr=Singleton.getInstance('MesDeviceManager');map=stored(mgr,'deviceMap');
    keys={'ObjectiveArm','FastZ'};values=zeros(1,2);
    for k=1:2
        obj=map(keys{k});
        if ~stored(obj,'present'),error('MESFocus:Absent','Native focus device is absent.');end
        raw=stored(obj,'cachedPositionRaw');idx=stored(obj,'conversionIdx');conversion=stored(obj,'conversions');
        if ~strcmp(class(conversion),'calib')||~isempty(meta.class.fromName('calib'))|| ...
                ~isscalar(idx)||idx~=floor(idx)||idx<1||idx>numel(conversion)
            error('MESFocus:Calibration','Unknown stored focus calibration.');
        end
        c=builtin('struct',conversion);c=c(idx);
        if strcmp(class(obj),'MesExternalPesDevice')&&c.scale==1&&c.offset==0,raw=stored(obj,'position');end
        values(k)=mes_focus_linear_cache(raw,c);
    end
    space=Singleton.getInstance('Space');view=stored(space,'viewport');
    geometry=stored(view,'geomTrans');origin=stored(geometry,'m_transl');
    if numel(origin)~=3||any(~isfinite(origin))||abs(origin(3)-sum(values))>.151
        error('MESFocus:Mismatch','Stored MES Space Z and calibrated focus cache disagree; let native focus settle before loading.');
    end
    result=struct('objectiveUm',values(1),'fastZUm',values(2),'sumUm',sum(values), ...
        'spaceZUm',origin(3),'source','calibrated native focus cache cross-checked with stored Space viewport Z', ...
        'hardwareQueried',false,'nativeGuiRequired',false,'independentEncoderVerified',false);
end
function v=stored(obj,key)
    mc=metaclass(obj);p=mc.PropertyList(strcmp({mc.PropertyList.Name},key));
    if numel(p)~=1||any(strcmp({mc.MethodList.Name},'subsref'))||~ischar(p.GetAccess)|| ...
            ~strcmp(p.GetAccess,'public')||p.Dependent||p.GetObservable||~isempty(p.GetMethod)
        error('MESFocus:Stored','Unverified stored focus property.');
    end
    v=obj.(key);
end
