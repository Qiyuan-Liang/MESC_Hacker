function [pattern, expected, detached] = prepare_native_pattern_1217(before, target, slot)
% Mandatory: Do not modify ANY existing MES program, code, or installation file.
% Round-trip a pattern replacement in an isolated scan-pattern library.
    parts = before.patterns;
    if ~iscell(parts), parts = num2cell(parts); end
    if numel(parts) ~= 16 || ~isscalar(slot) || slot<2 || slot>16 || slot~=round(slot)
        error('MatchedROI:Library','Unexpected scan pattern library or destination.');
    end
    parts{slot} = target;
    candidate = before;
    candidate.patterns = parts;
    rawBefore = ScanPatternCollection.jsonStructToCollectionStruct(before);
    rawCandidate = ScanPatternCollection.jsonStructToCollectionStruct(candidate);
    detached = ScanPatternCollection(rawBefore.patterns);
    if ~isequaln(canonical(detached.toStruct()), canonical(before))
        error('MatchedROI:NativePrepare','The detached baseline did not round-trip exactly.');
    end
    pattern = rawCandidate.patterns(slot);
    detached.setScanPattern(slot, pattern);
    expected = canonical(detached.toStruct());
    if ~isequaln(expected, canonical(candidate))
        error('MatchedROI:NativePrepare','Detached replacement changed the target profile or other library entries.');
    end
end

function value = canonical(value)
    value = jsondecode(jsonencode(value));
end
