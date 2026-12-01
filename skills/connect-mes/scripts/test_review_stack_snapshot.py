"""Offline tests for report ambiguity and accidental dispatch claims.

Mandatory: Do not modify ANY existing MES program, code, or installation file.
"""

import copy
import unittest

from review_stack_snapshot import review_snapshot


def snapshot():
    controls = [dict(tag=tag, style="edit", string=text, enabled="on") for tag, text in
                [("vfAbsoluteObjective", "-12963.3"), ("vfAbsoluteFastZ", "0"),
                 ("vfStepSize", "5"), ("vfLayerNumber", "21"),
                 ("vfStackSize", "100"), ("vfStartDistance", "-12962.3")]]
    controls += [dict(tag="vfStepSize", style="pushbutton", string="", enabled="on"),
                 dict(tag="radioListZMode", style="radiobutton", string="Z-stack", value=1),
                 dict(tag="radioListZMode", style="radiobutton", string="FastZ-stack", value=0),
                 dict(tag="labelPMTInfo", style="text", string="PMT is OFF"),
                 dict(tag="btnStartStop", style="pushbutton", string="Start Z-stack", enabled="on")]
    return dict(inspection="visible_gui_and_guarded_stored_state", controls=controls,
                hardwareCommandsSent=False, callbacksExecuted=False, gettersInvoked=False)


class SnapshotReviewTests(unittest.TestCase):
    def test_mechanical_route_is_detected_despite_valid_geometry(self):
        result = review_snapshot(snapshot())
        self.assertEqual(result["observations"]["planeCount"], 21)
        self.assertFalse(result["observations"]["aoModeSelected"])
        self.assertIn("Mechanical", result["unresolvedGates"][0])
        self.assertFalse(result["stackStartPermitted"])

    def test_ao_enabled_controls_cannot_grant_permission(self):
        report = snapshot()
        for c in report["controls"]:
            if c["tag"] == "radioListZMode":
                c["value"] = 1 - c["value"]
        result = review_snapshot(report)
        self.assertTrue(result["observations"]["aoModeSelected"])
        self.assertTrue(result["observations"]["nativeStartButtonEnabled"])
        self.assertFalse(result["stackStartPermitted"])
        self.assertFalse(result["pipelineReady"])

    def test_disabled_fields_remain_readable(self):
        report = snapshot()
        for c in report["controls"]:
            c["enabled"] = "off"
        self.assertEqual(review_snapshot(report)["observations"]["spanUm"], 100)

    def test_duplicate_edit_and_ambiguous_modes_are_rejected(self):
        report = snapshot()
        report["controls"].append(copy.deepcopy(report["controls"][2]))
        with self.assertRaises(ValueError):
            review_snapshot(report)
        report = snapshot()
        for c in report["controls"]:
            if c["tag"] == "radioListZMode":
                c["value"] = 1
        with self.assertRaises(ValueError):
            review_snapshot(report)

    def test_bad_numbers_and_inconsistent_span_are_rejected(self):
        for tag, text in [("vfStepSize", "NaN"), ("vfStepSize", "0"),
                          ("vfLayerNumber", "21.5"), ("vfStackSize", "101")]:
            report = snapshot()
            for c in report["controls"]:
                if c["tag"] == tag and c["style"] == "edit":
                    c["string"] = text
            with self.subTest(tag=tag, text=text), self.assertRaises(ValueError):
                review_snapshot(report)

    def test_nonpassive_or_missing_flags_are_rejected(self):
        for flag in ("hardwareCommandsSent", "callbacksExecuted", "gettersInvoked"):
            report = snapshot()
            del report[flag]
            with self.subTest(flag=flag), self.assertRaises(ValueError):
                review_snapshot(report)


if __name__ == "__main__":
    unittest.main()
