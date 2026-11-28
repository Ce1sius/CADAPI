import math
import unittest

from cadapi import Model, measure


class RevolveTests(unittest.TestCase):
    def test_annulus_round_trip_and_signed_sweep(self):
        model = Model()
        radius = model.param("outer_radius", 4)
        angle = model.param("angle", 360)
        sketch = model.polygon("sketch", [(1, 0), (radius, 0), (radius, 3), (1, 3)])
        section = model.rotate("xz_plane", sketch, "x", 90)
        model.revolve("annulus", section, "z", angle)
        restored = Model.from_dict(model.to_dict())
        for sweep in (90, -90, 180, 360, -360):
            with self.subTest(sweep=sweep):
                metrics = measure(restored.build(overrides={radius: 6, angle: sweep}))
                self.assertEqual(metrics["solids"], 1)
                self.assertAlmostEqual(metrics["volume"], 105 * math.pi * abs(sweep) / 360)
                if abs(sweep) == 90:
                    lo, hi = metrics["bounds"]
                    self.assertAlmostEqual(lo[1], -6 if sweep < 0 else 0)
                    self.assertAlmostEqual(hi[1], 0 if sweep < 0 else 6)
        self.assertAlmostEqual(measure(restored.build())["volume"], 45 * math.pi)

    def test_axis_on_profile_edge_and_tilted_section(self):
        model = Model()
        sketch = model.polygon("rectangle", [(0, 0), (3, 0), (3, 5), (0, 5)])
        tilted = model.rotate("tilted", sketch, "x", 32)
        model.revolve("cylinder", tilted, "x")
        props = measure(model.build())
        self.assertAlmostEqual(props["volume"], 75 * math.pi)
        self.assertAlmostEqual(props["area"], 80 * math.pi)

    def test_rejects_crossing_or_non_coplanar_axis_and_wrong_input(self):
        model = Model()
        disc = model.circle("disc", 2)
        offset = model.translate("offset", disc, x=1)
        above = model.translate("above", disc, x=5, z=1)
        solid = model.cylinder("solid", 2, 3)
        for source, axis in [(disc, "z"), (offset, "y"), (above, "y"), (solid, "x")]:
            with self.subTest(source=source, axis=axis):
                # The offset circular rim crosses the axis between vertices.
                target = model.revolve(f"invalid_{source}", source, axis)
                with self.assertRaisesRegex(ValueError, target):
                    model.build(target)

    def test_rejects_invalid_angles(self):
        model = Model()
        angle = model.param("sweep", 360)
        sketch = model.polygon("section", [(1, 0), (3, 0), (1, 3)])
        model.revolve("part", sketch, "y", angle)
        for value in (0, 1e-14, 361, -361):
            with self.subTest(angle=value), self.assertRaisesRegex(ValueError, "part"):
                model.build(overrides={angle: value})
