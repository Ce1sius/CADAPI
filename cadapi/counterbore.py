"""Rounded locating plate with two flat-bottom counterbores, in millimetres."""

from .model import Model


def make_counterbore() -> Model:
    part = Model("双沉孔定位板")
    thickness = part.param("plate_thickness", 12)
    drill = part.param("bore_diameter", 8)
    seat = part.param("seat_diameter", 16)
    depth = part.param("seat_depth", 4)
    left_x = part.param("left_x", -24)
    right_x = part.param("right_x", 24)

    blank = part.box("板坯", width=80, depth=50, height=thickness)
    plate = part.fillet("圆角板坯", blank, radius=4, edges={"parallel": "z"})
    for side, x in (("左", left_x), ("右", right_x)):
        plate = part.hole(side + "通孔", plate, drill, x=x)
        plate = part.hole(side + "沉孔", plate, seat, x=x, depth=depth)
    return part
