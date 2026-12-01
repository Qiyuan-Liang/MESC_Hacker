"""Offline planner checks; no MES import or hardware access.

Mandatory: Do not modify ANY existing MES program, code, or installation file.
"""

import unittest

from stack_plan import make_plan


class StackPlanTests(unittest.TestCase):
    def preview(self, **changes):
        parameters = dict(axis="ao", center_um=1, span_um=100, step_um=5,
                          average=3, channels=["UG"],
                          gui_min_um=-1000, gui_max_um=1000)
        parameters.update(changes)
        return make_plan(**parameters)

    def test_example_and_permissions(self):
        plan = self.preview()
        self.assertEqual(plan["planeCount"], 21)
        self.assertEqual(plan["planePositionsUm"], list(range(-49, 52, 5)))
        for field in ("dispatchAllowed", "pipelineReady", "parametersApplied",
                      "nativeTaskCoordinateMappingVerified", "runtimeReadinessVerified"):
            self.assertIs(plan[field], False)

    def test_decimal_grid(self):
        plan = self.preview(center_um="0", span_um="0.3", step_um="0.1")
        self.assertEqual(plan["planeCount"], 4)
        self.assertEqual(plan["planePositionsUm"], [-0.15, -0.05, 0.05, 0.15])

    def test_caps_and_gui_intersection(self):
        self.assertEqual(self.preview(center_um=950)["lastPlaneUm"], 1000)
        for parameters in (dict(center_um=951), dict(center_um=-951),
                           dict(span_um=101), dict(gui_max_um=50),
                           dict(gui_min_um=1000, gui_max_um=1001)):
            with self.subTest(parameters=parameters), self.assertRaises(ValueError):
                self.preview(**parameters)

    def test_missing_gui_bounds_do_not_grant_permission(self):
        plan = self.preview(gui_min_um=None, gui_max_um=None)
        self.assertIsNone(plan["guiBoundsUm"])
        self.assertFalse(plan["dispatchAllowed"])

    def test_invalid_geometry_and_numbers(self):
        for parameters in (dict(span_um=0), dict(step_um=0), dict(step_um=-1),
                           dict(step_um=3), dict(step_um=101), dict(step_um="1e-100"),
                           dict(center_um="NaN"), dict(center_um=float("inf")),
                           dict(center_um=True), dict(center_um="1e1000"),
                           dict(center_um=None), dict(average=1.5), dict(average=False),
                           dict(axis="automatic"), dict(gui_min_um=None),
                           dict(gui_min_um=0, gui_max_um=0),
                           dict(channels="UG"), dict(channels=["UG", "UG"]),
                           dict(channels=[" UG"]), dict(channels=None),
                           dict(objective_origin_um=0)):
            with self.subTest(parameters=parameters), self.assertRaises(ValueError):
                self.preview(**parameters)

    def test_objective_envelope_and_explicit_route(self):
        plan = self.preview(axis="objective", center_um=-6200,
                            objective_origin_um=-6200, gui_min_um=-48000, gui_max_um=0)
        self.assertEqual(plan["coordinateFrame"], "absolute_objective_display_um")
        self.assertEqual(plan["effectivePreviewBoundsUm"], [-11200, -1200])
        for parameters in (dict(objective_origin_um=None), dict(center_um=-1150),
                           dict(objective_origin_um=1),
                           dict(gui_min_um=None, gui_max_um=None)):
            base = dict(axis="objective", center_um=-6200, objective_origin_um=-6200,
                        gui_min_um=-48000, gui_max_um=0)
            base.update(parameters)
            with self.subTest(parameters=parameters), self.assertRaises(ValueError):
                self.preview(**base)


if __name__ == "__main__":
    unittest.main()
