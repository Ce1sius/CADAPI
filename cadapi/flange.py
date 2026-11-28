"""A two-level flange with a central bore and an adjustable bolt circle."""

from .model import Model


def make_flange() -> Model:
    model = Model("圆周阵列安装法兰")
    count = model.param("bolt_count", 4)
    outer = model.param("outer_radius", 36)
    thickness = model.param("plate_thickness", 8)
    hub_radius = model.param("hub_radius", 18)
    hub_height = model.param("hub_height", 10)
    bore = model.param("bore_radius", 8)
    pitch = model.param("bolt_circle_radius", 27)
    hole = model.param("hole_radius", 3)

    outline = model.circle("outline", outer)
    plate = model.extrude("plate", outline, thickness)
    bore_tool = model.cylinder("plate_bore_tool", bore, thickness)
    plate = model.cut("bored_plate", plate, bore_tool)

    tool = model.cylinder("bolt_tool", hole, thickness)
    first = model.translate("bolt_0", tool, x=pitch)
    cutters = model.circular_pattern("bolt_pattern", first, count, axis="z", degrees=360)
    plate = model.cut("drilled_plate", plate, cutters)

    hub = model.cylinder("hub_blank", hub_radius, hub_height)
    hub_tool = model.cylinder("hub_bore_tool", bore, hub_height)
    ring = model.cut("hub_ring", hub, hub_tool)
    raised = model.translate("raised_hub", ring, z=thickness)
    model.union("flange", plate, raised)
    return model
