% Mandatory: Do not modify ANY existing MES program, code, or installation file.
% 1.2.17 selected-slot Cell Map adapter; same absolute AO bounds, independent of the matched/current image extent.
% Runtime selected-pattern geometry load or MES's native Patterns import.
% The internal alignment flag is restored
% after verified readback. No scan, focus or illumination commands.
load_matched_pattern(mesRoiRequestFile);

function load_matched_pattern(path)
    q = jsondecode(fileread(path));
    folder = fileparts(path);
    reply = struct('id',q.id,'ok',false,'attempted',false,'uncertain',false,'error','', ...
        'stagePoseVerifiedAtLoad',false);
    try
        if ~any(strcmp(q.action,{'load','validate','reconcile','inspect'}))
            error('MatchedROI:Action','Unsupported ROI request.');
        end
        request = q;
        q = request.parameters;
        q.id = request.id;
        q.createdAt = request.createdAt;
        if isfile(fullfile(folder,'consumed.json'))
            error('MatchedROI:Replay','This request was already consumed.');
        end
        write_once(fullfile(folder,'consumed.json'),struct('id',q.id));
        nowUnix = posixtime(datetime('now','TimeZone','UTC'));
        if abs(nowUnix-q.createdAt) > 20
            error('MatchedROI:Expired','The load request expired.');
        end
        if ~Singleton.exists('Task_SM') || ~Singleton.exists('DefaultAO')
            error('MatchedROI:NoMES','Require the existing MES session.');
        end
        sm = Singleton.getInstance('Task_SM'); ao = Singleton.getInstance('DefaultAO');
        task = plain(ao,'specialScanTask'); library = plain(ao,'scanPatterns');
        protocol = plain(library,'protocol');
        focus = mes_roi_focus_1137();
        if strcmp(request.action,'inspect')
            require_ready(sm,feature('getpid'));
            reply.collection=canonical(library.toStruct());
            reply.selectedSlot=plain(protocol,'mainPatternIndex');
            reply.matlabPid=feature('getpid');
            if reply.selectedSlot<2||reply.selectedSlot>16||reply.selectedSlot~=round(reply.selectedSlot)
                error('MatchedROI:Selection','Select a visible Pattern 2 through Pattern 16 in MES AO Special scan.');
            end
            reply.ok=true;
            write_once(fullfile(folder,'reply.json'),reply);return;
        end
        slot=q.slot;
        if ~isscalar(slot)||slot<2||slot>16||slot~=round(slot)
            error('MatchedROI:Selection','Destination must be Pattern 2 through Pattern 16.');
        end
        if ~strcmp(request.action,'reconcile')&&plain(protocol,'mainPatternIndex')~=slot
            error('MatchedROI:Selection','The current pattern changed. Review Export to MES again.');
        end
        require_ready(sm, q.match.finalFocus.matlabPid);
        before = canonical(library.toStruct());
        beforeProtocol = canonical(protocol.toStruct());
        current = pattern_at(before,slot);
        alignmentEnabled = plain(task,'alignToSpaceViewportEnabled');
        if strcmp(request.action,'reconcile')
            write_once(fullfile(folder,'live_readback.json'),struct('collection',before, ...
                'protocol',beforeProtocol,'focus',focus,'alignmentEnabled',alignmentEnabled));
            if ~isequaln(beforeProtocol,q.beforeProtocol)
                error('MatchedROI:Reconcile','The live protocol differs from the previous load audit.');
            end
            if isequaln(before,q.writtenLibrary)
                reply.state = 'previous_write_verified';
            elseif isequaln(before,q.beforeLibrary) && alignmentEnabled == q.beforeAlignment
                reply.state = 'baseline_verified';
            elseif only_geometry_differs(before,q.writtenLibrary,slot)
                reply.state = 'previous_profile_verified_geometry_edited';
            else
                error('MatchedROI:Reconcile','The live pattern library differs from both saved states.');
            end
            reply.alignmentEnabled = alignmentEnabled;
            reply.alignmentChangedFromBaseline = alignmentEnabled ~= q.beforeAlignment;
            reply.protocolVerified = true;
            reply.ok = true;
            write_once(fullfile(folder,'reply.json'),reply);
            return
        end
        source = q.source;
        target = q.target;
        if ~isequal(size(q.match.matrix),[4 4]) || ...
                ~isequal(q.match.matrix(1:3,1:3),eye(3)) || ...
                ~isequal(q.match.matrix(4,:),[0 0 0 1])
            error('MatchedROI:Transform','The verified ROI action supports translation only.');
        end
        if target.scanMode ~= source.scanMode
            error('MatchedROI:Profile','The translated pattern must preserve the recorded scan mode.');
        end
        viewport = read_viewport(ao);
        matched = q.match.evidence.currentViewport;
        matchedQuat = matched.rotationQuaternion(:);
        origin = matched.translationUm(:);
        rotation = quat_matrix(matchedQuat([2 3 4 1]));
        width = matched.widthUm;
        height = matched.heightUm;
        if numel(origin)~=3 || ~all(isfinite([origin; width; height])) || min(width,height)<=0
            error('MatchedROI:Viewport','Invalid boundary in the verified matched image.');
        end
        replaceProfile = target.scanMode ~= current.scanMode || current.keepSampleNumberPerCycle;
        if target.scanMode == 3
            field = 'centerPoints';
            to = {target.(field)};
            half = target.edgeSize/2;
            if ~isfinite(half) || half <= 0, error('MatchedROI:Profile','Invalid Chessboard edge size.'); end
            footprint = quat_matrix(target.rotation)*[-half half half -half; -half -half half half; 0 0 0 0];
            corners = cell(1,size(to{1},2));
            for k = 1:numel(corners), corners{k} = to{1}(:,k)+footprint; end
            replaceProfile = replaceProfile || current.edgeSize ~= target.edgeSize || ...
                norm(quat_matrix(current.rotation)-quat_matrix(target.rotation),'fro') > 1e-6;
        elseif target.scanMode == 5
            field = 'guideLine';
            to = guide_cells(target.(field));
            corners = to;
        else
            error('MatchedROI:Mode','Only fixed-pixel Chessboard and Line sources are supported.');
        end
        profile = orderfields(rmfield(source,field));
        if ~isequal(profile,orderfields(rmfield(target,field)))
            error('MatchedROI:Profile','The translated pattern differs from the recorded sampling or orientation.');
        end
        original = {source.(field)};
        if target.scanMode == 5, original = guide_cells(source.(field)); end
        delta = q.match.matrix(1:3,4);
        require_translation(original,to,delta);
        replaceProfile = replaceProfile || ~isfield(current,field);
        if ~replaceProfile
            replaceProfile = ~isequaln(orderfields(rmfield(current,field)),orderfields(rmfield(target,field)));
        end
        effective = current;
        if replaceProfile
            if source.keepSampleNumberPerCycle
                error('MatchedROI:Profile','Native Patterns import requires recorded fixed pixel sizes for this scan.');
            end
            effective = target;
        end
        if target.scanMode == 3
            sampling = [effective.pixelSizeX effective.pixelSizeY];
            margin = 2*max(sampling);
        else
            sampling = [effective.pixelSize effective.driftLength];
            margin = effective.driftLength + 2*effective.pixelSize;
        end
        if any(~isfinite(sampling) | sampling <= 0)
            error('MatchedROI:Profile','Invalid scan sampling parameters.');
        end
        points = cat(2,corners{:});
        local = rotation'*(points-origin);
        envelope=mes_roi_ao_envelope_1137(points,focus.objectiveUm);
        mes_roi_check_bounds_1137(points,margin,envelope);
        reply.scanEnvelope=envelope;
        reply.outsideMatchedImage=any(local(1,:)<margin | local(1,:)>width-margin | local(2,:)<margin | local(2,:)>height-margin);
        if replaceProfile
            [~, expected, detached] = prepare_native_pattern_1217(before,target,slot);
            write_once(fullfile(folder,'prepared_replacement.json'),expected);
        end
        sameOrientation = norm(quat_matrix(effective.rotation)-viewport.rotation,'fro') <= 1e-6;
        pauseAlignment = alignmentEnabled && (replaceProfile || ~sameOrientation);
        write_once(fullfile(folder,'before.json'),struct('collection',before,'protocol',beforeProtocol, ...
            'focus',focus,'alignmentEnabled',alignmentEnabled,'sameOrientation',sameOrientation));
        reply.alignmentEnabled = alignmentEnabled;
        reply.sameOrientation = sameOrientation;
        reply.importedRecordedProfile = replaceProfile;
        reply.focusChangedSinceMatch = abs(focus.objectiveUm-q.match.finalFocus.objectiveUm)>.051 || ...
            abs(focus.fastZUm-q.match.finalFocus.fastZUm)>.051;
        if strcmp(request.action,'validate')
            if ~isequaln(canonical(library.toStruct()),before)|| ...
                    ~isequaln(canonical(protocol.toStruct()),beforeProtocol)|| ...
                    ~isequal(mes_roi_focus_1137(),focus)||~isequal(read_viewport(ao),viewport)|| ...
                    plain(task,'alignToSpaceViewportEnabled')~=alignmentEnabled
                error('MatchedROI:Readback','MES configuration changed during validation; no live write was sent.');
            end
            reply.ok = true;
            reply.writeEligible = true;
            reply.nativeStateUnchanged = true;
            reply.destinationProfile = rmfield(effective,field);
            write_once(fullfile(folder,'reply.json'),reply);
            return
        end
        reply.attempted = true;
        reply.uncertain = true;
        if pauseAlignment
            task.disableAlignToSpaceViewport();
            if plain(task,'alignToSpaceViewportEnabled') || ...
                    ~isequal(canonical(library.toStruct()),before) || ...
                    ~isequal(canonical(protocol.toStruct()),beforeProtocol) || ~isequal(mes_roi_focus_1137(),focus) || ...
                    ~isequal(read_viewport(ao),viewport)
                error('MatchedROI:Readback','Suspending viewport alignment changed other MES state.');
            end
        end
        if replaceProfile
            task.loadPatterns(detached);
        elseif current.scanMode == 3
            task.setPatternCenterPoints(slot,to{1});
        else
            task.setPatternGuideLine(slot,to);
        end
        currentLibrary = plain(ao,'scanPatterns');
        written = canonical(currentLibrary.toStruct());
        currentProtocol = plain(currentLibrary,'protocol');
        writtenProtocol = canonical(currentProtocol.toStruct());
        write_once(fullfile(folder,'written_library.json'),written);
        write_once(fullfile(folder,'written_protocol.json'),writtenProtocol);
        after = written;
        actual = pattern_at(written,slot);
        actualGeometry = {actual.(field)};
        if target.scanMode == 5, actualGeometry = guide_cells(actual.(field)); end
        require_translation(to,actualGeometry,zeros(3,1));
        if replaceProfile
            expectedLibrary = expected;
        elseif iscell(after.patterns)
            expectedLibrary = before;
            after.patterns{slot}.(field) = current.(field);
        else
            expectedLibrary = before;
            after.patterns(slot).(field) = current.(field);
        end
        if ~isequaln(after,expectedLibrary) || ~isequal(writtenProtocol,beforeProtocol)
            error('MatchedROI:Readback','Sampling, another pattern, or the protocol changed. Review the audit before another write.');
        end
        final = mes_roi_focus_1137();
        require_ready(sm, q.match.finalFocus.matlabPid);
        if ~isequal(final,focus), error('MatchedROI:Focus','Focus changed during loading.'); end
        if pauseAlignment
            if plain(task,'alignToSpaceViewportEnabled')
                error('MatchedROI:Readback','Viewport alignment changed during the geometry write.');
            end
            task.enableAlignToSpaceViewport();
            finalLibrary = plain(ao,'scanPatterns');
            finalProtocol = plain(finalLibrary,'protocol');
            if ~isequal(canonical(finalLibrary.toStruct()),written) || ...
                    ~isequal(canonical(finalProtocol.toStruct()),beforeProtocol) || ~isequal(mes_roi_focus_1137(),focus)
                error('MatchedROI:Readback','Restoring viewport alignment changed other MES state.');
            end
            require_ready(sm, q.match.finalFocus.matlabPid);
        end
        if ~isequal(plain(task,'alignToSpaceViewportEnabled'),alignmentEnabled) || ...
                ~isequal(read_viewport(ao),viewport)
            error('MatchedROI:Readback','Viewport or its alignment setting changed during loading.');
        end
        reply.alignmentTemporarilySuspended = pauseAlignment;
        reply.samplingPreserved = ~replaceProfile;
        reply.libraryVerified = true;
        reply.ok = true; reply.uncertain = false;
        reply.pattern = actual; reply.visiblePattern = slot; reply.keptLoaded = true;
    catch err
        reply.error = [err.identifier ': ' err.message];
    end
    write_once(fullfile(folder,'reply.json'),reply);
