import http.client
import io
import json
import math
import re
import tempfile
import threading
import unittest
from importlib.resources import files
from pathlib import Path
from xml.etree import ElementTree
from zipfile import ZipFile

from OCP.IFSelect import IFSelect_RetDone
from OCP.STEPControl import STEPControl_Reader

from cadapi import Model, measure
from cadapi.editor import create_server


def block(name, width):
    model = Model(name)
    width = model.param("width", width)
    model.box("block", width, 3, 2)
    return model


class StudioTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.seed = block("启动模型", 4)
        cls.server = create_server(cls.seed, studio=True)
        cls.worker = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.worker.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.worker.join()

    def request(self, path, payload=None):
        connection = http.client.HTTPConnection(*self.server.server_address, timeout=10)
        try:
            if payload is None:
                connection.request("GET", path)
            else:
                connection.request("POST", path, json.dumps(payload), {"Content-Type": "application/json"})
            response = connection.getresponse()
            return response.status, response.headers.get_content_type(), response.read()
        finally:
            connection.close()

    def test_studio_and_example_catalog(self):
        status, mime, page = self.request("/")
        self.assertEqual((status, mime), (200, "text/html"))
        self.assertEqual(page, files("cadapi").joinpath("studio.html").read_bytes())
        status, mime, history = self.request("/studio-history.js")
        self.assertEqual((status, mime), (200, "text/javascript"))
        self.assertEqual(history, files("cadapi").joinpath("history.js").read_bytes())
        status, _, response = self.request("/api/examples")
        self.assertEqual(status, 200)
        examples = json.loads(response)["examples"]
        self.assertEqual({entry["id"] for entry in examples},
                         {"flange", "grille", "pulley", "mount", "duct", "counterbore"})
        for entry in examples:
            with self.subTest(example=entry["id"]):
                model = Model.from_dict(entry["model"])
                self.assertEqual(model.name, entry["name"])
                self.assertGreater(measure(model.build())["volume"], 0)

    def test_counterbore_follows_thickness_in_section_and_step_export(self):
        from cadapi.catalog import EXAMPLES
        from cadapi import cross_section

        model = EXAMPLES["counterbore"]().to_dict()
        area = 80 * 50 - (4 - math.pi) * 4**2
        request = {"model": model, "overrides": {}, "axis": "z", "position": 10}
        for thickness, radius in ((12, 8), (18, 4)):
            request["overrides"] = {"plate_thickness": thickness}
            status, _, response = self.request("/api/section", request)
            self.assertEqual(status, 200)
            section = json.loads(response)
            self.assertEqual(len(section["regions"][0]["holes"]), 2)
            self.assertAlmostEqual(section["area"], area - 2 * math.pi * radius**2)
        status, _, data = self.request("/api/export", {"model": model, "overrides": request["overrides"]})
        self.assertEqual(status, 200)
        with tempfile.TemporaryDirectory() as folder, ZipFile(io.BytesIO(data)) as package:
            doc = json.loads(package.read("model.json"))
            self.assertEqual(doc["parameters"]["plate_thickness"], 18)
            self.assertEqual(doc["features"], model["features"])
            step = Path(folder) / "plate.step"
            step.write_bytes(package.read("model.step"))
            reader = STEPControl_Reader()
            self.assertEqual(reader.ReadFile(str(step)), IFSelect_RetDone)
            self.assertGreater(reader.TransferRoots(), 0)
            solid = reader.OneShape()
            expected = (area - 2 * math.pi * 4**2) * 18 - 2 * math.pi * (8**2 - 4**2) * 4
            self.assertAlmostEqual(measure(solid)["volume"], expected, places=6)
            self.assertAlmostEqual(cross_section(solid, "z", 16)["area"], area - 2 * math.pi * 8**2)

    def test_inline_models_are_independent_across_open_rebuild_feature_and_export(self):
        doc_a = block("零件 A", 5).to_dict()
        doc_b = block("零件 B", 10).to_dict()
        for doc in (doc_a, doc_b):
            status, mime, html = self.request("/api/open", {"model": doc})
            self.assertEqual((status, mime), (200, "text/html"))
            match = re.search(rb'<script id="data" type="application/json">(.*?)</script>', html, re.DOTALL)
            data = json.loads(match.group(1))
            self.assertTrue(data["live"] and data["embedded"])
            self.assertEqual(data["source_model"], doc)
        for doc, width in ((doc_b, 11), (doc_a, 6)):
            status, _, response = self.request("/api/rebuild", {"model": doc, "overrides": {"width": width}})
            self.assertEqual(status, 200)
            self.assertEqual(json.loads(response)["title"], doc["name"])
            self.assertAlmostEqual(json.loads(response)["metrics"]["volume"], width * 6)
        status, _, response = self.request("/api/feature", {
            "model": doc_b, "target": "block", "overrides": {"width": 17}
        })
        self.assertEqual(status, 200)
        self.assertAlmostEqual(json.loads(response)["metrics"]["volume"], 102)
        status, mime, data = self.request("/api/export", {"model": doc_a, "overrides": {"width": 7}})
        self.assertEqual((status, mime), (200, "application/zip"))
        with ZipFile(io.BytesIO(data)) as package:
            self.assertEqual(set(package.namelist()), {"model.json", "model.step", "model.stl", "preview.html"})
            exported = Model.from_dict(json.loads(package.read("model.json")))
            self.assertEqual(exported.name, doc_a["name"])
            self.assertAlmostEqual(measure(exported.build())["volume"], 42)
            with tempfile.TemporaryDirectory() as tmp:
                step = Path(tmp) / "inline.step"
                step.write_bytes(package.read("model.step"))
                reader = STEPControl_Reader()
                self.assertEqual(reader.ReadFile(str(step)), IFSelect_RetDone)
                self.assertGreater(reader.TransferRoots(), 0)
                self.assertAlmostEqual(measure(reader.OneShape())["volume"], 42)
        self.assertEqual(json.loads(self.request("/api/model")[2]), self.seed.to_dict())
        self.assertAlmostEqual(json.loads(self.request("/api/rebuild", {"overrides": {}})[2])["metrics"]["volume"], 24)

    def test_finished_shape_and_request_validation(self):
        invalid = block("几何错误", -1).to_dict()
        for path, body, expected in [
            ("/api/open", {"model": []}, 400), ("/api/open", {}, 400),
            ("/api/open", {"model": invalid, "overrides": {}}, 400),
            ("/api/open", {"model": {"version": 8}}, 422),
            ("/api/open", {"model": invalid}, 422),
            ("/api/feature", {"model": invalid, "overrides": {}, "target": " "}, 400),
            ("/api/export", {"model": invalid, "overrides": {}}, 422),
        ]:
            with self.subTest(path=path, expected=expected):
                status, mime, data = self.request(path, body)
                self.assertEqual((status, mime), (expected, "application/json"))
                self.assertTrue(json.loads(data)["error"])
        status, _, data = self.request("/api/open", {"model": invalid})
        self.assertIn("block", json.loads(data)["error"])
        self.assertEqual(json.loads(self.request("/api/model")[2]), self.seed.to_dict())

    def test_inline_sketch_can_be_opened_resized_and_then_extruded(self):
        model = Model("矩形草图")
        side = model.param("width", 8)
        outline = model.rectangle("outline", side, 3)
        doc = model.to_dict()
        status, mime, html = self.request("/api/open", {"model": doc})
        self.assertEqual((status, mime), (200, "text/html"))
        data = json.loads(re.search(rb'<script id="data" type="application/json">(.*?)</script>',
                                    html, re.DOTALL).group(1))
        self.assertEqual(data["source_model"], doc)
        self.assertEqual(data["metrics"]["solids"], 0)
        self.assertAlmostEqual(data["metrics"]["area"], 24)
        self.assertTrue(data["vertices"] and data["triangles"])
        edited = {"model": doc, "overrides": {"width": 10}}
        status, _, response = self.request("/api/rebuild", edited)
        self.assertEqual(status, 200)
        self.assertAlmostEqual(json.loads(response)["metrics"]["area"], 30)
        self.assertEqual(self.request("/api/export", edited)[0], 422)
        self.assertEqual(self.request("/api/open", {"model": Model().to_dict()})[0], 422)
        model.extrude("finished", outline, 5)
        status, _, response = self.request("/api/rebuild", dict(edited, model=model.to_dict()))
        self.assertEqual(status, 200)
        self.assertAlmostEqual(json.loads(response)["metrics"]["volume"], 150)

    def test_nested_patterns_are_limited_on_the_requested_dependency_path(self):
        model = block("多行小方块", 1)
        count = model.param("count", 2)
        row = model.linear_pattern("row", "block", count, dx=3)
        model.linear_pattern("grid", row, count, dy=4)
        doc = model.to_dict()
        body = {"model": doc, "overrides": {"count": 65}}
        status, _, response = self.request("/api/rebuild", body)
        self.assertEqual(status, 422)
        self.assertIn("grid", json.loads(response)["error"])
        status, _, response = self.request("/api/feature", dict(body, target="block"))
        self.assertEqual(status, 200)
        self.assertAlmostEqual(json.loads(response)["metrics"]["volume"], 6)
        status, _, response = self.request("/api/rebuild", dict(body, overrides={"count": 3}))
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(response)["metrics"]["solids"], 9)

    def test_section_tracks_inline_parameters_history_and_model_switches(self):
        model = Model("孔板")
        model.param("width", 8)
        model.rectangle("outline", "width", 4)
        model.extrude("blank", "outline", 2)
        model.cylinder("tool", 1, 2)
        model.cut("plate", "blank", "tool")
        body = {"model": model.to_dict(), "axis": "z", "position": 1, "overrides": {"width": 10}}
        status, mime, raw = self.request("/api/section", body)
        self.assertEqual((status, mime), (200, "application/json"))
        self.assertEqual(len(json.loads(raw)["regions"][0]["holes"]), 1)
        before = dict(body, target="blank")
        self.assertAlmostEqual(json.loads(self.request("/api/section", before)[2])["area"], 40)
        changed = dict(before, overrides={"width": 6})
        self.assertAlmostEqual(json.loads(self.request("/api/section", changed)[2])["area"], 24)
        status, mime, raw = self.request("/api/section.svg", changed)
        self.assertEqual((status, mime), (200, "image/svg+xml"))
        self.assertIn("24 mm²", "".join(ElementTree.fromstring(raw).itertext()))
        seed = {"axis": "z", "position": 1, "overrides": {}}
        self.assertAlmostEqual(json.loads(self.request("/api/section", seed)[2])["area"], 12)
        for bad, expected in ((dict(before, target="outline"), 422), (dict(before, axis=[]), 422),
                              (dict(changed, overrides={"width": True}), 422),
                              (dict(changed, target="missing"), 422), (dict(seed, extra=1), 400)):
            self.assertEqual(self.request("/api/section", bad)[0], expected)

    def test_cli_section_and_svg_share_results_and_keep_source(self):
        from contextlib import redirect_stderr, redirect_stdout
        from cadapi.__main__ import main

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            model = block("样件 <A&B>", 6)
            model.save(root / "part.json")
            drawing = root / "drawings" / "part.svg"
            args = ["section", str(root / "part.json"), "--axis", "z", "--position", "1",
                    "--set", "width=9", "--target", "block", "--svg"]
            with redirect_stdout(io.StringIO()) as output:
                self.assertEqual(main([*args, str(drawing)]), 0)
            self.assertEqual(json.loads(output.getvalue())["area"], 27)
            svg = ElementTree.parse(drawing).getroot()
            self.assertIn("样件 <A&B>", "".join(svg.itertext()))
            self.assertIn("27 mm²", "".join(svg.itertext()))
            self.assertIsNotNone(svg.find(".//{http://www.w3.org/2000/svg}path[@fill-rule='evenodd']"))
            with self.assertRaises(SystemExit), redirect_stderr(io.StringIO()):
                main([*args, str(root / "part.json")])
            self.assertEqual(Model.load(root / "part.json").to_dict(), model.to_dict())
