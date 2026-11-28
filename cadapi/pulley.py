"""A turned pulley modeled from one axial section and one full revolution."""

from .model import Model


def make_pulley() -> Model:
    model = Model("V 形槽带轮")
    bore = model.param("bore_radius", 8)
    hub = model.param("hub_radius", 14)
    inner_rim = model.param("rim_inner_radius", 23)
    root = model.param("groove_root_radius", 30)
    outer = model.param("outer_radius", 36)

    # Sketch coordinates are (radius, axial distance). Follow the boundary
    # from the bore to the rim and back, including the V and the recessed web.
    section = model.polygon("axial_section", [
        (bore, -13), (hub, -13), (hub, -4), (inner_rim, -4),
        (inner_rim, -9), (outer, -9), (outer, -6), (root, 0),
        (outer, 6), (outer, 9), (inner_rim, 9), (inner_rim, 4),
        (hub, 4), (hub, 13), (bore, 13),
    ])
    upright = model.rotate("section_xz", section, axis="x", degrees=90)
    model.revolve("pulley", upright, axis="z")
    return model