end

function v = read_viewport(ao)
    view = plain(plain(ao,'rasterScanTask'),'viewport');
    geom = plain(view,'geomTrans');
    origin = plain(geom,'m_transl');
    q = plain(plain(geom,'m_rot'),'e');
    v = struct('origin',origin(:),'rotation',quat_matrix(q([2 3 4 1])), ...
               'width',plain(view,'width'),'height',plain(view,'height'));
end

function require_ready(sm, matlabPid)
    mode = mes_match_mode();
    if feature('getpid') ~= matlabPid || ...
            ~isequal(plain(sm,'state'),TaskStates.Stopped) || ~mode.ao2pConfirmed
        error('MatchedROI:Readiness','Require the matched MES session stopped in AO 2P.');
    end
    figs = findall(groot,'Type','figure');
    for k = 1:numel(figs)
        if strcmp(get(figs(k),'WindowStyle'),'modal')
            error('MatchedROI:Dialog','Resolve the MES dialog before loading.');
        end
    end
end

function require_translation(from,to,delta)
    if isempty(from) || numel(from) ~= numel(to) || any(~isfinite(delta))
        error('MatchedROI:Geometry','ROI count or translation differs.');
    end
    for k = 1:numel(from)
        a = from{k}; b = to{k};
        if isempty(a) || size(a,1) ~= 3 || ~isequal(size(a),size(b)) || ...
                any(~isfinite(a(:))) || any(~isfinite(b(:))) || max(abs(b-a-delta),[],'all') > 1e-6
            error('MatchedROI:Geometry','Require the same ROI layout with a single XYZ translation.');
        end
    end
