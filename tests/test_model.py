import json
import tempfile
import unittest
from pathlib import Path

from cadapi import Model, measure


class ModelTests(unittest.TestCase):
    def test_load_utf8_bom_preserves_unicode_and_duplicate_key_checks(self):
        model = Model("带签名的模型")
        model.box("零件", 3, 4, 5)
        source = json.dumps(model.to_dict(), ensure_ascii=False)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "零件.json"
            path.write_text(source, encoding="utf-8-sig")
            self.assertEqual(Model.load(path).to_dict(), model.to_dict())
            duplicate = '{"version":1,' + source[1:]
            path.write_text(duplicate, encoding="utf-8-sig")
            with self.assertRaisesRegex(ValueError, "duplicate JSON key 'version'"):
                Model.load(path)

    def test_version_one_round_trip_and_rebuild(self):
        model = Model("三角柱")
        side = model.param("边长", 4)
        profile = model.polygon("轮廓", [(0, 0), (side, 0), (0, side)])
        model.extrude("柱体", profile, 7)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "model.json"
            model.save(path)
            document = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(document, {
                "version": 1, "name": "三角柱", "parameters": {"边长": 4},
                "features": [
                    {"id": "轮廓", "op": "polygon", "inputs": [],
                     "args": {"points": [[0, 0], ["边长", 0], [0, "边长"]]}},
                    {"id": "柱体", "op": "extrude", "inputs": ["轮廓"], "args": {"height": 7}},
                ],
            })
            restored = Model.load(path)
        self.assertEqual(restored.to_dict(), model.to_dict())
        self.assertAlmostEqual(measure(restored.build(overrides={side: 8}))["volume"], 224)
        self.assertAlmostEqual(measure(restored.build())["volume"], 56)
        self.assertEqual(restored.to_dict(), document)

    def test_only_target_dependencies_are_evaluated(self):
        model = Model()
        model.cylinder("unrelated", -1, 8)
        profile = model.rectangle("profile", 3, 4)
        model.extrude("solid", profile, 2)
        model.extrude("invalid", profile, 0)
        self.assertAlmostEqual(measure(model.build("solid"))["volume"], 24)
        with self.assertRaisesRegex(ValueError, "invalid"):
            model.build()
        with self.assertRaisesRegex(ValueError, "unknown"):
            model.build("missing")

    def test_rejects_duplicate_ids_and_forward_references(self):
        model = Model()
        model.param("width", 4)
        with self.assertRaises(ValueError):
            model.param("width", 9)
        model.rectangle("profile", "width", 5)
        model.extrude("body", "profile", 2)
        with self.assertRaises(ValueError):
            model.circle("profile", 3)
        with self.assertRaises(ValueError):
            model.circle("new", "undeclared")
        document = model.to_dict()
        document["features"].reverse()
        with self.assertRaisesRegex(ValueError, "profile"):
            Model.from_dict(document)
        self.assertAlmostEqual(measure(model.build())["volume"], 40)

    def test_rejects_invalid_overrides_without_changing_defaults(self):
        model = Model()
        size = model.param("size", 2)
        model.box("cube", size, size, size)
        for overrides in ({"typo": 6}, {size: True}, {size: float("nan")},
                          {size: float("inf")}, {size: "3"}, {size: -1}):
            with self.subTest(overrides=overrides), self.assertRaises(ValueError):
                model.build(overrides=overrides)
        self.assertEqual(model.parameters, {"size": 2})
        self.assertAlmostEqual(measure(model.build())["volume"], 8)

    def test_rejects_unsupported_schema_and_duplicate_json_keys(self):
        model = Model()
        model.circle("disc", 3)
        document = model.to_dict()
        for update in ({"version": 2}, {"version": True}, {"extra": 0},
                       {"features": {}}, {"parameters": []}):
            with self.subTest(update=update), self.assertRaises(ValueError):
                Model.from_dict({**document, **update})
        for update in ({"args": {"diameter": 2}}, {"inputs": ["disc"]}, {"op": "unknown"}):
            feature = {**document["features"][0], **update}
            with self.subTest(update=update), self.assertRaises(ValueError):
                Model.from_dict({**document, "features": [feature]})
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "bad.json"
            path.write_text('{"version": 1, "version": 1, "name": "m", '
                            '"features": [], "parameters": {}}', encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "duplicate"):
                Model.load(path)

    def test_literal_axis_survives_parameter_named_x(self):
        model = Model()
        model.param("x", 99)
        model.box("body", 2, 4, 6)
        model.rotate("turned", "body", axis="x", degrees=90)
        low, high = measure(model.build())["bounds"]
        for actual, expected in zip(low + high, [-1, -6, -2, 1, 0, 2]):
            self.assertAlmostEqual(actual, expected)
