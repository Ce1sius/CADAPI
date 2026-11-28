"""Ventilation grille with one rounded through-slot per pitch of plate width."""

from .model import Model


def make_grille() -> Model:
    part = Model("直线阵列通风格栅")
    count = part.param("slot_count", 6)
    pitch = part.param("pitch", 12)
    thickness = part.param("thickness", 4)
    slot_width = part.param("slot_width", 6)

    cell = part.box("板坯单元", width=pitch, depth=38, height=thickness)
    blank = part.linear_pattern("板坯拼接", cell, count, dx=pitch)
    plate = part.fillet("外框圆角", blank, 3, edges={"parallel": "z"})

    cutter = part.box("槽刀毛坯", width=slot_width, depth=26, height=thickness)
    slot = part.fillet("圆角槽刀", cutter, 2, edges={"parallel": "z"})
    cutters = part.linear_pattern("槽刀阵列", slot, count, dx=pitch)
    part.cut("通风格栅", plate, cutters)
    return part
