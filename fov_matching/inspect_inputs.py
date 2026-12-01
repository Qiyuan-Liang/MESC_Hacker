"""Mandatory: Do not modify ANY existing MES program, code, or installation file.
Read-only FemtoAPI metadata inspection for the user's explicit registration pair.
No microscope connection, file opens/saves, metadata writes or acquisition calls.
"""
from pathlib import Path
import sys
import json
import uuid

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from femtoapi_reader import ReadOnlyFemtoAPI

api = ReadOnlyFemtoAPI().connect()
directory = ROOT / "fov_matching" / "runtime" / ("inputs_" + uuid.uuid4().hex)
directory.mkdir(parents=True)
report = dict(files=[], units={}, readOnly=True, hardwareCommandsSent=False)
try:
    for file_id in api.query("getFileList"):
        report["files"].append(api.query("getFileMetadata", str(file_id)))
    matches=[f for f in report["files"] if str(f.get("path", "")).replace("\\", "/").split("/")[-1].lower()=="20261111_b39_mz_day7.mesc"]
    if len(matches)!=1:
        raise ValueError("Expected exactly one open 20261111_B39_MZ_Day7.mesc; open files: " + str([f.get("path") for f in report["files"]]))
    report["file"]=matches[0]
    file_id=str(report["file"]["handle"][0])
    for unit in (file_id+",0,0", file_id+",0,3", file_id+",1,2"):
        record = {}
        for item in ("BaseUnitMetadata", "ReferenceViewport", "ChannelInfo", "BreakView", "FullFrameParams"):
            try:
                record[item] = api.unit_metadata(unit, item)
            except Exception as exc:
                record[item] = dict(unavailable=str(exc))
        try:
            record["allMetadata"] = api.query("getUnitMetadataJson", unit)
        except Exception as exc:
            record["allMetadata"] = dict(unavailable=str(exc))
        report["units"][unit] = record
except Exception as exc:
    report["error"]=str(exc)
finally:
    api.close()
    (directory / "metadata.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    (directory / "api_audit.json").write_text(json.dumps(api.audit, indent=2), encoding="utf-8")
print(directory / "metadata.json")
if "error" in report: print(report["error"])
for unit, record in report["units"].items():
    print(unit, json.dumps(record["BaseUnitMetadata"], indent=2))
    print("all metadata keys:", list(record.get("allMetadata", {})) if isinstance(record.get("allMetadata"), dict) else type(record.get("allMetadata")))