end

function guides = guide_cells(value)
    if iscell(value)
        guides = reshape(value,1,[]);
    elseif isnumeric(value) && ismatrix(value) && size(value,1)==3
        guides = {value};
    elseif isnumeric(value) && ndims(value)==3 && size(value,2)==3
        guides = cell(1,size(value,1));
        for k = 1:numel(guides), guides{k} = squeeze(value(k,:,:)); end
    else
        error('MatchedROI:Guides','Unknown native guide geometry.');
    end
    if any(cellfun(@(g) size(g,2)<2,guides)), error('MatchedROI:Guides','Incomplete line guide.'); end
end

function p = pattern_at(collection,slot)
    if numel(collection.patterns) ~= 16
        error('MatchedROI:Library','Unexpected pattern library layout.');
    end
    if iscell(collection.patterns), p = collection.patterns{slot}; else, p = collection.patterns(slot); end
end

function verified = only_geometry_differs(live, written,slot)
    current = pattern_at(live,slot);
    previous = pattern_at(written,slot);
    verified = false;
    if current.scanMode ~= previous.scanMode, return; end
    if current.scanMode == 5
        field = 'guideLine';
        geometry = guide_cells(current.(field));
    elseif current.scanMode == 3
        field = 'centerPoints';
        geometry = {current.(field)};
    else
        return
    end
    if isempty(geometry) || any(cellfun(@(p)isempty(p) || size(p,1)~=3 || any(~isfinite(p(:))),geometry))
        return
    end
    if iscell(live.patterns)
        live.patterns{slot}.(field) = previous.(field);
    else
        live.patterns(slot).(field) = previous.(field);
    end
    verified = isequaln(live,written);
