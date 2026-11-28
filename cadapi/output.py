"""Generate exchange files and an offline viewer from the same evaluated shape."""

import os
from pathlib import Path
from tempfile import TemporaryDirectory

from . import kernel
from .model import Model
from .preview import build_preview, write_preview


def export_model(model: Model, directory, *, overrides=None) -> dict:
    """Write model.json, model.step, model.stl and preview.html. Return measurements."""
    shape, preview = build_preview(model, overrides)
    snapshot = model.to_dict()
    snapshot["parameters"] = preview["parameters"]
    rebuilt = Model.from_dict(snapshot)

    destination = Path(directory)
    destination.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".cad-build-", dir=destination) as temp:
        stage = Path(temp)
        kernel.export_step(shape, str(stage / "model.step"))
        kernel.export_stl(shape, str(stage / "model.stl"))
        rebuilt.save(stage / "model.json")
        write_preview(stage / "preview.html", **preview)
        artifacts = list(stage.iterdir())
        for artifact in artifacts:
            if (destination / artifact.name).is_dir():
                raise IsADirectoryError(destination / artifact.name)
        for artifact in artifacts:
            os.replace(artifact, destination / artifact.name)
    return preview["metrics"]
