import math
import unittest

from OCP.BRepClass3d import BRepClass3d_SolidClassifier
from OCP.TopAbs import TopAbs_IN, TopAbs_OUT
from OCP.gp import gp_Pnt

from cadapi import Model, measure
from cadapi.mount import make_mount


class MountTests(unittest.TestCase):
    def test_rounded_footprint_and_three_chamfer_volumes(self):
        part = Model.from_dict(make_mount().to_dict())
        for height, corner, bore, bevel in [(10, 8, 10, 1.5), (14, 6, 12, 2)]:
            with self.subTest(height=height):
                dims = {"plate_thickness": height, "corner_radius": corner,
                        "bore_radius": bore, "chamfer_distance": bevel}
                footprint = 84 * 48 - (4 - math.pi) * corner**2
                drilled_area = footprint - math.pi * (bore**2 + 2 * 4**2)
                # Each mouth removes a conical frustum minus its cylindrical hole.
                bevel_volume = math.pi * (bevel**2 * (bore + 2 * 4) + bevel**3)
                pre_finish = measure(part.build("三孔板", dims))
                final = measure(part.build(overrides=dims))
                self.assertAlmostEqual(pre_finish["volume"], drilled_area * height, places=6)
                self.assertAlmostEqual(pre_finish["volume"] - final["volume"], bevel_volume, places=6)
                self.assertEqual(final["solids"], 1)
                self.assertAlmostEqual(final["bounds"][1][2], height)

    def test_only_top_mouths_get_a_bevel_after_thickness_change(self):
        shape = make_mount().build(overrides={"plate_thickness": 14})
        for center, radius in ((-27, 4), (0, 10), (27, 4)):
            x = center + radius + 0.75
            for z, expected in [(0.25, TopAbs_IN), (13.75, TopAbs_OUT)]:
                with self.subTest(center=center, z=z):
                    classifier = BRepClass3d_SolidClassifier(shape, gp_Pnt(x, 0, z), 1e-7)
                    self.assertEqual(classifier.State(), expected)