end

function r = quat_matrix(q)
    if numel(q)~=4 || any(~isfinite(q)) || abs(norm(q)-1)>1e-6
        error('MatchedROI:Rotation','Invalid viewport or pattern orientation.');
    end
    x=q(1); y=q(2); z=q(3); w=q(4);
    r=[1-2*(y*y+z*z), 2*(x*y-z*w), 2*(x*z+y*w); ...
       2*(x*y+z*w), 1-2*(x*x+z*z), 2*(y*z-x*w); ...
       2*(x*z-y*w), 2*(y*z+x*w), 1-2*(x*x+y*y)];
end

function v = plain(o,key)
    mc=metaclass(o); p=mc.PropertyList(strcmp({mc.PropertyList.Name},key));
    if isempty(p) || any(strcmp({mc.MethodList.Name},'subsref')) || ~ischar(p.GetAccess) || ...
            ~strcmp(p.GetAccess,'public') || p.Dependent || p.GetObservable || ~isempty(p.GetMethod)
        error('MatchedROI:Property','Unverified native field.');
    end
    v=o.(key);
end

function v = canonical(v), v=jsondecode(jsonencode(v)); end

function write_once(path,v)
    if isfile(path), error('MatchedROI:Audit','Audit already exists.'); end
    fid=fopen(path,'w','n','UTF-8');
    if fid<0, error('MatchedROI:Audit','Cannot write audit.'); end
    cleanup=onCleanup(@()fclose(fid));
    fprintf(fid,'%s',jsonencode(v));
end
