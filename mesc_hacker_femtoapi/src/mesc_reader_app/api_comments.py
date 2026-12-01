"""Narrow MESc-owned comment updates, separate from the read-only reader.

Mandatory: Do not modify ANY existing MES program, code, or installation file.
Never opens a native .mesc path or takes an OS/HDF5 file lock. Refuses a target
file containing any recording in progress. No retries, rollback, data writes,
acquisition/device commands or source save calls are available here.
"""
from copy import deepcopy
import json
import uuid

from .femtoapi_transport import decode_reply, normalize_handle


class CommentConflict(ValueError):
    pass


def preflight(repository, unit, expected_comment):
    api = repository.api
    if not repository.connected or api is None:
        raise ConnectionError("Connect FemtoAPI before saving an API comment")
    handle = normalize_handle(unit.api_handle, 3)
    holder = repository.sources.get(unit.source_file)
    if holder is None:
        raise CommentConflict("This file is no longer in the connected API catalog")
    info = api.query("getFileMetadata", handle.split(",")[0])
    if info.get("uuid") != holder.file_info.get("uuid"):
        raise CommentConflict("File identity changed; no comment was written")
    # Check the whole target file, not just the selected completed trial.
    sessions = info.get("sessionHandles")
    if not isinstance(sessions, list) or not sessions:
        raise CommentConflict("Cannot establish the target file's recording state")
    found = False
    for session in sessions:
        data = api.query("getSessionMetadata", normalize_handle(session, 2))
        for candidate in data.get("unitHandles", []):
            candidate = normalize_handle(candidate, 3)
            state = api.unit_metadata(candidate, "BaseUnitMetadata")
            if state.get("isBeingRecorded") is not False:
                raise CommentConflict("Wait until recording has stopped in this MESc file before saving comments")
            found |= candidate == handle
    if not found:
        raise CommentConflict("Target recording is no longer in this file")
    base = api.unit_metadata(handle, "BaseUnitMetadata")
    if (not isinstance(unit.api_unit_uuid, str) or not unit.api_unit_uuid
            or base.get("uuid") != unit.api_unit_uuid or base.get("isBeingRecorded") is not False):
        raise CommentConflict("Recording identity/state changed; no comment was written")
    if not isinstance(base.get("comment"), str):
        raise CommentConflict("Comment field is not established")
    return api, handle, base


def send_comment_payload(api, handle, before, after):
    """Only an unchanged BaseUnitMetadata object with its comment replaced."""
    normalize_handle(handle, 3)
    if (set(before) != set(after) or before.get("isBeingRecorded") is not False
            or after.get("isBeingRecorded") is not False
            or before.get("uuid") != after.get("uuid")):
        raise ValueError("Invalid comment-only update")
    if any(before[key] != after[key] for key in before if key != "comment"):
        raise ValueError("A comment update must not change any other metadata field")
    if not isinstance(after.get("comment"), str) or "\x00" in after["comment"] or len(after["comment"]) > 8192:
        raise ValueError("Comment must be text without NUL, at most 8192 characters")
    payload = json.dumps(after, ensure_ascii=True, allow_nan=False)
    command = "FemtoAPIFile.setUnitMetadata(" + ",".join(json.dumps(arg) for arg in
        (handle, "BaseUnitMetadata", payload)) + ")"
    record = {"command": command, "scope": "comment_only", "responseReceived": False}
    api.audit.append(record)
    api.ws.send(command)
    raw = api.ws.recv()
    record.update(responseReceived=True, rawReply=raw)
    if decode_reply(raw) is not True:
        raise RuntimeError("MESc did not acknowledge the comment update; no retry was sent")


def save_api_comment(repository, unit, expected_comment, new_comment, *, unchanged_probe=False):
    """Guard, dispatch once, then verify. A probe resends identical metadata.

    unchanged_probe is for the supervised compatibility test only; it cannot
    change a comment. It is never called by connection or preview operations.
    """
    if not isinstance(new_comment, str) or "\x00" in new_comment or len(new_comment) > 8192:
        raise ValueError("Invalid comment text")
    with repository.lock:
        api, handle, before = preflight(repository, unit, expected_comment)
        if unchanged_probe and new_comment != before["comment"]:
            raise ValueError("The compatibility probe may not change comment text")
        if before["comment"] == new_comment and not unchanged_probe:
            return {"handle": handle, "comment": new_comment, "outcome": "already_present", "verified": True}
        if before["comment"] != expected_comment:
            raise CommentConflict("Comment changed in MESc/another client. Refresh and review it before saving")
        after = deepcopy(before)
        after["comment"] = new_comment
        # Validate serializability before publishing intent or sending a write.
        json.dumps(after, allow_nan=False)
        audit = {"scope": "comment_only", "handle": handle, "unitUuid": unit.api_unit_uuid,
                 "before": before, "requestedComment": new_comment, "status": "prepared",
                 "unchangedProbe": unchanged_probe, "sourceMescSavedByClient": False}
        path = repository.root / ("comment_attempt_" + uuid.uuid4().hex + ".json")
        with path.open("x", encoding="utf-8") as stream:
            json.dump(audit, stream, indent=2)
        try:
            send_comment_payload(api, handle, before, after)
            actual = api.unit_metadata(handle, "BaseUnitMetadata")
            if actual != after:
                raise RuntimeError("Comment/non-comment readback differs from the requested metadata. Stop and inspect; no rollback or retry sent")
            audit.update(status="verified", after=actual)
            result = {"handle": handle, "comment": new_comment, "outcome": "saved", "verified": True}
            # Cached pixels stay immutable. Readers override only their comment
            # field in memory, just like the original offline comment workflow.
            cached = repository.cache.get((unit.api_handle, unit.api_unit_uuid))
            if cached is not None:
                cached.comment = new_comment
            return result
        except Exception as failure:
            audit.update(status="unconfirmed_no_retry", error=str(failure))
            repository.disconnect()  # Discard a possibly desynchronized reply stream.
            raise
        finally:
            with path.with_name(path.stem + "_result.json").open("x", encoding="utf-8") as stream:
                json.dump(audit, stream, indent=2)
