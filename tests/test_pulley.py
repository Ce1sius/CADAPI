import math
import unittest

from OCP.BRepClass3d import BRepClass3d_SolidClassifier
from OCP.TopAbs import TopAbs_IN, TopAbs_OUT
from OCP.gp import gp_Pnt

from cadapi import measure
from cadapi.pulley import make_pulley


class PulleyTests(unittest.TestCase):
    def test_groove_matches_revolved_triangle_volume(self):
        # Ungrooved hub, thin web and outer rim occupy distinct radial bands.
        blank = math.pi * (26*(14**2 - 8**2) + 8*(23**2 - 14**2) + 18*(36**2 - 23**2))
        pulley = make_pulley()
        for root_radius in (30, 27):
            with self.subTest(root_radius=root_radius):
                depth = 36 - root_radius
                section_area = 12 * depth / 2
                centroid_radius = 36 - depth / 3
                expected_volume = blank - 2 * math.pi * centroid_radius * section_area
                shape = pulley.build(overrides={"groove_root_radius": root_radius})
                props = measure(shape)
                self.assertEqual(props["solids"], 1)
                self.assertAlmostEqual(props["volume"], expected_volume, places=6)
                for actual, expected in zip(props["bounds"][1], (36, 36, 13)):
                    self.assertAlmostEqual(actual, expected)

    def test_bore_web_and_v_shaped_groove(self):
        pulley = make_pulley()
        standard = pulley.build()
        deeper = pulley.build(overrides={"groove_root_radius": 27})
        for shape, position, expected in [
            (standard, (0, 0, 0), TopAbs_OUT), (standard, (11, 0, 12), TopAbs_IN),
            (standard, (17, 0, 0), TopAbs_IN), (standard, (17, 0, 5), TopAbs_OUT),
            (standard, (32, 0, 0), TopAbs_OUT), (standard, (32, 0, 4), TopAbs_IN),
            (standard, (29, 0, 0), TopAbs_IN), (deeper, (29, 0, 0), TopAbs_OUT),
        ]:
            with self.subTest(position=position, expected=expected):
                check = BRepClass3d_SolidClassifier(shape, gp_Pnt(*position), 1e-7)
                self.assertEqual(check.State(), expected)
