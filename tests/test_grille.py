import math
import unittest

from OCP.BRepClass3d import BRepClass3d_SolidClassifier
from OCP.TopAbs import TopAbs_IN, TopAbs_OUT
from OCP.gp import gp_Pnt

from cadapi import Model, measure
from cadapi.grille import make_grille


class GrilleTests(unittest.TestCase):
    def test_count_pitch_width_and_thickness_drive_one_plate(self):
        part = Model.from_dict(make_grille().to_dict())
        for count, pitch, width, height in ((1, 12, 6, 4), (6, 12, 6, 4),
                                           (8, 12, 6, 4), (6, 15, 7, 5)):
            with self.subTest(count=count, pitch=pitch):
                dims = {"slot_count": count, "pitch": pitch,
                        "slot_width": width, "thickness": height}
                props = measure(part.build(overrides=dims))
                # Each rounded rectangle loses four square corners minus a disk.
                plate_area = count * pitch * 38 - (4 - math.pi) * 3**2
                slot_area = width * 26 - (4 - math.pi) * 2**2
                self.assertAlmostEqual(props["volume"], (plate_area - count * slot_area) * height)
                self.assertEqual(props["solids"], 1)
                lower, upper = props["bounds"]
                for actual, expected in zip((b-a for a, b in zip(lower, upper)),
                                            (count * pitch, 38, height)):
                    self.assertAlmostEqual(actual, expected)

    def test_cutters_leave_full_depth_slots_and_webs(self):
        pitch, count = 15, 8
        part = make_grille()
        dims = {"pitch": pitch, "slot_count": count}
        self.assertEqual(measure(part.build("槽刀阵列", dims))["solids"], count)
        solid = part.build(overrides=dims)
        for i in range(count):
            center = i * pitch
            for x, y, z, state in [(center, 0, 0.25, TopAbs_OUT), (center, 0, 3.75, TopAbs_OUT),
                                   (center + pitch / 2 - 0.5, 0, 2, TopAbs_IN),
                                   (center, 16, 2, TopAbs_IN)]:
                with self.subTest(point=(x, y, z)):
                    self.assertEqual(BRepClass3d_SolidClassifier(solid, gp_Pnt(x, y, z), 1e-7).State(), state)
