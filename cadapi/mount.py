"""Mounting plate with rounded outside corners and three chamfered hole mouths."""

from .model import Model


def make_mount() -> Model:
    part = Model("三孔圆角安装板")
    thickness = part.param("plate_thickness", 10)
    corner = part.param("corner_radius", 8)
    bore = part.param("bore_radius", 10)
    bevel = part.param("chamfer_distance", 1.5)

    outline = part.rectangle("板坯轮廓", width=84, height=48)
    blank = part.extrude("拉伸板坯", outline, thickness)
    rounded = part.fillet("外缘圆角", blank, corner, edges={"parallel": "z"})

    center_tool = part.cylinder("中心孔刀具", bore, thickness)
    plate = part.cut("中心通孔", rounded, center_tool)
    bolt_tool = part.cylinder("安装孔刀具", 4, thickness)
    right_tool = part.translate("右孔定位", bolt_tool, x=27)
    plate = part.cut("右侧通孔", plate, right_tool)
    left_tool = part.rotate("左孔定位", right_tool, "z", 180)
    plate = part.cut("三孔板", plate, left_tool)
    part.chamfer("孔口倒角", plate, bevel, edges={"at": "zmax", "kind": "full_circle"})
    return part
