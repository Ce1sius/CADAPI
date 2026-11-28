import json
import math
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from OCP.BRepClass3d import BRepClass3d_SolidClassifier
from OCP.IFSelect import IFSelect_RetDone
from OCP.RWStl import RWStl
from OCP.STEPControl import STEPControl_Reader
from OCP.TopAbs import TopAbs_IN, TopAbs_OUT
from OCP.gp import gp_Pnt

from cadapi import Model, export_model, measure
from cadapi.flange import make_flange


def design_volume(hole_radius, thickness=8, count=4):
    plate = (36**2 - 8**2 - count * hole_radius**2) * thickness
    hub = (18**2 - 8**2) * 10
    return math.pi * (plate + hub)


class FlangeTests(unittest.TestCase):
    def test_through_holes_hub_and_parameter_changes(self):
        flange = make_flange()
        solid = flange.build()
        data = measure(solid)
        self.assertEqual(data["solids"], 1)
        self.assertEqual(data["bounds"], [[-36, -36, 0], [36, 36, 18]])
        self.assertAlmostEqual(data["volume"], design_volume(3), places=6)
        for x, y, z, expected in [
            (0, 0, 15, TopAbs_OUT), (0, 0, 4, TopAbs_OUT),
            (27, 0, 4, TopAbs_OUT), (-27, 0, 4, TopAbs_OUT),
            (0, 27, 4, TopAbs_OUT), (0, -27, 4, TopAbs_OUT),
            (12, 0, 15, TopAbs_IN), (20, 0, 4, TopAbs_IN), (20, 0, 15, TopAbs_OUT),
        ]:
            with self.subTest(point=(x, y, z)):
                classifier = BRepClass3d_SolidClassifier(solid, gp_Pnt(x, y, z), 1e-7)
                self.assertEqual(classifier.State(), expected)
        thicker = measure(flange.build(overrides={"plate_thickness": 12, "hole_radius": 4}))
        self.assertAlmostEqual(thicker["volume"], design_volume(4, 12), places=6)
        self.assertAlmostEqual(thicker["bounds"][1][2], 22)

    def test_six_holes_are_evenly_spaced_and_cut_two_extra_volumes(self):
        flange = make_flange()
        solid = flange.build(overrides={"bolt_count": 6})
        extra_volume = measure(flange.build())["volume"] - measure(solid)["volume"]
        self.assertAlmostEqual(extra_volume, 2 * math.pi * 3**2 * 8, places=6)
        for degrees in range(0, 360, 30):
            angle = math.radians(degrees)
            hole_or_material = TopAbs_OUT if degrees % 60 == 0 else TopAbs_IN
            with self.subTest(degrees=degrees):
                point = gp_Pnt(27 * math.cos(angle), 27 * math.sin(angle), 4)
                self.assertEqual(BRepClass3d_SolidClassifier(solid, point, 1e-7).State(), hole_or_material)

    def test_export_reload_and_inspect(self):
        with tempfile.TemporaryDirectory() as temp:
            directory = Path(temp)
            overrides = {"hole_radius": 4, "bolt_count": 6}
            expected = design_volume(4, count=6)
            metrics = export_model(make_flange(), directory, overrides=overrides)
            self.assertAlmostEqual(metrics["volume"], expected, places=6)

            step = STEPControl_Reader()
            self.assertEqual(step.ReadFile(str(directory / "model.step")), IFSelect_RetDone)
            self.assertGreater(step.TransferRoots(), 0)
            restored = measure(step.OneShape())
            self.assertEqual(restored["solids"], 1)
            self.assertAlmostEqual(restored["volume"], expected, places=5)

            stl = RWStl.ReadFile_s(str(directory / "model.stl"))
            self.assertIsNotNone(stl)
            self.assertGreater(stl.NbTriangles(), 0)
            zs = [stl.Node(i).Z() for i in range(1, stl.NbNodes() + 1)]
            self.assertEqual((min(zs), max(zs)), (0, 18))

            saved_model = directory / "model.json"
            loaded = Model.load(saved_model)
            self.assertEqual(loaded.parameters["hole_radius"], 4)
            self.assertEqual(loaded.parameters["bolt_count"], 6)
            self.assertEqual(measure(loaded.build("bolt_pattern"))["solids"], 6)
            report = subprocess.run(
                [sys.executable, "-m", "cadapi", "inspect", str(saved_model)],
                capture_output=True, text=True, check=True,
            )
            self.assertAlmostEqual(json.loads(report.stdout)["volume"], expected, places=6)
            self.assertIn("圆周阵列安装法兰", (directory / "preview.html").read_text(encoding="utf-8"))

    def test_invalid_rebuild_preserves_previous_output(self):
        with tempfile.TemporaryDirectory() as temp:
            directory = Path(temp)
            export_model(make_flange(), directory)
            originals = {p.name: p.read_bytes() for p in directory.iterdir()}
            with self.assertRaises(ValueError):
                export_model(make_flange(), directory, overrides={"hole_radius": -1})
            self.assertEqual(originals, {p.name: p.read_bytes() for p in directory.iterdir()})
