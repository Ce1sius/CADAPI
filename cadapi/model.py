"""Named parameters and an ordered, replayable CAD feature graph."""

import json
import math
import tempfile
from copy import deepcopy
from pathlib import Path


MAX_PATTERN_COUNT = 256

# Operations declare their argument names and number of feature dependencies.
_OPERATIONS = {
    "rectangle": (("width", "height"), 0),
    "circle": (("radius",), 0),
    "polygon": (("points",), 0),
    "extrude": (("height",), 1),
    "revolve": (("axis", "degrees"), 1),
    "loft": (("ruled",), None),
    "box": (("width", "depth", "height"), 0),
    "cylinder": (("radius", "height"), 0),
    "hole": (("diameter", "x", "y", "depth"), 1),
    "translate": (("x", "y", "z"), 1),
    "rotate": (("axis", "degrees"), 1),
    "linear_pattern": (("count", "dx", "dy", "dz"), 1),
    "circular_pattern": (("count", "axis", "degrees"), 1),
    "union": ((), 2),
    "cut": ((), 2),
    "intersect": ((), 2),
    "fillet": (("radius", "edges"), 1),
    "chamfer": (("distance", "edges"), 1),
}


def _name(value, label):
    if not isinstance(value, str) or not value.strip() or value != value.strip():
        raise ValueError(f"{label} must be a nonempty string without outer whitespace")
    return value


def _number(value, label):
    if isinstance(value, bool) or not isinstance(value, (float, int)):
        raise ValueError(f"{label} must be a finite number")
    try:
        if math.isfinite(value):
            return value
    except OverflowError:
        pass
    raise ValueError(f"{label} must be a finite number")


def _keys(obj, required, label):
    if not isinstance(obj, dict):
        raise ValueError(f"{label} must be an object")
    if set(obj) != set(required):
        expected = ", ".join(required) or "(none)"
        raise ValueError(f"{label} expects exactly these keys: {expected}")


def _edge_selector(value, label):
    if isinstance(value, dict) and set(value) == {"parallel"}:
        if value["parallel"] in ("x", "y", "z"):
            return value.copy()
        raise ValueError(f"{label}.parallel must be 'x', 'y' or 'z'")
    _keys(value, ("at", "kind"), label)
    if value["at"] not in ("xmin", "xmax", "ymin", "ymax", "zmin", "zmax"):
        raise ValueError(f"{label}.at must name a world-axis extremum, e.g. 'zmax'")
    if value["kind"] not in ("line", "full_circle"):
        raise ValueError(f"{label}.kind must be 'line' or 'full_circle'")
    return value.copy()


def _json_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON key {key!r}")
        result[key] = value
    return result


def _check_inputs(op, inputs, label):
    arity = _OPERATIONS[op][1]
    if arity is None:
        if not isinstance(inputs, list) or len(inputs) < 2:
            raise ValueError(f"{label} requires at least two ordered profiles")
    elif not isinstance(inputs, list) or len(inputs) != arity:
        raise ValueError(f"{label} requires {arity} input features")


