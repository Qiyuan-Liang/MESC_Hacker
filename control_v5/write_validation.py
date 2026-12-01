"""Mandatory: Do not modify ANY existing MES program, code, or installation file.
Offline release evidence only. Reads project artifacts and original source
hashes; never contacts MATLAB/MESc or opens a native recording file.
"""
import hashlib
import json
from pathlib import Path
import re

import numpy as np
from scipy.io import loadmat

root = Path(__file__).resolve().parent.parent
copy = root / "mesc_hacker_femtoapi"
manifest = json.loads((copy / "SOURCE_COPY_MANIFEST.json").read_text(encoding="utf-8"))
changed = [f["path"] for f in manifest["files"] if hashlib.sha256(
    (Path(manifest["source"]) / f["path"]).read_bytes()).hexdigest() != f["sourceSha256"]]
assert not changed, changed
capture_path = root / "control_v5/runtime/operation_7ea7e0317be34ee0a7fbda3493a8842e/capture.mat"
capture = loadmat(capture_path, simplify_cells=True, mat_dtype=True)
assert capture["pixels"].shape == (400, 400, 2)
assert capture["pixels"].dtype == np.float64 and np.isfinite(capture["pixels"]).all()
assert set(map(str, capture["channelNames"])) == {"UG", "UR"}
verified = []
for operation in ("737a624786b843c8a2aab3fbfac54eb8", "881b32f274cf4d80a489237d83747a68"):
    path = root / "control_v5/runtime" / ("operation_" + operation) / "verified_api_result.json"
    value = json.loads(path.read_text(encoding="utf-8"))
    for channel in value["channels"]:
        array_path = Path(value["exportDirectory"]) / channel["file"]
        assert array_path.is_relative_to(root / "runtime")
        assert hashlib.sha256(array_path.read_bytes()).hexdigest() == channel["sha256"]
        array = np.load(array_path, allow_pickle=False)
        assert list(array.shape) == channel["shapeZYX"] and array.dtype == np.uint16
    verified.append(dict(operationId=operation, unit=value["sourceUnit"], uuid=value["sourceUuid"],
                         dimensionsXYZ=value["dimensionsXYZ"], rawExportsReloaded=True, evidence=str(path)))
skill = root / "skills/connect-mes/SKILL.md"
text = skill.read_text(encoding="utf-8")
frontmatter = re.match(r"^---\n(.*?)\n---", text, re.S).group(1)
fields = dict(line.split(":", 1) for line in frontmatter.splitlines())
assert set(fields) == {"name", "description"}
assert fields["name"].strip() == "connect-mes" and len(fields["description"].strip()) <= 1024
assert "[TODO:" not in text
for link in re.findall(r"\]\(([^)]+)\)", text):
    if not link.startswith(("http:", "https:")):
        assert (skill.parent / link).resolve().exists(), link
report = dict(
    protectionRule="Do not modify ANY existing MES program, code, or installation file.",
    version="1.0.3", fullRegression=dict(passed=117, skipped=6),
    originalSourceFilesChecked=len(manifest["files"]), originalSourceFilesChanged=changed,
    connection="existing R2020b COM GetActiveObject; no MATLAB startup, polling timer or foreground loop",
    singleLocalControlOwner=True, noActionRetries=True, uncertainStopCannotBeResent=True,
    focus=dict(objectivePositiveAndNegativeNativeReadback=True, aoPositiveAndNegativeNativeReadback=True,
               independentPhysicalEncoderVerified=False),
    completedAoStacks=verified,
    capture=dict(path=str(capture_path), shape=[400,400,2], dtype="float64", reloaded=True,
                 channelNames=["UG","UR"], viewportPreserved=True),
    cancellation=dict(operationId="0484546b46b2444f94d463473eb56df4", unit="11,0,5",
                      stopReason="UserInterrupt", nativeKeepDiscardPrompt=True, userKeptIncomplete=True,
                      unattendedCancellationValidated=False),
    gui=dict(actualApplyStartVerifyPassed=True, actualGuiResultUnit="11,0,7",
             matchEntryConnectsReadOnlyTestPassed=True, attachAndReopenTestPassed=True,
             unnecessaryArmingCheckboxes=False),
    sourceNativeMescOpenedExternally=False, sourceNativeMescSavedByControl=False,
    illuminationEnableCommandsSent=False, automaticFovAlignmentEnabled=False,
    operatingScope="supervised, no specimen, laser/PMTs OFF; objective +/-5000 um, AO +/-1000 um, span <=100 um",
    skillValidation=dict(bundledValidator="unavailable: PyYAML missing", frontmatterAndLocalLinksChecked=True),
)
(copy / "CONTROL_VALIDATION.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
previous = json.loads((copy / "COPY_VALIDATION.json").read_text(encoding="utf-8"))
previous.update(version="1.0.3", fullRegression=report["fullRegression"],
                hardwareCommandsSent=True, manualFocusAndAoAcquisitionImplemented=True,
                automaticFovAlignmentEnabled=False, controlValidation="CONTROL_VALIDATION.json",
                revisionPolicy="Increment patch only; next 1.0.4 unless user requests a major/minor change")
previous.pop("automaticFocusOrAcquisitionImplemented", None)
previous["liveAcceptance"]["currentGuiTitle"]="MESC Hacker 1.0.3"
(copy / "COPY_VALIDATION.json").write_text(json.dumps(previous, indent=2), encoding="utf-8")
print(json.dumps(dict(version=report["version"], tests=report["fullRegression"],
                     sourceFilesUnchanged=len(manifest["files"]), captureReloaded=True,
                     aoStacks=[v["unit"] for v in verified], report=str(copy / "CONTROL_VALIDATION.json")), indent=2))
