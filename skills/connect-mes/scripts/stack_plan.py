"""Offline stack geometry; never connects to MES or permits dispatch.

Mandatory: Do not modify ANY existing MES program, code, or installation file.
Coordinates here are absolute actuator um, NOT native AOZStackTask startDistance.
User test caps: AO +/-1000 um; objective +/-5000 um from accepted origin;
stack span <=100 um. Geometry validity does not establish runtime permission.
"""

import argparse
import json
from decimal import Decimal, InvalidOperation


def _number(value, name):
    if isinstance(value, bool):
        raise ValueError(f"{name} must be a finite number")
    try:
        result = Decimal(str(value))
    except (InvalidOperation, ValueError):
        raise ValueError(f"{name} must be a finite number") from None
    magnitude = result.copy_abs()
    if (not result.is_finite() or magnitude > Decimal("1e12")
            or (magnitude != 0 and magnitude < Decimal("1e-12"))):
        raise ValueError(f"{name} must be finite and within the supported range")
    return result


def make_plan(*, axis, center_um, span_um, step_um, average=1, channels=(),
              gui_min_um=None, gui_max_um=None, objective_origin_um=None):
    """Return a bounded preview, never a dispatchable MES command.

    GUI bounds are caller-supplied observations, not verified hardware limits.
    Missing AO GUI bounds leave geometry checked against user caps only.
    Objective previews require both GUI bounds and an explicit software origin.
    """
    if axis not in ("ao", "objective"):
        raise ValueError("axis must explicitly be ao or objective")
    center = _number(center_um, "center_um")
    span = _number(span_um, "span_um")
    step = _number(step_um, "step_um")
    if not 0 < span <= 100:
        raise ValueError("span_um must be positive and <=100 for these previews")
    if step <= 0 or step > span:
        raise ValueError("step_um must be positive and <=span_um")
    # Decimal remainder is exact for CLI decimal inputs: never silently round
    # a requested endpoint or plane count to a different geometry.
    if step < span / 10000:
        raise ValueError("offline preview is limited to 10001 planes")
    if span % step != 0:
        raise ValueError("span_um must be an exact multiple of step_um")
    intervals = int(span / step)
    if intervals > 10000:
        raise ValueError("offline preview is limited to 10001 planes")
    avg = _number(average, "average")
    if avg != avg.to_integral_value() or not 1 <= avg <= 10000:
        raise ValueError("average must be a positive integer <=10000")
    if isinstance(channels, (str, bytes)):
        raise ValueError("channels must be a sequence of explicit names")
    try:
        requested_channels = list(channels)
    except TypeError:
        raise ValueError("channels must be a sequence of explicit names") from None
    if any(not isinstance(c, str) or not c.strip() or c != c.strip()
           for c in requested_channels):
        raise ValueError("channel names must be nonempty trimmed strings")
    if len(set(requested_channels)) != len(requested_channels):
        raise ValueError("duplicate channel names are ambiguous")
    if (gui_min_um is None) != (gui_max_um is None):
        raise ValueError("supply both GUI bounds or neither")
    gui_bounds = None
    if gui_min_um is not None:
        gui_low = _number(gui_min_um, "gui_min_um")
        gui_high = _number(gui_max_um, "gui_max_um")
        if gui_low >= gui_high:
            raise ValueError("GUI lower bound must be below upper bound")
        gui_bounds = [float(gui_low), float(gui_high)]
    if axis == "ao":
        if objective_origin_um is not None:
            raise ValueError("objective origin cannot be applied to AO coordinates")
        low, high = Decimal(-1000), Decimal(1000)
        origin = None
        coordinate = "absolute_fastz_device_um"
    else:
        if objective_origin_um is None or gui_bounds is None:
            raise ValueError("objective preview requires origin and GUI bounds")
        origin = _number(objective_origin_um, "objective_origin_um")
        low, high = origin - 5000, origin + 5000
        if not gui_low <= origin <= gui_high:
            raise ValueError("objective origin is outside the supplied GUI bounds")
        coordinate = "absolute_objective_display_um"
    if gui_bounds is not None:
        low, high = max(low, gui_low), min(high, gui_high)
    first, last = center - span / 2, center + span / 2
    if low > high or first < low or last > high:
        raise ValueError("requested stack endpoints exceed the allowed intersection")
    return {
        "schema": "mes-stack-preview-v1",
        "axis": axis,
        "coordinateFrame": coordinate,
        "centerUm": float(center),
        "firstPlaneUm": float(first),
        "lastPlaneUm": float(last),
        "stepUm": float(step),
        "spanUm": float(span),
        "planeCount": intervals + 1,
        "planePositionsUm": [float(first + step * i) for i in range(intervals + 1)],
        "requestedAverage": int(avg),
        "requestedChannels": requested_channels,
        "guiBoundsUm": gui_bounds,
        "effectivePreviewBoundsUm": [float(low), float(high)],
        "objectiveOriginUm": None if origin is None else float(origin),
        "geometryValidated": True,
        "nativeTaskCoordinateMappingVerified": False,
        "parametersApplied": False,
        "runtimeReadinessVerified": False,
        "dispatchAllowed": False,
        "pipelineReady": False,
        "note": "Offline preview only. Native task mapping, state, ownership, "
                "readback, authorization and completion remain unverified.",
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--axis", required=True, choices=("ao", "objective"))
    parser.add_argument("--center-um", required=True)
    parser.add_argument("--span-um", required=True)
    parser.add_argument("--step-um", required=True)
    parser.add_argument("--average", default="1")
    parser.add_argument("--channel", action="append", default=[])
    parser.add_argument("--gui-min-um")
    parser.add_argument("--gui-max-um")
    parser.add_argument("--objective-origin-um")
    args = parser.parse_args()
    try:
        plan = make_plan(axis=args.axis, center_um=args.center_um,
                         span_um=args.span_um, step_um=args.step_um,
                         average=args.average, channels=args.channel,
                         gui_min_um=args.gui_min_um, gui_max_um=args.gui_max_um,
                         objective_origin_um=args.objective_origin_um)
    except ValueError as failure:
        parser.error(str(failure))
    print(json.dumps(plan, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
