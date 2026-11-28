import http.client
import io
import json
import re
import tempfile
import threading
import unittest
from pathlib import Path
from zipfile import ZipFile

from OCP.IFSelect import IFSelect_RetDone
from OCP.STEPControl import STEPControl_Reader

from cadapi import Model, measure
from cadapi.editor import create_server


def embedded_model(html):
    script = re.search(rb'<script id="data" type="application/json">(.*?)</script>', html)
    return json.loads(script.group(1))


class EditorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.model = Model("可调方块")
        width = cls.model.param("width", 6)
        cls.model.cylinder("unused_invalid", -1, 2)
        sketch = cls.model.rectangle("outline", width, 4)
        block = cls.model.extrude("block", sketch, 2)
        cls.model.translate("finished", block, z=1)
        cls.server = create_server(cls.model)
        cls.worker = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.worker.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.worker.join()

    def request(self, method, path, body=None, headers=None):
        connection = http.client.HTTPConnection(*self.server.server_address, timeout=10)
        try:
            connection.request(method, path, body=body, headers=headers or {})
            response = connection.getresponse()
            return response.status, response.headers, response.read()
        finally:
            connection.close()

    def post(self, path, body):
        return self.request("POST", path, json.dumps(body), {"Content-Type": "application/json"})

    def test_page_matches_source_and_rebuild_is_stateless(self):
        status, _, page = self.request("GET", "/")
        self.assertEqual(status, 200)
        initial = embedded_model(page)
        self.assertTrue(initial["live"])
        self.assertEqual(initial["title"], self.model.name)
        self.assertEqual(initial["parameters"], {"width": 6})
        self.assertAlmostEqual(initial["metrics"]["volume"], 48)
        status, _, result = self.post("/api/rebuild", {"overrides": {"width": 10}})
        self.assertEqual(status, 200)
        edited = json.loads(result)
        self.assertTrue(edited["live"])
        self.assertAlmostEqual(edited["metrics"]["volume"], 80)
        self.assertTrue(edited["triangles"] and edited["vertices"])
        self.assertEqual(edited["parameters"], {"width": 10})
        self.assertEqual(self.post("/api/rebuild", {"overrides": {"width": -1}})[0], 422)
        self.assertEqual(json.loads(self.post("/api/rebuild", {"overrides": {}})[2]), initial)
        self.assertEqual(json.loads(self.request("GET", "/api/model")[2]), self.model.to_dict())

    def test_download_carries_matching_editable_model_and_geometry(self):
        status, headers, body = self.post("/api/export", {"overrides": {"width": 9}})
        self.assertEqual(status, 200)
        self.assertEqual(headers.get_content_type(), "application/zip")
        self.assertIn("attachment", headers["Content-Disposition"])
        with ZipFile(io.BytesIO(body)) as archive, tempfile.TemporaryDirectory() as temp:
            self.assertEqual(set(archive.namelist()), {"model.step", "model.stl", "model.json", "preview.html"})
            preview = embedded_model(archive.read("preview.html"))
            self.assertFalse(preview.get("live"))
            self.assertEqual(preview["parameters"], {"width": 9})
            self.assertAlmostEqual(preview["metrics"]["volume"], 72)
            model = Model.from_dict(json.loads(archive.read("model.json")))
            self.assertAlmostEqual(measure(model.build())["volume"], 72)
            step = Path(temp) / "model.step"
            step.write_bytes(archive.read("model.step"))
            reader = STEPControl_Reader()
            self.assertEqual(reader.ReadFile(str(step)), IFSelect_RetDone)
            self.assertGreater(reader.TransferRoots(), 0)
            self.assertAlmostEqual(measure(reader.OneShape())["volume"], 72)

    def test_feature_preview_uses_overrides_and_only_target_dependencies(self):
        for target, solids, volume, area, z_range in [
            ("outline", 0, 0, 40, [0, 0]),
            ("block", 1, 80, 136, [0, 2]),
            ("finished", 1, 80, 136, [1, 3]),
        ]:
            with self.subTest(target=target):
                status, _, body = self.post("/api/feature", {"target": target, "overrides": {"width": 10}})
                self.assertEqual(status, 200)
                data = json.loads(body)
                self.assertEqual(data["target"], target)
                self.assertTrue(data["live"])
                self.assertTrue(data["vertices"] and data["triangles"])
                self.assertEqual(data["parameters"], {"width": 10})
                self.assertEqual(data["features"], self.model.features)
                metrics = data["metrics"]
                self.assertEqual(metrics["solids"], solids)
                self.assertAlmostEqual(metrics["volume"], volume)
                self.assertAlmostEqual(metrics["area"], area)
                self.assertEqual([corner[2] for corner in metrics["bounds"]], z_range)
        status, _, final = self.post("/api/rebuild", {"overrides": {}})
        self.assertEqual(status, 200)
        self.assertAlmostEqual(json.loads(final)["metrics"]["volume"], 48)
        self.assertNotIn("target", json.loads(final))
        self.assertEqual(json.loads(self.request("GET", "/api/model")[2]), self.model.to_dict())

    def test_feature_request_errors_and_full_model_routes(self):
        cases = [
            ("/api/feature", {"overrides": {}}, 400),
            ("/api/feature", {"overrides": {}, "target": None}, 400),
            ("/api/feature", {"overrides": {}, "target": " "}, 400),
            ("/api/feature", {"overrides": {}, "target": "absent"}, 422),
            ("/api/feature", {"overrides": {}, "target": "unused_invalid"}, 422),
            ("/api/feature", {"overrides": {"width": -1}, "target": "outline"}, 422),
            ("/api/export", {"overrides": {}, "target": "outline"}, 400),
            ("/api/rebuild", {"overrides": {}, "target": "block"}, 400),
        ]
        for path, payload, expected in cases:
            with self.subTest(path=path, payload=payload):
                status, _, response = self.post(path, payload)
                self.assertEqual(status, expected)
                self.assertTrue(json.loads(response)["error"])

    def test_errors_are_json_and_invalid_edits_do_not_change_source(self):
        for method, path, body, headers, expected in [
            ("GET", "/missing", None, {}, 404),
            ("GET", "/api/rebuild", None, {}, 405),
            ("POST", "/api/rebuild", "{}", {"Content-Type": "text/plain"}, 415),
            ("POST", "/api/rebuild", "{", {"Content-Type": "application/json"}, 400),
            ("POST", "/api/rebuild", '{"overrides":[]}', {"Content-Type": "application/json"}, 400),
            ("POST", "/api/rebuild", '{"overrides":{"typo":0}}', {"Content-Type": "application/json"}, 422),
            ("POST", "/api/export", '{"overrides":{"width":0}}', {"Content-Type": "application/json"}, 422),
            ("POST", "/api/rebuild", "", {"Content-Type": "application/json", "Content-Length": "2000000"}, 413),
            ("POST", "/api/rebuild", "{}", {"Origin": "https://example.org"}, 403),
        ]:
            with self.subTest(method=method, path=path, body=body):
                status, _, content = self.request(method, path, body, headers)
                self.assertEqual(status, expected)
                self.assertTrue(json.loads(content)["error"])
        self.assertEqual(self.model.parameters, {"width": 6})
