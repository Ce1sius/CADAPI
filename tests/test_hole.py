import math
import tempfile
import unittest
from pathlib import Path

from cadapi import Model, cross_section, measure


class HoleTests(unittest.TestCase):
    def test_through_hole_replays_after_stock_and_diameter_change(self):
        model = Model("fixture")
        thickness = model.param("thickness", 6)
        diameter = model.param("diameter", 4)
        cx = model.param("cx", -4)
        cy = model.param("cy", 3)
        plate = model.box("plate", 30, 20, thickness)
        model.hole("bore", plate, diameter, x=cx, y=cy)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "fixture.json"
            model.save(path)
            recovered = Model.load(path)
        self.assertEqual(recovered.to_dict(), model.to_dict())
        self.assertEqual(recovered.features[-1]["args"],
                         {"diameter": diameter, "x": cx, "y": cy, "depth": None})
        for thick, dia, x, y in ((6, 4, -4, 3), (19, 6, 8, -5)):
            with self.subTest(thickness=thick):
                shape = recovered.build(overrides={thickness: thick, diameter: dia, cx: x, cy: y})
                area = 600 - math.pi * (dia / 2)**2
                self.assertAlmostEqual(measure(shape)["volume"], area * thick)
                for z in (0, thick):
                    section = cross_section(shape, "z", z)
                    self.assertAlmostEqual(section["area"], area)
                    hole, = section["regions"][0]["holes"]
                    for u, v in hole:
                        self.assertAlmostEqual(math.hypot(u-x, v-y), dia/2)
        self.assertEqual(recovered.parameters, model.parameters)

    def test_coaxial_blind_hole_forms_flat_counterbore(self):
        model = Model()
        counterdepth = model.param("counterdepth", 3)
        plate = model.box("plate", 20, 12, 10)
        bore = model.hole("bore", plate, 4)
        model.hole("counterbore", bore, 8, depth=counterdepth)
        for depth in (3, 6):
            shape = model.build(overrides={counterdepth: depth})
            volume = 2400 - math.pi * (4 * 10 + (16 - 4) * depth)
            self.assertAlmostEqual(measure(shape)["volume"], volume)
            for z, radius in ((10 - depth + .02, 4), (10 - depth - .02, 2)):
                section = cross_section(shape, "z", z)
                self.assertAlmostEqual(section["area"], 240 - math.pi * radius**2)
                self.assertAlmostEqual(section["perimeter"], 64 + 2 * math.pi * radius)
        self.assertAlmostEqual(measure(model.build(bore))["volume"], 2400 - math.pi * 40)

    def test_negative_extrusion_translated_world_coordinates_and_overdeep_hole(self):
        model = Model()
        plate = model.extrude("solid", model.rectangle("rectangle", 16, 8), -9)
        moved = model.translate("moved", plate, x=24, y=-11, z=-6)
        depth = model.param("depth", 3)
        model.hole("blind", moved, 2, x=25, y=-12, depth=depth)
        shape = model.build()
        self.assertEqual(measure(shape)["bounds"], [[16, -15, -15], [32, -7, -6]])
        self.assertAlmostEqual(cross_section(shape, "z", -8)["area"], 128 - math.pi)
        self.assertAlmostEqual(cross_section(shape, "z", -10)["area"], 128)
        for deep in (9, 22, 1e150):
            through = model.build(overrides={depth: deep})
            self.assertAlmostEqual(measure(through)["volume"], (128 - math.pi) * 9)

    def test_missed_repeated_tangent_and_empty_result(self):
        model = Model()
        plate = model.box("plate", 10, 10, 8)
        bore = model.hole("bore", plate, 4)
        for id, source, x, diameter in (("outside", plate, 20, 4), ("tangent", plate, 7, 4),
                                        ("repeated", bore, 0, 4), ("inside", bore, 0, 3)):
            model.hole(id, source, diameter, x=x)
            with self.subTest(id=id), self.assertRaisesRegex(ValueError, id + ".*未切除材料"):
                model.build(id)
        model.hole("empty", plate, 30)
        with self.assertRaisesRegex(ValueError, "empty.*没有剩余实体"):
            model.build()
        self.assertAlmostEqual(measure(model.build(plate))["volume"], 800)

    def test_intersecting_edge_and_disconnected_stock(self):
        model = Model()
        plate = model.box("plate", 10, 6, 4)
        row = model.linear_pattern("row", plate, 2, dx=20)
        model.hole("notch", row, 4, x=5)
        result = measure(model.build())
        self.assertEqual(result["solids"], 2)
        self.assertAlmostEqual(result["volume"], 480 - 8 * math.pi)
        model.hole("remove_one", row, 15)
        remaining = measure(model.build())
        self.assertEqual(remaining["solids"], 1)
        self.assertAlmostEqual(remaining["volume"], 240)
        self.assertEqual(remaining["bounds"][0][0], 15)

    def test_rejects_invalid_depth_diameter_coordinates_and_sketch(self):
        for diameter, kwargs in [(0, {}), (-2, {}), (True, {}), ("unknown", {}),
                                 (4, {"depth": 0}), (4, {"depth": -1}), (4, {"depth": False}),
                                 (4, {"x": None}), (4, {"y": math.inf})]:
            model = Model()
            plate = model.box("plate", 10, 10, 10)
            with self.subTest(diameter=diameter, kwargs=kwargs), self.assertRaisesRegex(ValueError, "invalid"):
                model.hole("invalid", plate, diameter, **kwargs)
                model.build()
        sketch = model.circle("sketch", 4)
        model.hole("needs_solid", sketch, 2)
        with self.assertRaisesRegex(ValueError, "needs_solid.*三维实体"):
            model.build()
