"""Review a saved passive MES snapshot offline; never connects or actuates.

Mandatory: Do not modify ANY existing MES program, code, or installation file.
GUI observations are evidence, not runtime permission or hardware feedback.
"""

import argparse
import hashlib
import json
import math
from pathlib import Path


def review_snapshot(report):
    """Extract unambiguous observations, retaining unresolved dispatch gates."""
    if report.get("inspection") != "visible_gui_and_guarded_stored_state":
        raise ValueError("Require the passive stack-state report format")
    for flag in ("hardwareCommandsSent", "callbacksExecuted", "gettersInvoked"):
        if report.get(flag) is not False:
            raise ValueError(f"Passive report flag {flag} is missing or not false")
    controls = report.get("controls")
    if not isinstance(controls, list):
        raise ValueError("Snapshot controls must be a list")

    def one(tag, style):
        matches = [c for c in controls if c.get("tag") == tag and c.get("style") == style]
        if len(matches) != 1:
            raise ValueError(f"Require one {style} control for {tag}; found {len(matches)}")
        return matches[0]

    def number(tag):
        control = one(tag, "edit")
        text = control.get("string")
        if not isinstance(text, str):
            raise ValueError(f"{tag} has no scalar display text")
        try:
            value = float(text)
        except ValueError:
            raise ValueError(f"{tag} display is not numeric") from None
        if not math.isfinite(value):
            raise ValueError(f"{tag} display is not finite")
        return value

    objective = number("vfAbsoluteObjective")
    fastz = number("vfAbsoluteFastZ")
    step = number("vfStepSize")
    layers = number("vfLayerNumber")
    span = number("vfStackSize")
    start = number("vfStartDistance")
    if step <= 0 or layers < 2 or layers != math.floor(layers) or span <= 0:
        raise ValueError("Invalid displayed stack geometry")
    computed_span = (layers - 1) * step
    if not math.isfinite(computed_span) or not math.isclose(span, computed_span, rel_tol=1e-9, abs_tol=1e-6):
        raise ValueError("Displayed step/count/span disagree")
    modes = [c for c in controls if c.get("tag") == "radioListZMode"
             and c.get("style") == "radiobutton"]
    if (len(modes) != 2 or {c.get("string") for c in modes} != {"Z-stack", "FastZ-stack"}
            or any(type(c.get("value")) not in (int, float) or c["value"] not in (0, 1) for c in modes)):
        raise ValueError("Missing, duplicate or unexpected stack mode controls")
    selected = [c["string"] for c in modes if c["value"] == 1]
    if len(selected) != 1:
        raise ValueError("Stack mode selection is ambiguous")
    ao_selected = selected[0] == "FastZ-stack"
    pmt_text = one("labelPMTInfo", "text").get("string")
    observations = {
        "selectedNativeMode": selected[0],
        "aoModeSelected": ao_selected,
        "objectiveDisplayUm": objective,
        "fastZDisplayUm": fastz,
        "nativeStartDistanceDisplayUm": start,
        "stepUm": step,
        "planeCount": int(layers),
        "spanUm": span,
        "spanWithinMock100Um": span <= 100,
        "pmtOffLabelObserved": pmt_text == "PMT is OFF",
        "parameterControlsEnabled": {
            tag: one(tag, "edit").get("enabled") == "on"
            for tag in ("vfStepSize", "vfLayerNumber", "vfStackSize", "vfStartDistance")
        },
        "nativeStartButtonEnabled": one("btnStartStop", "pushbutton").get("enabled") == "on",
    }
    reasons = ["GUI snapshot does not establish authoritative task readiness or current laser/shutter state",
               "Native start-distance mapping, orientation and actuator routing remain unverified",
               "Task ownership, parameter application, completion and save integration remain unvalidated"]
    if not ao_selected:
        reasons.insert(0, "Mechanical Z-stack is selected; AO test must not dispatch through this route")
    if span > 100:
        reasons.insert(0, "Stack span exceeds the authorized 100 um AO mock limit")
    if pmt_text != "PMT is OFF":
        reasons.insert(0, "Snapshot does not show the required PMT OFF label")
    return {"schema": "mes-stack-snapshot-review-v1", "observations": observations,
            "stackStartPermitted": False, "pipelineReady": False,
            "unresolvedGates": reasons,
            "note": "Offline evidence only; never use this saved report as a live interlock"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshot", type=Path)
    args = parser.parse_args()
    try:
        raw = args.snapshot.read_bytes()
        result = review_snapshot(json.loads(raw))
    except (OSError, ValueError, TypeError, KeyError) as failure:
        parser.error(str(failure))
    result["source"] = str(args.snapshot.resolve())
    result["sourceSha256"] = hashlib.sha256(raw).hexdigest()
    print(json.dumps(result, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
