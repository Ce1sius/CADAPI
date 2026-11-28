import math
import tempfile
import unittest
from pathlib import Path

from OCP.BRepClass3d import BRepClass3d_SolidClassifier
from OCP.IFSelect import IFSelect_RetDone
from OCP.STEPControl import STEPControl_Reader
from OCP.TopAbs import TopAbs_IN, TopAbs_OUT
from OCP.gp import gp_Pnt

from cadapi import Model, export_step, measure
from cadapi.duct import make_duct


def frustum_volume(r1, r2, height):
    return math.pi * height / 3 * (r1*r1 + r1*r2 + r2*r2)


class LoftTests(unittest.TestCase):
    def test_three_sections_and_literal_mode_survive_replay(self):
        model = Model()
        a = model.circle("a", 3)
        b = model.translate("b", model.circle("middle", 6), z=6)
        c = model.translate("c", model.circle("end", 4), z=18)
        model.loft("ruled", (a, b, c), ruled=True)
        model.loft("smooth", [a, b, c])
        restored = Model.from_dict(model.to_dict())
        ruled = measure(restored.build("ruled"))
        smooth = measure(restored.build("smooth"))
        self.assertEqual(ruled["solids"], 1)
        self.assertEqual(smooth["solids"], 1)
        self.assertAlmostEqual(ruled["volume"], frustum_volume(3, 6, 6) + frustum_volume(6, 4, 12))
        self.assertGreater(smooth["volume"], ruled["volume"])

    def test_tilted_planes_descending_order_and_mixed_profiles(self):
        model = Model()
        a = model.rectangle("a", 10, 8)
        b = model.translate("b", a, z=8)
        high = model.rotate("high", b, "x", 30)
        low = model.rotate("low", a, "x", 30)
        model.loft("tilted", [high, low])
        self.assertAlmostEqual(measure(model.build())["volume"], 640)
        round_end = model.translate("round_end", model.circle("circle", 3), z=8)
        model.loft("rect_to_round", [a, round_end])
        self.assertEqual(measure(model.build())["solids"], 1)
        self.assertAlmostEqual(measure(model.build(a))["area"], 80)

    def test_rejects_bad_modes_invalid_sections_and_plane_order(self):
        model = Model()
        a = model.rectangle("base", 8, 6)
        b = model.translate("end", a, z=10)
        mid = model.translate("mid", a, z=4)
        tilted = model.rotate("tilted", b, "x", 20)
        solid = model.box("block", 4, 4, 4)
        coplanar = model.circle("flat", 2)
        for refs in [a, [a], [a, a], [a, "missing"]]:
            with self.subTest(refs=refs), self.assertRaises(ValueError):
                model.loft("bad", refs)
        with self.assertRaisesRegex(ValueError, "ruled"):
            model.loft("bad", [a, b], ruled=1)
        for name, refs in [("flat_loft", [a, coplanar]), ("backtracking", [a, b, mid]),
                           ("nonparallel", [a, tilted]), ("solid_input", [a, solid])]:
            model.loft(name, refs)
            with self.subTest(name=name), self.assertRaisesRegex(ValueError, name):
                model.build(name)

    def test_hollow_duct_volume_and_material_at_both_ports(self):
        duct = make_duct()
        for height in (40, 52):
            with self.subTest(height=height):
                shape = duct.build(overrides={"height": height})
                props = measure(shape)
                expected = math.pi * 8 * (28**2 - 24**2)
                expected += frustum_volume(28, 16, height - 8) - frustum_volume(24, 12, height - 8)
                self.assertEqual(props["solids"], 1)
                self.assertAlmostEqual(props["volume"], expected, delta=1e-5)
                self.assertAlmostEqual(props["bounds"][1][2], height, places=5)
                for z in (0.05, (8 + height)/2, height - 0.05):
                    t = max(0, (z - 8) / (height - 8))
                    center = 8*t
                    inner = 24 - 12*t
                    for radius, state in [(0, TopAbs_OUT), (inner-0.3, TopAbs_OUT),
                                           (inner+0.3, TopAbs_IN), (inner+4.3, TopAbs_OUT)]:
                        point = gp_Pnt(center + radius, 0, z)
                        self.assertEqual(BRepClass3d_SolidClassifier(shape, point, 1e-7).State(), state)

    def test_duct_step_round_trip(self):
        model = make_duct()
        shape = model.build(overrides={"outlet_offset": 10})
        with tempfile.TemporaryDirectory() as tmp:
            step = Path(tmp) / "duct.step"
            export_step(shape, step)
            reader = STEPControl_Reader()
            self.assertEqual(reader.ReadFile(str(step)), IFSelect_RetDone)
            self.assertGreater(reader.TransferRoots(), 0)
            result = measure(reader.OneShape())
            self.assertEqual(result["solids"], 1)
            self.assertAlmostEqual(result["volume"], measure(shape)["volume"], delta=1e-4)