class Model:
    """A parameterized sequence of features, identified by user-defined names.

    Distances are in millimetres and angles in degrees. Methods that add a
    feature return its ID. A dimension can be a number or a parameter name.
    """

    def __init__(self, name="Untitled"):
        self._name = _name(name, "model name")
        self._parameters = {}
        self._features = {}

    @property
    def name(self):
        return self._name

    @property
    def parameters(self):
        return self._parameters.copy()

    @property
    def features(self):
        return deepcopy(list(self._features.values()))

    def param(self, name, value):
        """Declare a parameter and return its name for use in dimensions."""
        _name(name, "parameter name")
        if name in self._parameters:
            raise ValueError(f"duplicate parameter {name!r}")
        self._parameters[name] = _number(value, f"parameter {name!r}")
        return name

    def _dimension(self, value, label):
        if isinstance(value, str):
            if value not in self._parameters:
                raise ValueError(f"{label} references unknown parameter {value!r}")
            return value
        return _number(value, label)

    def _argument(self, op, key, value, label):
        if op == "hole" and key == "depth" and value is None:
            return None
        if key == "ruled":
            if not isinstance(value, bool):
                raise ValueError(f"{label} must be true or false")
            return value
        if key == "edges":
            return _edge_selector(value, label)
        if key == "axis":
            if value not in ("x", "y", "z"):
                raise ValueError(f"{label} must be 'x', 'y' or 'z'")
            return value
        if key != "points":
            return self._dimension(value, label)
        if not isinstance(value, (tuple, list)) or len(value) < 3:
            raise ValueError(f"{label} requires at least three XY points")
        points = []
        for index, point in enumerate(value):
            if not isinstance(point, (tuple, list)) or len(point) != 2:
                raise ValueError(f"{label}[{index}] must contain two coordinates")
            points.append([self._dimension(v, f"{label}[{index}][{i}]")
                           for i, v in enumerate(point)])
        return points

    def _add(self, id, op, args, inputs):
        _name(id, "feature ID")
        if id in self._features:
            raise ValueError(f"duplicate feature ID {id!r}")
        if not isinstance(op, str) or op not in _OPERATIONS:
            raise ValueError(f"feature {id!r} uses unknown operation {op!r}")
        keys, _ = _OPERATIONS[op]
        label = f"feature {id!r} ({op})"
        _keys(args, keys, label + " arguments")
        _check_inputs(op, inputs, label)
        for source in inputs:
            if not isinstance(source, str) or source not in self._features:
                raise ValueError(f"{label} references missing or later feature {source!r}")
        if op == "loft" and len(set(inputs)) != len(inputs):
            raise ValueError(f"{label} requires distinct input profiles")
        args = {k: self._argument(op, k, args[k], f"{label}.{k}") for k in keys}
        self._features[id] = {"id": id, "op": op, "args": args, "inputs": inputs.copy()}
        return id

    def rectangle(self, id, width, height):
        return self._add(id, "rectangle", {"width": width, "height": height}, [])

    def circle(self, id, radius):
        return self._add(id, "circle", {"radius": radius}, [])

    def polygon(self, id, points):
        return self._add(id, "polygon", {"points": points}, [])

    def extrude(self, id, profile, height):
        return self._add(id, "extrude", {"height": height}, [profile])

    def revolve(self, id, profile, axis, degrees=360):
        """Sweep a planar profile about a world axis lying in its plane."""
        return self._add(id, "revolve", {"axis": axis, "degrees": degrees}, [profile])

    def loft(self, id, profiles, *, ruled=False):
        """Join simple closed profiles on successive parallel planes into a solid.

        With ruled=True each adjacent pair is joined by straight generators.
        With ruled=False the kernel interpolates smoothly through the sections.
        """
        inputs = list(profiles) if isinstance(profiles, tuple) else profiles
        return self._add(id, "loft", {"ruled": ruled}, inputs)

    def box(self, id, width, depth, height):
        return self._add(id, "box", {"width": width, "depth": depth, "height": height}, [])

    def cylinder(self, id, radius, height):
        return self._add(id, "cylinder", {"radius": radius, "height": height}, [])

    def hole(self, id, source, diameter, *, x=0, y=0, depth=None):
        """Drill toward -Z at world (x, y) from the input solid's highest Z.

        Omit depth to drill through the full height on each rebuild. A positive
        depth sets the distance from that same top plane to the flat bottom.
        """
        return self._add(id, "hole", {"diameter": diameter, "x": x, "y": y, "depth": depth}, [source])

    def translate(self, id, source, x=0, y=0, z=0):
        return self._add(id, "translate", {"x": x, "y": y, "z": z}, [source])

    def rotate(self, id, source, axis, degrees):
        return self._add(id, "rotate", {"axis": axis, "degrees": degrees}, [source])

    def linear_pattern(self, id, source, count, *, dx=0, dy=0, dz=0):
        """Repeat a solid at a constant displacement. Count includes the original."""
        return self._add(id, "linear_pattern", {"count": count, "dx": dx, "dy": dy, "dz": dz}, [source])

    def circular_pattern(self, id, source, count, *, axis="z", degrees=360):
        """Repeat about a world axis. A partial arc includes both endpoints."""
        return self._add(id, "circular_pattern", {"count": count, "axis": axis, "degrees": degrees}, [source])

    def union(self, id, left, right):
        return self._add(id, "union", {}, [left, right])

    def cut(self, id, left, right):
        return self._add(id, "cut", {}, [left, right])

    def intersect(self, id, left, right):
        return self._add(id, "intersect", {}, [left, right])

    def fillet(self, id, source, radius, *, edges):
        """Round sharp edges selected on the source's current geometry."""
        return self._add(id, "fillet", {"radius": radius, "edges": edges}, [source])

    def chamfer(self, id, source, distance, *, edges):
        """Chamfer selected sharp edges with equal setbacks on adjacent faces."""
        return self._add(id, "chamfer", {"distance": distance, "edges": edges}, [source])

    def _required_ids(self, target):
        needed = set()
        pending = [target]
        while pending:
            current = pending.pop()
            if current not in needed:
                needed.add(current)
                pending.extend(self._features[current]["inputs"])
        return needed

    @property
    def parameter_limits(self):
        """Input limits implied by pattern counts in the finished part."""
        limits = {}
        if self._features:
            for id in self._required_ids(next(reversed(self._features))):
                feature = self._features[id]
                if feature["op"] in ("linear_pattern", "circular_pattern"):
                    count = feature["args"]["count"]
                    if isinstance(count, str):
                        limits[count] = {"min": 1, "max": MAX_PATTERN_COUNT, "step": 1}
        return limits

    def build(self, target=None, overrides=None):
        """Build a target and its dependencies using optional temporary dimensions."""
        if not self._features:
            raise ValueError("the model has no features to build")
        if target is None:
            target = next(reversed(self._features))
        if not isinstance(target, str) or target not in self._features:
            raise ValueError(f"unknown target feature {target!r}")
        parameters = self.parameters
        if overrides is not None:
            if not isinstance(overrides, dict):
                raise ValueError("parameter overrides must be an object")
            for key, value in overrides.items():
                if key not in parameters:
                    raise ValueError(f"unknown parameter override {key!r}")
                parameters[key] = _number(value, f"parameter override {key!r}")

        needed = self._required_ids(target)

        def resolve(value):
            if isinstance(value, list):
                return [resolve(item) for item in value]
            return parameters[value] if isinstance(value, str) else value

        from .kernel import evaluate

        shapes = {}
        for id, feat in self._features.items():
            if id not in needed:
                continue
            args = {k: v if k == "axis" else resolve(v) for k, v in feat["args"].items()}
            inputs = [shapes[key] for key in feat["inputs"]]
            try:
                shapes[id] = evaluate(feat["op"], args, inputs)
            except Exception as exc:
                raise ValueError(f"feature {id!r} ({feat['op']}): {exc}") from exc
        return shapes[target]

    def to_dict(self):
        return {"version": 1, "name": self.name, "parameters": self.parameters,
                "features": self.features}

    @classmethod
    def from_dict(cls, data):
        _keys(data, ("version", "name", "parameters", "features"), "model")
        if type(data["version"]) is not int or data["version"] != 1:
            raise ValueError(f"unsupported model version {data['version']!r}")
        model = cls(data["name"])
        if not isinstance(data["parameters"], dict):
            raise ValueError("parameters must be an object")
        for name, value in data["parameters"].items():
            model.param(name, value)
        if not isinstance(data["features"], list):
            raise ValueError("features must be an ordered array")
        for index, feature in enumerate(data["features"]):
            _keys(feature, ("id", "op", "args", "inputs"), f"features[{index}]")
            model._add(**feature)
        return model

    def save(self, path):
        """Save a complete JSON document with an atomic file replacement."""
        path = Path(path)
        payload = json.dumps(self.to_dict(), ensure_ascii=False, indent=2, allow_nan=False)
        temp = tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False)
        temp_path = Path(temp.name)
        try:
            with temp:
                temp.write(payload + "\n")
            temp_path.replace(path)
        finally:
            temp_path.unlink(missing_ok=True)

    @classmethod
    def load(cls, path):
        with Path(path).open(encoding="utf-8-sig") as stream:
            return cls.from_dict(json.load(stream, object_pairs_hook=_json_object))
