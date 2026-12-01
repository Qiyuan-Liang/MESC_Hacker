"""Read-only MESc FemtoAPI client, separate from microscope control.

Mandatory: Do not modify ANY existing MES program, code, or installation file.
No acquisition, motion, illumination, metadata writes, saving or file opening.
Uses Femtonics' documented /websocket text endpoint. Binary blob commands are
not supported by that endpoint; use bounded JSON slab reads instead.
"""

import argparse
import hashlib
import json
import math
import re
import sys
import uuid
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parent
WHEEL = PROJECT_ROOT / ".project_deps" / "websocket_client-1.9.0-py3-none-any.whl"
ENDPOINT = "ws://127.0.0.1:8888/websocket"
ALLOWED = {
    "getFileList", "getCurrentSession", "getSessionMetadata", "getChildTree",
    "getUnitMetadata", "getUnitMetadataJson", "getFileMetadata",
    "readRawChannelDataJSON", "readChannelDataJSON",
}
ITEMS = {"BaseUnitMetadata", "ReferenceViewport", "ChannelInfo", "AoSettings",
         "AxisControl", "Device", "FullFrameParams", "BreakView", "CoordinateMap"}


def normalize_handle(handle, length=None):
    if isinstance(handle, (list, tuple)):
        if any(type(n) is not int or n < 0 for n in handle):
            raise ValueError("Handle components must be nonnegative integers")
        handle = ",".join(str(n) for n in handle)
    if not isinstance(handle, str) or not re.fullmatch(r"[0-9]+(?:,[0-9]+){0,3}", handle):
        raise ValueError("Invalid MESc handle")
    if length is not None and len(handle.split(",")) != length:
        raise ValueError(f"Require a {length}-component MESc handle")
    return handle


def decode_reply(raw, allow_session_handle=False):
    if not isinstance(raw, str) or len(raw) > 64 * 1024 * 1024:
        raise ValueError("Unexpected binary or oversized text reply")
    if allow_session_handle and re.fullmatch(r"[0-9]+,[0-9]+", raw.strip()):
        return normalize_handle(raw.strip(), 2)
    if not raw.strip():
        raise ValueError("MESc returned an empty text reply; data/item not established")
    result = json.loads(raw)
    # Some server commands return JSON as a JavaScript string value.
    for _ in range(2):
        if not isinstance(result, str):
            break
        try:
            result = json.loads(result)
        except ValueError:
            break
    return result


class ReadOnlyFemtoAPI:
    def __init__(self, transport=None):
        self.ws = transport
        self.audit = []

    def connect(self):
        if self.ws is not None:
            raise ValueError("Connection already exists")
        if not WHEEL.is_file():
            raise RuntimeError(f"Project-local dependency missing: {WHEEL}")
        # Pure Python wheel import; no global Python/MATLAB/MES installation.
        if str(WHEEL) not in sys.path:
            sys.path.insert(0, str(WHEEL))
        from websocket import create_connection
        self.ws = create_connection(ENDPOINT, timeout=10,
                                    http_no_proxy=["127.0.0.1", "localhost", "::1"])
        return self

    def close(self):
        if self.ws is not None:
            self.ws.close()
            self.ws = None

    def query(self, method, *args):
        if method not in ALLOWED:
            raise ValueError("Only explicitly allowlisted read-only calls are permitted")
        if self.ws is None:
            raise RuntimeError("Not connected")
        if not all(isinstance(arg, str) for arg in args):
            raise ValueError("Query arguments must be validated strings")
        if method in {"readRawChannelDataJSON", "readChannelDataJSON"}:
            if len(args) != 3:
                raise ValueError("A pixel read requires channel handle, origin and counts")
            normalize_handle(args[0], 4)
            if not all(re.fullmatch(r"[0-9]+(?:,[0-9]+){2,3}", arg) for arg in args[1:]):
                raise ValueError("Slab dimensions must be 3D/4D nonnegative integers")
            origin = [int(n) for n in args[1].split(",")]
            counts = [int(n) for n in args[2].split(",")]
            if len(origin) != len(counts) or min(counts) < 1 or math.prod(counts) > 1_000_000:
                raise ValueError("Read slabs must have matching rank and <=1000000 samples")
        command = "FemtoAPIFile." + method + "(" + ",".join(json.dumps(arg) for arg in args) + ")"
        record = {"command": command, "responseReceived": False}
        self.audit.append(record)
        self.ws.send(command)
        raw = self.ws.recv()
        record["responseReceived"] = True
        if isinstance(raw, str) and len(raw) > 65536:
            record["replyCharacters"] = len(raw)
            record["replySha256"] = hashlib.sha256(raw.encode("utf-8")).hexdigest()
        else:
            record["rawReply"] = raw if isinstance(raw, str) else "UNEXPECTED_BINARY"
        return decode_reply(raw, allow_session_handle=method == "getCurrentSession")

    def unit_metadata(self, unit, item):
        if item not in ITEMS:
            raise ValueError("Unsupported metadata item")
        return self.query("getUnitMetadata", normalize_handle(unit, 3), item)

    def inventory(self):
        """List open files and units; never open, close or modify a MESc file."""
        files = self.query("getFileList")
        result = []
        for file_id in files:
            info = self.query("getFileMetadata", normalize_handle(str(file_id), 1))
            units = []
            for session in info.get("sessionHandles", []):
                session_info = self.query("getSessionMetadata", normalize_handle(session, 2))
                for handle in session_info.get("unitHandles", []):
                    unit = normalize_handle(handle, 3)
                    units.append({"handle": unit, "base": self.unit_metadata(unit, "BaseUnitMetadata")})
            result.append({"metadata": info, "units": units})
        return result


