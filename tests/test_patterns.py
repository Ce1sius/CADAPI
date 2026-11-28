import json
import math
import unittest

from OCP.BRepClass3d import BRepClass3d_SolidClassifier
from OCP.TopAbs import TopAbs_IN, TopAbs_SOLID
from OCP.TopExp import TopExp_Explorer
from OCP.gp import gp_Pnt

from cadapi import Model, measure


def contains_point(shape, x, y, z):
    """Test membership in the union of the returned solids, away from boundaries."""
    point = gp_Pnt(x, y, z)
    solids = TopExp_Explorer(shape, TopAbs_SOLID)
    while solids.More():
        if BRepClass3d_SolidClassifier(solids.Current(), point, 1e-7).State() == TopAbs_IN:
            return True
        solids.Next()
    return False


class PatternTests(unittest.TestCase):
    def test_count_input_bounds_follow_only_the_final_parts_dependencies(self):
        model = Model()
        width = model.param("width", 2.5)
        count = model.param("copies", 4)
        seed = model.box("seed", width, 2, 2)
        model.linear_pattern("unused_branch", seed, width, dx=10)
        model.linear_pattern("row", seed, count, dy=4)
        self.assertEqual(model.parameter_limits, {"copies": {"min": 1, "max": 256, "step": 1}})
        self.assertAlmostEqual(measure(model.build())["volume"], 40)

    def test_signed_linear_step_replays_and_changes_count(self):
        model = Model()
        count = model.param("count", 3.0)
        pitch = model.param("pitch_y", 5)
        block = model.box("block", 2, 3, 4)
        model.linear_pattern("row", block, count, dx=-3, dy=pitch, dz=-8)
        restored = Model.from_dict(json.loads(json.dumps(model.to_dict())))
        regular = restored.build()
        data = measure(regular)
        self.assertEqual(data["solids"], 3)
        self.assertAlmostEqual(data["volume"], 72)
        self.assertEqual(data["bounds"], [[-7, -1.5, -16], [1, 11.5, 4]])
        for point in [(0, 0, 2), (-3, 5, -6), (-6, 10, -14)]:
            self.assertTrue(contains_point(regular, *point))
        changed = restored.build(overrides={count: 2, pitch: 7})
        self.assertTrue(contains_point(changed, -3, 7, -6))
        self.assertFalse(contains_point(changed, -6, 10, -14))
        self.assertEqual(restored.parameters, {count: 3, pitch: 5})

    def test_touching_and_overlapping_solids_have_union_volume(self):
        for step, expected_volume, expected_solids in [(3, 24, 3), (2, 24, 1), (1, 16, 1)]:
            with self.subTest(step=step):
                model = Model()
                cube = model.box("cube", 2, 2, 2)
                model.linear_pattern("row", cube, 3, dx=step)
                data = measure(model.build())
                self.assertAlmostEqual(data["volume"], expected_volume)
                self.assertEqual(data["solids"], expected_solids)
        model = Model()
        cylinder = model.cylinder("cylinder", 3, 2)
        model.circular_pattern("coincident", cylinder, 4)
        result = measure(model.build())
        self.assertAlmostEqual(result["volume"], 18 * math.pi)
        self.assertEqual(result["solids"], 1)

    def test_partial_and_full_circular_patterns_include_correct_positions(self):
        model = Model()
        count = model.param("quantity", 3)
        angle = model.param("sweep", 90)
        pin = model.cylinder("pin", 0.5, 2)
        start = model.translate("start", pin, x=10)
        model.circular_pattern("pins", start, count, axis="z", degrees=angle)
        restored = Model.from_dict(json.loads(json.dumps(model.to_dict())))
        diagonal = math.sqrt(50)
        for sign in (1, -1):
            with self.subTest(direction=sign):
                partial = restored.build(overrides={angle: sign * 90})
                self.assertEqual(measure(partial)["solids"], 3)
                for x, y in [(10, 0), (diagonal, sign * diagonal), (0, sign * 10)]:
                    self.assertTrue(contains_point(partial, x, y, 1))
                self.assertFalse(contains_point(partial, 0, -sign * 10, 1))
                full = restored.build(overrides={angle: sign * 360, count: 4})
                data = measure(full)
                self.assertEqual(data["solids"], 4)
                self.assertAlmostEqual(data["volume"], 2 * math.pi)
                for x, y in [(10, 0), (0, 10), (-10, 0), (0, -10)]:
                    self.assertTrue(contains_point(full, x, y, 1))

    def test_axis_rotation_reorients_an_asymmetric_seed(self):
        model = Model()
        seed = model.box("long_block", 2, 6, 2)
        start = model.translate("start", seed, y=10)
        model.circular_pattern("quarter_turn", start, 2, axis="x", degrees=90)
        result = model.build()
        self.assertTrue(contains_point(result, 0, 12, 1))
        # After a quarter turn the long dimension points along Z.
        self.assertTrue(contains_point(result, 0, -1, 12))
        self.assertFalse(contains_point(result, 0, -3, 10))

    def test_nested_patterns_can_cut_a_grid(self):
        model = Model()
        plate = model.box("plate", 20, 20, 3)
        drill = model.cylinder("drill", 1, 3)
        start = model.translate("start", drill, x=-5, y=-4)
        row = model.linear_pattern("row", start, 3, dx=5)
        grid = model.linear_pattern("grid", row, 2, dy=8)
        model.cut("perforated", plate, grid)
        result = model.build()
        data = measure(result)
        self.assertEqual(data["solids"], 1)
        self.assertAlmostEqual(data["volume"], 1200 - 18 * math.pi)
        for x in (-5, 0, 5):
            for y in (-4, 4):
                self.assertFalse(contains_point(result, x, y, 1.5))
        self.assertTrue(contains_point(result, 0, 0, 1.5))

    def test_one_instance_keeps_the_seed_in_place(self):
        model = Model()
        block = model.box("box", 2, 4, 6)
        seed = model.translate("seed", block, x=5)
        single_row = model.linear_pattern("single_row", seed, 1)
        single_arc = model.circular_pattern("single_arc", seed, 1, axis="y", degrees=-90)
        for target in (single_row, single_arc):
            with self.subTest(target=target):
                self.assertEqual(measure(model.build(target)), measure(model.build(seed)))

    def test_rejects_invalid_counts_and_degenerate_steps(self):
        for op in ("linear_pattern", "circular_pattern"):
            for count in (True, 0, -1, 1.5, 257):
                with self.subTest(op=op, count=count), self.assertRaisesRegex(ValueError, "bad_count"):
                    model = Model()
                    seed = model.box("block", 2, 2, 2)
                    kwargs = {"dx": 3} if op == "linear_pattern" else {}
                    getattr(model, op)("bad_count", seed, count, **kwargs)
                    model.build()
        invalid = [
            ("linear_pattern", {}), ("linear_pattern", {"dy": float("inf")}),
            ("circular_pattern", {"degrees": 0}), ("circular_pattern", {"degrees": -361}),
            ("circular_pattern", {"degrees": 361}), ("circular_pattern", {"axis": "w"}),
        ]
        for op, kwargs in invalid:
            with self.subTest(op=op, kwargs=kwargs), self.assertRaisesRegex(ValueError, "bad_step"):
                model = Model()
                seed = model.box("block", 2, 2, 2)
                getattr(model, op)("bad_step", seed, 2, **kwargs)
                model.build()
        for op, kwargs in [("linear_pattern", {"dx": 3}), ("circular_pattern", {})]:
            with self.subTest(op=op), self.assertRaisesRegex(ValueError, "bad_profile"):
                model = Model()
                profile = model.rectangle("sketch", 2, 2)
                getattr(model, op)("bad_profile", profile, 1, **kwargs)
                model.build()
