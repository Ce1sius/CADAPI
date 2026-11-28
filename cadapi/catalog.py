"""Built-in parametric examples, shared by the CLI and the local studio."""

from .counterbore import make_counterbore
from .duct import make_duct
from .flange import make_flange
from .grille import make_grille
from .mount import make_mount
from .pulley import make_pulley


EXAMPLES = {
    "flange": make_flange,
    "pulley": make_pulley,
    "mount": make_mount,
    "grille": make_grille,
    "duct": make_duct,
    "counterbore": make_counterbore,
}


def example_documents():
    records = []
    for key, factory in EXAMPLES.items():
        model = factory()
        records.append({"id": key, "name": model.name, "model": model.to_dict()})
    return records
