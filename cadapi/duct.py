"""Eccentric reducer with a straight inlet collar and a through bore."""

from .model import Model


def make_duct() -> Model:
    model = Model("偏心变径接管")
    height = model.param("height", 40)
    offset = model.param("outlet_offset", 8)
    collar = model.param("collar_height", 8)
    inlet_outer = model.param("inlet_outer_radius", 28)
    outlet_outer = model.param("outlet_outer_radius", 16)
    inlet_inner = model.param("inlet_inner_radius", 24)
    outlet_inner = model.param("outlet_inner_radius", 12)

    def envelope(label, inlet, outlet):
        bottom = model.circle(f"{label}入口", inlet)
        neck = model.translate(f"{label}直段末端", bottom, z=collar)
        top_circle = model.circle(f"{label}出口草图", outlet)
        top = model.translate(f"{label}偏心出口", top_circle, x=offset, z=height)
        return model.loft(f"{label}放样", [bottom, neck, top], ruled=True)

    outer = envelope("外壁", inlet_outer, outlet_outer)
    inner = envelope("内腔", inlet_inner, outlet_inner)
    model.cut("贯通接管", outer, inner)
    return model
