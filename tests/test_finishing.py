import json
import math
import unittest

from OCP.BRepClass3d import BRepClass3d_SolidClassifier
from OCP.TopAbs import TopAbs_IN, TopAbs_OUT
from OCP.gp import gp_Pnt

from cadapi import Model, measure


class FinishingTests(unittest.TestCase):
    def test_parameters_round_trip_and_outer_corner_volume(self):
        model = Model()
        radius = model.param("corner_radius", 3)
        height = model.param("height", 5)
        box = model.box("blank", 20, 12, height)
        selector = {"parallel": "z"}
        model.fillet("rounded", box, radius, edges=selector)
        selector["parallel"] = "x"
        restored = Model.from_dict(json.loads(json.dumps(model.to_dict())))
        for r, h in ((3, 5), (1.5, 10)):
            shape = restored.build(overrides={radius: r, height: h})
            expected = (20 * 12 - (4 - math.pi) * r**2) * h
            self.assertAlmostEqual(measure(shape)["volume"], expected)

    def test_hole_mouth_skips_arcs_and_tracks_moving_top(self):
        model = Model()
        thickness = model.param("thickness", 8)
        setback = model.param("chamfer_distance", 1)
        box = model.box("blank", 60, 40, thickness)
        rounded = model.fillet("rounded", box, 5, edges={"parallel": "z"})
        drill = model.cylinder("tool", 3, thickness)
        drilled = model.cut("drilled", rounded, drill)
        model.chamfer("mouth", drilled, setback, edges={"at": "zmax", "kind": "full_circle"})
        for height, distance in ((8, 1), (11, 1.8)):
            overrides = {thickness: height, setback: distance}
            shape = model.build(overrides=overrides)
            difference = measure(model.build(drilled, overrides))["volume"] - measure(shape)["volume"]
            expected = math.pi * distance**2 * (3 + distance / 3)
            self.assertAlmostEqual(difference, expected)
            for z, state in ((height - distance / 4, TopAbs_OUT), (distance / 4, TopAbs_IN)):
                probe = gp_Pnt(3 + distance / 2, 0, z)
                self.assertEqual(BRepClass3d_SolidClassifier(shape, probe, 1e-7).State(), state)

    def test_parallel_seams_tangencies_and_open_arcs_do_not_match(self):
        model = Model()
        cylinder = model.cylinder("cylinder", 2, 3)
        box = model.box("box", 12, 8, 4)
        rounded = model.fillet("rounded", box, 1, edges={"parallel": "z"})
        for source, selector in [
            (cylinder, {"parallel": "z"}),
            (rounded, {"parallel": "z"}),
            (rounded, {"at": "zmax", "kind": "full_circle"}),
        ]:
            feature = f"invalid_{len(model.features)}"
            model.chamfer(feature, source, 0.5, edges=selector)
            with self.assertRaisesRegex(ValueError, feature + ".*未选中"):
                model.build(feature)

    def test_extreme_plane_applies_to_whole_shape(self):
        model = Model()
        a = model.box("first", 20, 10, 5)
        b = model.translate("second", a, x=40)
        both = model.union("both", a, b)
        model.chamfer("right_end", both, 1, edges={"at": "xmax", "kind": "line"})
        result = model.build()
        # Width and height decrease linearly to 8 and 3 over the last mm.
        removed = (10 + 5) - 4 / 3
        self.assertAlmostEqual(measure(result)["volume"], 2000 - removed)
        self.assertEqual(measure(result)["solids"], 2)

    def test_invalid_selectors_dimensions_and_impossible_blend(self):
        model = Model()
        box = model.box("box", 20, 10, 5)
        for selector in (
            None, {}, {"parallel": "w"}, {"parallel": "z", "at": "zmax"},
            {"at": "top", "kind": "line"}, {"at": "zmax", "kind": "circle"},
        ):
            with self.subTest(selector=selector), self.assertRaisesRegex(ValueError, "bad_selector"):
                model.fillet("bad_selector", box, 1, edges=selector)
        face = model.rectangle("face", 3, 2)
        for target, source, size in (("too_big", box, 100), ("negative", box, -1), ("planar", face, 1)):
            model.fillet(target, source, size, edges={"parallel": "z"})
            with self.assertRaisesRegex(ValueError, target):
                model.build(target)
