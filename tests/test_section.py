import math
import unittest

from OCP.BRep import BRep_Builder
from OCP.TopoDS import TopoDS_Compound

from cadapi import Model
from cadapi.duct import make_duct
from cadapi.flange import make_flange
from cadapi.section import cross_section


def polygon_area(points):
    edges = zip(points, points[1:] + points[:1])
    return abs(sum(a[0] * b[1] - b[0] * a[1] for a, b in edges)) / 2


class SectionTests(unittest.TestCase):
    def test_world_axes_and_oriented_polygon(self):
        model = Model()
        block = model.box("block", 10, 6, 8)
        model.translate("moved", block, x=20, y=-10, z=3)
        shape = model.build()
        for axis, pos, axes, bounds, area, perimeter in (
            ("x", 21, ["y", "z"], [[-13, 3], [-7, 11]], 48, 28),
            ("y", -11, ["x", "z"], [[15, 3], [25, 11]], 80, 36),
            ("z", 5, ["x", "y"], [[15, -13], [25, -7]], 60, 32),
        ):
            with self.subTest(axis=axis):
                section = cross_section(shape, axis, pos)
                self.assertEqual((section["axis"], section["position"]), (axis, pos))
                self.assertEqual(section["axes"], axes)
                self.assertEqual(section["bounds"], bounds)
                self.assertAlmostEqual(section["area"], area)
                self.assertAlmostEqual(section["perimeter"], perimeter)
                self.assertEqual(len(section["regions"]), 1)
                region = section["regions"][0]
                self.assertEqual(region["holes"], [])
                self.assertEqual(len(region["outer"]), 4)
                self.assertEqual(polygon_area(region["outer"]), area)

    def test_flange_step_contains_all_six_bolt_holes_and_no_hub_seam(self):
        shape = make_flange().build(overrides={"bolt_count": 6})
        for z in (0, 4, 8):
            with self.subTest(z=z):
                section = cross_section(shape, "z", z)
                self.assertAlmostEqual(section["area"], math.pi * (36**2 - 8**2 - 6 * 3**2))
                self.assertAlmostEqual(section["perimeter"], 2 * math.pi * (36 + 8 + 6 * 3))
                self.assertEqual(len(section["regions"]), 1)
                region = section["regions"][0]
                self.assertEqual(len(region["holes"]), 7)
                sampled = polygon_area(region["outer"]) - sum(map(polygon_area, region["holes"]))
                self.assertAlmostEqual(sampled / section["area"], 1, delta=0.003)

    def test_eccentric_duct_midway_between_loft_stations(self):
        section = cross_section(make_duct().build(), "z", 24)
        self.assertAlmostEqual(section["area"], math.pi * (22**2 - 18**2), delta=2e-6)
        self.assertAlmostEqual(section["perimeter"], 2 * math.pi * (22 + 18), delta=2e-6)
        self.assertEqual(len(section["regions"]), 1)
        self.assertEqual(len(section["regions"][0]["holes"]), 1)
        for got, want in zip(sum(section["bounds"], []), [-18, -22, 26, 22]):
            self.assertAlmostEqual(got, want, delta=1e-6)

    def test_disconnected_solids_keep_separate_regions(self):
        model = Model()
        block = model.box("block", 6, 2, 8)
        model.linear_pattern("three", block, 3, dx=10)
        section = cross_section(model.build(), "z", 3)
        self.assertEqual(len(section["regions"]), 3)
        self.assertEqual(sorted(polygon_area(r["outer"]) for r in section["regions"]), [12] * 3)
        self.assertAlmostEqual(section["area"], 36)
        self.assertAlmostEqual(section["perimeter"], 48)
        self.assertEqual(section["bounds"], [[-3, -1], [23, 1]])

    def test_touching_and_overlapping_pattern_seams_do_not_count(self):
        for dx in (3, 6):
            for dz in (0, 8):
                with self.subTest(dx=dx, dz=dz):
                    model = Model()
                    block = model.box("block", 6, 2, 8)
                    model.linear_pattern("pattern", block, 2, dx=dx, dz=dz)
                    section = cross_section(model.build(), "z", 8)
                    self.assertEqual(len(section["regions"]), 1)
                    self.assertAlmostEqual(section["area"], 2 * (6 + dx))
                    self.assertAlmostEqual(section["perimeter"], 2 * (8 + dx))

    def test_overlapping_compound_uses_physical_material_union(self):
        model = Model()
        model.box("block", 6, 2, 8)
        model.translate("offset", "block", x=3)
        compound, builder = TopoDS_Compound(), BRep_Builder()
        builder.MakeCompound(compound)
        for name in ("block", "offset"):
            builder.Add(compound, model.build(name))
        for pos in (0, 4, 8):
            section = cross_section(compound, "z", pos)
            self.assertEqual(len(section["regions"]), 1)
            self.assertAlmostEqual(section["area"], 18)
            self.assertAlmostEqual(section["perimeter"], 22)

    def test_tangent_line_outside_and_end_face(self):
        model = Model()
        model.cylinder("cylinder", 3, 8)
        shape = model.build()
        for axis, pos in (("x", 3), ("z", -0.1), ("z", 1e200)):
            with self.subTest(axis=axis, position=pos):
                section = cross_section(shape, axis, pos)
                self.assertEqual(section["regions"], [])
                self.assertEqual((section["area"], section["perimeter"]), (0, 0))
                self.assertIsNone(section["bounds"])
        for pos in (0, 8):
            self.assertAlmostEqual(cross_section(shape, "z", pos)["area"], 9 * math.pi)

    def test_accepts_only_solid_finite_coordinate_and_world_axis(self):
        model = Model()
        model.rectangle("sketch", 2, 4)
        model.extrude("block", "sketch", 8)
        shape = model.build()
        for axis, pos in ((None, 1), ("u", 1), ([], 1), ("z", True), ("z", "2"),
                          ("z", math.nan), ("z", math.inf), ("z", 10**400)):
            with self.subTest(axis=axis, coordinate=pos), self.assertRaises(ValueError):
                cross_section(shape, axis, pos)
        for invalid in (model.build("sketch"), None):
            with self.assertRaisesRegex(ValueError, "实体"):
                cross_section(invalid, "z", 1)
