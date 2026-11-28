"""Planar sections of a finished solid in world coordinates, measured in mm."""

from OCP.BRep import BRep_Tool
from OCP.BRepAdaptor import BRepAdaptor_Curve
from OCP.BRepAlgoAPI import BRepAlgoAPI_Common, BRepAlgoAPI_Fuse
from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeFace
from OCP.BRepGProp import BRepGProp, BRepGProp_Face
from OCP.BRepTools import BRepTools, BRepTools_WireExplorer
from OCP.GCPnts import GCPnts_TangentialDeflection
from OCP.GProp import GProp_GProps
from OCP.GeomAbs import GeomAbs_Line
from OCP.TopAbs import TopAbs_FACE, TopAbs_REVERSED, TopAbs_SOLID, TopAbs_WIRE
from OCP.TopTools import TopTools_ListOfShape
from OCP.TopoDS import TopoDS, TopoDS_Shape
from OCP.gp import gp_Dir, gp_Pln, gp_Pnt, gp_Vec

from .kernel import _AXES, _TOL, _bounds, _solid_only, _subshapes
from .model import _number


def _planar_boolean(op, first, others):
    args, tools = TopTools_ListOfShape(), TopTools_ListOfShape()
    args.Append(first)
    for shape in others:
        tools.Append(shape)
    op.SetArguments(args)
    op.SetTools(tools)
    op.SetNonDestructive(True)
    op.Build()
    if not op.IsDone():
        raise ValueError("几何内核无法计算该位置的截面")
    op.SimplifyResult()
    return [TopoDS.Face_s(f) for f in _subshapes(op.Shape(), TopAbs_FACE)]


def _material_faces(shape, plane, normal, position):
    pieces = []
    for solid in _subshapes(shape, TopAbs_SOLID):
        limits = _bounds(solid)
        if limits[normal] - _TOL <= position <= limits[normal + 3] + _TOL:
            pieces.extend(_planar_boolean(BRepAlgoAPI_Common(), solid, [plane]))
    if len(pieces) < 2:
        return pieces
    # Coplanar end faces of abutting bodies can have opposite normals.
    # Align them before union so coincident material and seams count once.
    aligned = []
    for face in pieces:
        surface = BRepGProp_Face(face)
        u0, u1, v0, v1 = surface.Bounds()
        direction = gp_Vec()
        surface.Normal((u0 + u1) / 2, (v0 + v1) / 2, gp_Pnt(), direction)
        aligned.append(face.Reversed() if direction.Coord()[normal] < 0 else face)
    return _planar_boolean(BRepAlgoAPI_Fuse(), aligned[0], aligned[1:])


def _polyline(wire, face, u, v, deflection):
    """Sample connected edges in wire order; the renderer closes the last edge."""
    points = []
    edges = BRepTools_WireExplorer(wire, face)
    while edges.More():
        edge = edges.Current()
        if not BRep_Tool.Degenerated_s(edge):
            curve = BRepAdaptor_Curve(edge)
            minimum = 2 if curve.GetType() == GeomAbs_Line else 4
            samples = GCPnts_TangentialDeflection(curve, 0.09, deflection, minimum)
            count = samples.NbPoints()
            # Each next edge contributes the previous edge's end point.
            indices = range(count, 1, -1) if edge.Orientation() == TopAbs_REVERSED else range(1, count)
            for index in indices:
                xyz = samples.Value(index).Coord()
                points.append([xyz[u], xyz[v]])
        edges.Next()
    if len(points) < 3:
        raise ValueError("无法生成闭合的截面轮廓")
    return points


def cross_section(shape, axis, position):
    """Intersect a B-rep solid with a world-axis plane at the given coordinate.

    Area (mm²) and perimeter (mm, including holes) use B-rep faces and edges.
    Each region has one outer polyline and zero or more hole polylines, stored
    without the repeated closing point. The two projected world axes are in
    XYZ order. Bounds are in those coordinates. A coincident end face counts
    in full; an empty, point-only or line-only intersection has no regions.
    """
    if not isinstance(axis, str) or axis not in _AXES:
        raise ValueError("截面法向轴必须为 x、y 或 z")
    position = float(_number(position, "截面位置"))
    if not isinstance(shape, TopoDS_Shape) or shape.IsNull() or not _solid_only(shape):
        raise ValueError("截面分析需要三维实体")

    normal = "xyz".index(axis)
    u, v = [i for i in range(3) if i != normal]
    result = {"axis": axis, "position": position, "axes": ["xyz"[u], "xyz"[v]],
              "area": 0.0, "perimeter": 0.0, "bounds": None, "regions": []}
    limits = _bounds(shape)
    if position < limits[normal] - _TOL or position > limits[normal + 3] + _TOL:
        return result

    origin = [0.0, 0.0, 0.0]
    origin[normal] = position
    plane = gp_Pln(gp_Pnt(*origin), gp_Dir(*_AXES[axis]))
    plane_face = BRepBuilderAPI_MakeFace(plane).Face()
    face_bounds = []
    for face in _material_faces(shape, plane_face, normal, position):
        area, length = GProp_GProps(), GProp_GProps()
        BRepGProp.SurfaceProperties_s(face, area, 1e-9)
        BRepGProp.LinearProperties_s(face, length)
        result["area"] += area.Mass()
        result["perimeter"] += length.Mass()
        limits = _bounds(face)
        face_bounds.append(limits)
        span = max(limits[u + 3] - limits[u], limits[v + 3] - limits[v])
        deflection = max(_TOL, span * 0.0005)
        outer = BRepTools.OuterWire_s(face)
        holes = [_polyline(TopoDS.Wire_s(wire), face, u, v, deflection)
                 for wire in _subshapes(face, TopAbs_WIRE) if not wire.IsSame(outer)]
        result["regions"].append({"outer": _polyline(outer, face, u, v, deflection),
                                  "holes": holes})
    if face_bounds:
        result["bounds"] = [[min(b[i] for b in face_bounds) for i in (u, v)],
                            [max(b[i + 3] for b in face_bounds) for i in (u, v)]]
    return result