def validate_recording(base):
    """Bound an inactive 2D/3D image download; never infer task stop reason."""
    if not isinstance(base, dict) or base.get("isBeingRecorded") is not False:
        raise ValueError("Only an explicitly inactive recording can be exported")
    dimensions = base.get("logicalDimSizes")
    if (not isinstance(dimensions, list) or len(dimensions) not in (2, 3)
            or any(type(n) is not int or n < 1 for n in dimensions)):
        raise ValueError("Require established positive integer 2D/3D image dimensions")
    x, y = dimensions[:2]
    z = dimensions[2] if len(dimensions) == 3 else 1
    if x * y > 1_000_000 or x * y * z > 100_000_000:
        raise ValueError("Recording exceeds this reader's bounded export size")
    if not isinstance(base.get("uuid"), str) or not base["uuid"]:
        raise ValueError("Unit UUID is required to pin identity")
    return x, y, z


def download_recording(api, unit, progress=None):
    """Copy an explicitly selected inactive unit into a fresh project folder.

    Output arrays are raw (Z,Y,X). Simple WebSocket JSON uses X-fastest order;
    overlap checks verify the reshape against direct row/column slab queries.
    This does not save or change the source .mesc file.
    """
    import numpy as np

    unit = normalize_handle(unit, 3)
    base = api.unit_metadata(unit, "BaseUnitMetadata")
    x, y, z = validate_recording(base)
    channels = api.unit_metadata(unit, "ChannelInfo")
    viewport = api.unit_metadata(unit, "ReferenceViewport")
    metadata = {"BaseUnitMetadata": base, "ChannelInfo": channels, "ReferenceViewport": viewport}
    descriptors = channels.get("channels", [])
    if not descriptors or len(descriptors) > 16:
        raise ValueError("Require a bounded, nonempty channel list")
    indices = [channel.get("channelIdx") for channel in descriptors]
    if (any(type(n) is not int or n < 0 for n in indices) or len(set(indices)) != len(indices)):
        raise ValueError("Channel identities are invalid or ambiguous")
    dtypes = {"uint16": np.dtype("uint16"), "double": np.dtype("float64")}
    if any(channel.get("dataType") not in dtypes for channel in descriptors):
        raise ValueError("Unsupported raw channel type; no guessed conversion")
    directory = PROJECT_ROOT / "runtime" / ("mesc_export_" + uuid.uuid4().hex)
    directory.mkdir(parents=True, exist_ok=False)
    manifest = {"sourceUnit": unit, "sourceUnitUuid": base["uuid"], "readOnly": True,
                "hardwareCommandsSent": False, "arrayAxisOrder": "ZYX", "metadata": metadata,
                "channels": [], "status": "incomplete", "taskTerminalReasonVerified": False,
                "sourceMescSavedByThisReader": False, "absoluteDeviceZPositionsVerified": False}
    try:
        done = 0
        for channel in descriptors:
            idx = channel["channelIdx"]
            dtype = dtypes[channel["dataType"]]
            volume = np.empty((z, y, x), dtype=dtype)
            handle = unit + "," + str(idx)
            for plane in range(z):
                raw = api.query("readRawChannelDataJSON", handle, f"0,0,{plane}", f"{x},{y},1")
                values = np.asarray(raw)
                if values.ndim != 1 or values.size != x * y or values.dtype.kind not in "iuf":
                    raise ValueError("Pixel reply count/type differs from the requested plane")
                if not np.isfinite(values).all():
                    raise ValueError("Nonfinite pixel data")
                if dtype == np.dtype("uint16") and (values.min() < 0 or values.max() > 65535
                                                       or not np.equal(values, np.floor(values)).all()):
                    raise ValueError("Raw values do not fit uint16; refusing silent truncation")
                volume[plane] = values.reshape(y, x).astype(dtype, copy=False)
                done += 1
                if progress:
                    progress(done, z * len(descriptors))
            # Independently check X/Y order against narrow slabs, on a nonzero
            # row/column if available. Flat mock/noise data still cannot prove
            # anatomical axis signs; preserve the viewport for calibration.
            row = min(1, y-1)
            col = min(1, x-1)
            width = min(11, x)
            height = min(13, y)
            row_data = api.query("readRawChannelDataJSON", handle, f"0,{row},0", f"{width},1,1")
            col_data = api.query("readRawChannelDataJSON", handle, f"{col},0,0", f"1,{height},1")
            if (not np.array_equal(volume[0, row, :width], np.asarray(row_data))
                    or not np.array_equal(volume[0, :height, col], np.asarray(col_data))):
                raise ValueError("Row/column slab comparison failed; X/Y layout is not established")
            filename = f"channel_{idx}.npy"
            with (directory / filename).open("xb") as stream:
                np.save(stream, volume, allow_pickle=False)
            reloaded = np.load(directory / filename, allow_pickle=False)
            if not np.array_equal(reloaded, volume):
                raise ValueError("Export reload verification failed")
            manifest["channels"].append({"index": idx, "name": channel.get("name", str(idx)),
                "file": filename, "dtype": str(dtype), "shapeZYX": list(volume.shape),
                "minRaw": float(volume.min()), "maxRaw": float(volume.max()),
                "sha256": hashlib.sha256((directory / filename).read_bytes()).hexdigest(),
                "rowColumnSlabsMatch": True, "reloadedArrayMatches": True})
        after = api.unit_metadata(unit, "BaseUnitMetadata")
        if (after.get("uuid") != base["uuid"] or after.get("isBeingRecorded") is not False
                or after.get("logicalDimSizes") != base["logicalDimSizes"]):
            raise ValueError("Source unit identity/dimensions/recording state changed during export")
        manifest["status"] = "export_verified"
    except Exception as failure:
        manifest["error"] = str(failure)
        raise
    finally:
        with (directory / "manifest.json").open("x", encoding="utf-8") as stream:
            json.dump(manifest, stream, indent=2, allow_nan=False)
        with (directory / "api_audit.json").open("x", encoding="utf-8") as stream:
            json.dump(api.audit, stream, indent=2, allow_nan=False)
    return directory, manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--unit", help="Explicit file,session,unit handle for metadata only")
    parser.add_argument("--download", action="store_true", help="Export the explicit inactive --unit into this project")
    args = parser.parse_args()
    if args.download and not args.unit:
        parser.error("--download requires an explicit --unit; no implicit latest-unit selection")
    api = ReadOnlyFemtoAPI()
    result = {"endpoint": ENDPOINT, "readOnly": True, "hardwareCommandsSent": False}
    directory = PROJECT_ROOT / "runtime" / ("femtoapi_read_" + uuid.uuid4().hex)
    directory.mkdir(parents=True, exist_ok=False)
    status = 0
    try:
        api.connect()
        result["files"] = api.query("getFileList")
        result["currentSession"] = api.query("getCurrentSession")
        session = normalize_handle(result["currentSession"], 2)
        result["sessionMetadata"] = api.query("getSessionMetadata", session)
        result["fileMetadata"] = {str(handle): api.query("getFileMetadata", normalize_handle(str(handle), 1))
                                  for handle in result["files"]}
        if args.unit:
            unit = normalize_handle(args.unit, 3)
            result["unit"] = unit
            result["metadata"] = {item: api.unit_metadata(unit, item)
                                  for item in ("BaseUnitMetadata", "ChannelInfo", "ReferenceViewport")}
            if args.download:
                export_path, manifest = download_recording(api, unit,
                    progress=lambda done, total: print(f"Reading planes: {done}/{total}", flush=True)
                    if done % 7 == 0 or done == total else None)
                result["exportDirectory"] = str(export_path)
                result["exportStatus"] = manifest["status"]
    except Exception as failure:
        result["error"] = str(failure)
        status = 1
    finally:
        api.close()
        result["audit"] = api.audit
        path = directory / "result.json"
        with path.open("x", encoding="utf-8") as stream:
            json.dump(result, stream, indent=2, allow_nan=False)
    print(json.dumps({k: v for k, v in result.items() if k != "audit"}, indent=2))
    print("Report:", path)
    return status


if __name__ == "__main__":
    raise SystemExit(main())
