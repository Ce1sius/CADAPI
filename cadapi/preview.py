"""Export a triangulated solid and its measurements as a self-contained HTML file."""

import json
from importlib.resources import files
from pathlib import Path

from . import kernel


def build_preview(model, overrides=None, *, target=None, require_solid=True):
    """Build a part or feature; the workbench may also open unfinished sketches."""
    shape = model.build(target=target, overrides=overrides)
    metrics = kernel.measure(shape)
    if target is None and require_solid and not metrics["solids"]:
        raise ValueError("模型需要三维实体，请先将草图拉伸或旋转成形。")
    vertices, triangles = kernel.mesh(shape)
    data = {
        "title": model.name,
        "vertices": vertices,
        "triangles": triangles,
        "features": model.features,
        "metrics": metrics,
        "parameters": model.parameters | (overrides or {}),
    }
    limits = model.parameter_limits
    if limits:
        data["parameter_limits"] = limits
    if target is not None:
        data["target"] = target
    return shape, data


def render_preview(data):
    """Embed model data in the shared offline and live viewer template."""
    payload = json.dumps(data, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
    # A model name may contain </script>. Escape every opening bracket in JSON
    # so even an HTML parser processing a raw-text script cannot interpret it.
    payload = payload.replace("<", "\\u003c")
    template = files(__package__).joinpath("viewer.html").read_text(encoding="utf-8")
    return template.replace("__MODEL_DATA__", payload)


def write_preview(path, *, title, vertices, triangles, features, metrics, parameters,
                  parameter_limits=None):
    """Write an offline viewer with its geometry and model metadata embedded."""
    data = dict(title=title, vertices=vertices, triangles=triangles, features=features,
                metrics=metrics, parameters=parameters)
    if parameter_limits:
        data["parameter_limits"] = parameter_limits
    destination = Path(path)
    destination.write_text(render_preview(data), encoding="utf-8")
    return destination
