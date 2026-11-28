"""Geometry invariants that a rendered picture alone cannot verify."""

import math
import unittest

from cadapi.kernel import evaluate, measure, mesh


def box():
    return evaluate("box", {"width": 2, "depth": 2, "height": 2}, [])


def translated(shape, x=0, y=0, z=0):
    return evaluate("translate", {"x": x, "y": y, "z": z}, [shape])


class KernelTests(unittest.TestCase):
    def test_analytic_properties_and_negative_extrusion(self):
        circle = evaluate("circle", {"radius": 3}, [])
        self.assertAlmostEqual(measure(circle)["area"], 9 * math.pi)
        self.assertEqual(measure(circle)["volume"], 0)
        solid = evaluate("extrude", {"height": -5}, [circle])
        props = measure(solid)
        self.assertAlmostEqual(props["volume"], 45 * math.pi)
        self.assertAlmostEqual(props["area"], 48 * math.pi)
        self.assertEqual(props["bounds"], [[-3, -3, -5], [3, 3, 0]])

    def test_concave_polygon_with_explicit_closing_point(self):
        outline = [[0, 0], [4, 0], [4, 1], [1, 1], [1, 4], [0, 4], [0, 0]]
        for points in (outline, list(reversed(outline))):
            with self.subTest(points=points):
                profile = evaluate("polygon", {"points": points}, [])
                self.assertAlmostEqual(measure(profile)["area"], 7)
                solid = evaluate("extrude", {"height": 2}, [profile])
                self.assertAlmostEqual(measure(solid)["volume"], 14)

    def test_self_crossing_degenerate_and_overlapping_profiles(self):
        for points in (
            [[0, 0], [1, 1], [0, 1], [1, 0]],
            [[0, 0], [1, 1], [2, 2]],
            [[0, 0], [4, 0], [2, 0], [2, 2]],
            [[0, 0], [0, 0], [1, 0], [1, 1]],
        ):
            with self.subTest(points=points), self.assertRaises(ValueError):
                evaluate("polygon", {"points": points}, [])

    def test_two_body_union_and_empty_results(self):
        first = box()
        second = translated(first, x=3)
        both = evaluate("union", {}, [first, second])
        self.assertEqual(measure(both)["solids"], 2)
        self.assertAlmostEqual(measure(both)["volume"], 16)
        overlap = translated(first, x=1)
        self.assertAlmostEqual(measure(evaluate("intersect", {}, [first, overlap]))["volume"], 4)
        self.assertAlmostEqual(measure(evaluate("cut", {}, [first, overlap]))["volume"], 4)
        for op, right in (("intersect", second), ("intersect", translated(first, x=2)), ("cut", first)):
            with self.subTest(op=op), self.assertRaises(ValueError):
                evaluate(op, {}, [first, right])

    def test_reject_invalid_extrusion_and_boolean_operands(self):
        profile = evaluate("rectangle", {"width": 3, "height": 4}, [])
        vertical = evaluate("rotate", {"axis": "y", "degrees": 90}, [profile])
        for invalid in (vertical, box()):
            with self.assertRaises(ValueError):
                evaluate("extrude", {"height": 2}, [invalid])
        with self.assertRaises(ValueError):
            evaluate("union", {}, [profile, box()])
        for bad in (0, -1, math.nan, math.inf, True):
            with self.subTest(radius=bad), self.assertRaises(ValueError):
                evaluate("circle", {"radius": bad}, [])

    def test_mesh_uses_face_orientation_and_world_coordinates(self):
        solid = evaluate("rotate", {"axis": "y", "degrees": -20}, [box()])
        solid = translated(solid, x=4, y=2, z=-11)
        vertices, triangles = mesh(solid)
        props = measure(solid)
        for axis in range(3):
            values = [point[axis] for point in vertices]
            self.assertAlmostEqual(min(values), props["bounds"][0][axis])
            self.assertAlmostEqual(max(values), props["bounds"][1][axis])
        # For a closed, outward-wound triangle mesh, signed tetrahedral
        # volumes sum to the enclosed volume even when the origin lies outside.
        volume = 0.0
        for triangle in triangles:
            a, b, c = (vertices[index] for index in triangle)
            volume += (
                a[0] * (b[1] * c[2] - b[2] * c[1])
                + a[1] * (b[2] * c[0] - b[0] * c[2])
                + a[2] * (b[0] * c[1] - b[1] * c[0])
            ) / 6
        self.assertAlmostEqual(volume, props["volume"])


if __name__ == "__main__":
    unittest.main()
