"""Standalone, vector section drawings from an evaluated cross-section."""

from xml.etree import ElementTree as ET


def _dimension(value):
    if value and abs(value) < 0.001:
        return f"{value:.3g}"
    return f"{value:,.3f}".rstrip("0").rstrip(".") if value else "0"


def _xml_text(value):
    # Public model names can include control characters that XML 1.0 excludes.
    return "".join(ch for ch in str(value) if ch in "\t\n\r" or
                   32 <= ord(ch) <= 0xD7FF or 0xE000 <= ord(ch) <= 0xFFFD or
                   0x10000 <= ord(ch) <= 0x10FFFF)


def section_svg(section, *, title="模型", target=None):
    """Render a cross_section result with in-plane spans and total metrics in mm."""
    root = ET.Element("svg", {"xmlns": "http://www.w3.org/2000/svg", "viewBox": "0 0 720 480",
                              "width": "720", "height": "480", "role": "img",
                              "aria-labelledby": "drawingTitle drawingDesc"})
    plane = f'{section["axis"].upper()} = {_dimension(section["position"])} mm'
    name = _xml_text(title)
    ET.SubElement(root, "title", id="drawingTitle").text = f"{name} · {plane} 剖面图"
    ET.SubElement(root, "desc", id="drawingDesc").text = (
        f'剖面面积 {_dimension(section["area"])} 平方毫米，'
        f'内外边界总长 {_dimension(section["perimeter"])} 毫米。')
    defs = ET.SubElement(root, "defs")
    pattern = ET.SubElement(defs, "pattern", id="hatch", width="8", height="8",
                            patternUnits="userSpaceOnUse")
    ET.SubElement(pattern, "rect", width="8", height="8", fill="#e5efe6")
    ET.SubElement(pattern, "path", d="M-2 2L2 -2 M0 8L8 0 M6 10L10 6",
                  stroke="#86a18f", fill="none")
    group = ET.SubElement(root, "g", {"font-family": "Arial, PingFang SC, Microsoft YaHei, sans-serif",
                                      "fill": "#1c382e"})

    def text_at(x, y, value, size, **attrs):
        node = ET.SubElement(group, "text", {"x": str(x), "y": str(y), "font-size": str(size),
                                            **attrs})
        node.text = value

    def line(x1, y1, x2, y2, color="#657d6f"):
        ET.SubElement(group, "line", x1=f"{x1:.3f}", y1=f"{y1:.3f}", x2=f"{x2:.3f}",
                      y2=f"{y2:.3f}", stroke=color)

    ET.SubElement(group, "rect", x="1", y="1", width="718", height="478",
                  stroke="#b8c8bd", fill="#fff")
    text_at(28, 33, "CAD API  /  剖面图", 14, fill="#567062")
    display_name = " ".join(name.split())
    if len(display_name) > 16:
        display_name = display_name[:15] + "…"
    text_at(28, 70, display_name, 26, **{"font-weight": "bold"})
    text_at(691, 69, plane, 18, **{"text-anchor": "end"})
    line(28, 89, 692, 89)
    u_axis, v_axis = (axis.upper() for axis in section["axes"])
    if section["regions"]:
        (u0, v0), (u1, v1) = section["bounds"]
        width, height = u1 - u0, v1 - v0
        scale = min(510 / width, 206 / height)
        left = 337 - width * scale / 2
        right = left + width * scale
        top = 227 - height * scale / 2
        bottom = top + height * scale
        for region in section["regions"]:
            paths = []
            for ring in (region["outer"], *region["holes"]):
                points = [f"{left + (u-u0)*scale:.3f},{bottom - (v-v0)*scale:.3f}" for u, v in ring]
                paths.append("M" + " L".join(points) + " Z")
            ET.SubElement(group, "path", {"d": " ".join(paths), "fill": "url(#hatch)",
                                          "fill-rule": "evenodd", "stroke": "#264938",
                                          "stroke-width": "1.6", "stroke-linejoin": "round"})
        for x in (left, right):
            line(x, bottom + 4, x, bottom + 24)
            line(x - 3, bottom + 23, x + 3, bottom + 17)
        line(left, bottom + 20, right, bottom + 20)
        text_at(337, bottom + 40, f"{u_axis}   {_dimension(width)} mm", 14, **{"text-anchor": "middle"})
        for y in (top, bottom):
            line(right + 4, y, right + 24, y)
            line(right + 17, y + 3, right + 23, y - 3)
        line(right + 20, top, right + 20, bottom)
        text_at(0, 0, f"{v_axis}   {_dimension(height)} mm", 14,
                transform=f"translate({right+39:.3f} 227) rotate(-90)", **{"text-anchor": "middle"})
    else:
        text_at(360, 229, "此位置没有面积截面", 20, **{"text-anchor": "middle"})

    line(28, 389, 692, 389)
    feature = _xml_text(target) if target else "最终特征"
    feature = " ".join(feature.split())
    text_at(28, 414, "特征 · " + (feature[:25] + "…" if len(feature) > 26 else feature), 12)
    text_at(692, 414, f"投影平面 {u_axis}{v_axis}   /   区域 {len(section['regions'])}", 12,
            **{"text-anchor": "end"})
    text_at(28, 451, f'面积   {_dimension(section["area"])} mm²', 19, **{"font-weight": "bold"})
    text_at(692, 451, f'周长   {_dimension(section["perimeter"])} mm', 19, **{"text-anchor": "end"})
    return ET.tostring(root, encoding="unicode")
