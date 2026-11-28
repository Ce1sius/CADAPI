"""OpenCASCADE geometry operations. Distances are millimetres, angles are degrees."""

from math import dist, isfinite, radians

from OCP.BOPAlgo import BOPAlgo_ArgumentAnalyzer, BOPAlgo_PaveFiller
from OCP.Bnd import Bnd_Box
from OCP.BRep import BRep_Tool
from OCP.BRepAdaptor import BRepAdaptor_Curve, BRepAdaptor_Surface
from OCP.BRepAlgoAPI import BRepAlgoAPI_Common, BRepAlgoAPI_Cut, BRepAlgoAPI_Fuse
from OCP.BRepBndLib import BRepBndLib
from OCP.BRepBuilderAPI import (
    BRepBuilderAPI_MakeEdge, BRepBuilderAPI_MakeFace, BRepBuilderAPI_MakePolygon,
    BRepBuilderAPI_MakeWire, BRepBuilderAPI_Transform,
)
from OCP.BRepCheck import BRepCheck_Analyzer
from OCP.BRepFilletAPI import BRepFilletAPI_MakeChamfer, BRepFilletAPI_MakeFillet
from OCP.BRepGProp import BRepGProp
from OCP.BRepLib import BRepLib
from OCP.BRepMesh import BRepMesh_IncrementalMesh
from OCP.BRepOffsetAPI import BRepOffsetAPI_ThruSections
from OCP.BRepPrimAPI import (
    BRepPrimAPI_MakeBox, BRepPrimAPI_MakeCylinder, BRepPrimAPI_MakePrism, BRepPrimAPI_MakeRevol,
)
from OCP.GProp import GProp_GProps
from OCP.GeomAbs import GeomAbs_C0, GeomAbs_Circle, GeomAbs_Line, GeomAbs_Plane
from OCP.IFSelect import IFSelect_RetDone
from OCP.Precision import Precision
from OCP.STEPControl import STEPControl_AsIs, STEPControl_Writer
from OCP.StlAPI import StlAPI_Writer
from OCP.TopAbs import TopAbs_COMPOUND, TopAbs_COMPSOLID, TopAbs_EDGE, TopAbs_FACE, TopAbs_REVERSED, TopAbs_SOLID, TopAbs_WIRE
from OCP.TopExp import TopExp, TopExp_Explorer
from OCP.TopLoc import TopLoc_Location
from OCP.TopTools import TopTools_IndexedDataMapOfShapeListOfShape, TopTools_ListOfShape
from OCP.TopoDS import TopoDS, TopoDS_Iterator
from OCP.gp import gp_Ax1, gp_Ax2, gp_Ax3, gp_Circ, gp_Dir, gp_Lin, gp_Pnt, gp_Trsf, gp_Vec

from .model import MAX_PATTERN_COUNT, _OPERATIONS, _check_inputs, _edge_selector


_TOL = Precision.Confusion_s()
_AXES = {"x": (1, 0, 0), "y": (0, 1, 0), "z": (0, 0, 1)}
_BOOLEANS = {"union": BRepAlgoAPI_Fuse, "cut": BRepAlgoAPI_Cut, "intersect": BRepAlgoAPI_Common}


def _real(value, name):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not isfinite(value):
        raise ValueError(f"{name} 必须是有限数值")
    return float(value)


def _length(value, name):
    length = _real(value, name)
    if length <= _TOL:
        raise ValueError(f"{name} 必须大于几何容差 {_TOL:g} mm")
    return length


def _polygon(points):
    if not isinstance(points, (list, tuple)):
        raise ValueError("points 必须是二维坐标列表")
    xy = []
    for point in points:
        if not isinstance(point, (list, tuple)) or len(point) != 2:
            raise ValueError("每个顶点需要两个坐标 [x, y]")
        xy.append(tuple(_real(value, "顶点坐标") for value in point))
    if len(xy) > 1 and xy[0] == xy[-1]:
        xy.pop()
    if len(xy) < 3 or len(set(xy)) != len(xy):
        raise ValueError("多边形需要至少三个互异顶点，轮廓不能经过同一顶点两次")
    edges = list(zip(xy, xy[1:] + xy[:1]))
    if any(dist(a, b) <= _TOL for a, b in edges):
        raise ValueError("多边形的边长必须大于几何容差")
    polygon = BRepBuilderAPI_MakePolygon()
    for x, y in xy:
        polygon.Add(gp_Pnt(x, y, 0))
    polygon.Close()
    face = BRepBuilderAPI_MakeFace(polygon.Wire(), True)
    if not face.IsDone() or not BRepCheck_Analyzer(face.Face()).IsValid():
        raise ValueError("多边形必须围成简单闭合区域，请检查共线、重叠或自交的边")
    return face.Face()


def _solid_only(shape):
    kind = shape.ShapeType()
    if kind == TopAbs_SOLID:
        return True
    if kind not in (TopAbs_COMPOUND, TopAbs_COMPSOLID):
        return False
    children = TopoDS_Iterator(shape)
    if not children.More():
        return False
    while children.More():
        if not _solid_only(children.Value()):
            return False
        children.Next()
    return True


def _bounds(shape):
    box = Bnd_Box()
    BRepBndLib.AddOptimal_s(shape, box, False, False)
    return box.Get()


def _selected_edges(shape, selector):
    parallel = "parallel" in selector
    if parallel:
        direction = gp_Dir(*_AXES[selector["parallel"]])
    else:
        side = selector["at"]
        axis = "xyz".index(side[0])
        coordinate = _bounds(shape)[axis + (3 if side.endswith("max") else 0)]

    # Mapping unique adjacent faces deduplicates shared edges and excludes
    # seams on periodic surfaces (one face on both sides).
    adjacent = TopTools_IndexedDataMapOfShapeListOfShape()
    TopExp.MapShapesAndUniqueAncestors_s(shape, TopAbs_EDGE, TopAbs_FACE, adjacent)
    for i in range(1, adjacent.Extent() + 1):
        edge = TopoDS.Edge_s(adjacent.FindKey(i))
        faces = adjacent.FindFromIndex(i)
        if faces.Extent() != 2 or BRep_Tool.Degenerated_s(edge):
            continue
        curve = BRepAdaptor_Curve(edge)
        if parallel:
            if curve.GetType() != GeomAbs_Line or not curve.Line().Direction().IsParallel(direction, Precision.Angular_s()):
                continue
        else:
            if selector["kind"] == "full_circle":
                if curve.GetType() != GeomAbs_Circle or not BRep_Tool.IsClosed_s(edge):
                    continue
            elif curve.GetType() != GeomAbs_Line:
                continue
            limits = _bounds(edge)
            tolerance = max(_TOL, BRep_Tool.Tolerance_s(edge))
            if max(abs(limits[axis] - coordinate), abs(limits[axis + 3] - coordinate)) > tolerance:
                continue

        faces_continuity = BRepLib.ContinuityOfFaces_s(
            edge, TopoDS.Face_s(faces.First()), TopoDS.Face_s(faces.Last()), Precision.Angular_s()
        )
        if faces_continuity == GeomAbs_C0:
            yield edge


def _finish(op, shape, args):
    if not _solid_only(shape):
        raise ValueError(f"{op} 需要三维实体")
    selector = _edge_selector(args["edges"], f"{op}.edges")
    size_key = "radius" if op == "fillet" else "distance"
    size = _length(args[size_key], size_key)
    edges = list(_selected_edges(shape, selector))
    if not edges:
        raise ValueError(f"未选中符合 {selector} 的锐边，请检查边类型、方向和位置")
    builder = BRepFilletAPI_MakeFillet(shape) if op == "fillet" else BRepFilletAPI_MakeChamfer(shape)
    for edge in edges:
        if builder.Contour(edge) == 0:
            builder.Add(size, edge)
        if builder.Contour(edge) == 0:
            raise ValueError(f"{op} 无法为选中的边建立加工轮廓")
    builder.Build()
    if not builder.IsDone() or not _solid_only(builder.Shape()):
        raise ValueError(f"{op} 无法完成，请检查尺寸 {size:g} mm 与邻近面的间距")
    return builder.Shape()


def _revolve(profile, axis_name, degrees):
    if profile.ShapeType() != TopAbs_FACE:
        raise ValueError("revolve 需要一个封闭草图面")
    if axis_name not in _AXES:
        raise ValueError("旋转轴必须为 x、y 或 z")
    angle = _real(degrees, "degrees")
    if radians(abs(angle)) <= Precision.Angular_s() or abs(angle) > 360:
        raise ValueError("旋转角的绝对值必须大于角度容差且不超过 360 度")

    origin = gp_Pnt(0, 0, 0)
    direction = gp_Dir(*_AXES[axis_name])
    plane = BRepAdaptor_Surface(TopoDS.Face_s(profile)).Plane()
    if not plane.Contains(gp_Lin(origin, direction), _TOL, Precision.Angular_s()):
        raise ValueError("草图平面必须包含所选旋转轴")

    # In this frame X is the signed distance to the axis. Exact face bounds
    # also detect a circle crossing the axis between its topological vertices.
    normal = plane.Axis().Direction()
    radial = direction.Crossed(normal)
    local = gp_Trsf()
    local.SetTransformation(gp_Ax3(origin, normal, radial))
    in_frame = BRepBuilderAPI_Transform(profile, local).Shape()
    xmin, _, _, xmax, _, _ = _bounds(in_frame)
    if xmin < -_TOL and xmax > _TOL:
        raise ValueError("草图不能跨越旋转轴，可使轮廓的一条边与轴重合")

    axis = gp_Ax1(origin, direction if angle > 0 else direction.Reversed())
    if abs(angle) == 360:
        sweep = BRepPrimAPI_MakeRevol(profile, axis)
    else:
        sweep = BRepPrimAPI_MakeRevol(profile, axis, radians(abs(angle)))
    if not sweep.IsDone() or not _solid_only(sweep.Shape()):
        raise ValueError("旋转成形未得到有效实体，请检查轮廓及其与旋转轴的位置")
    return sweep.Shape()


def _loft(profiles, ruled):
    if not isinstance(ruled, bool):
        raise ValueError("ruled 需要布尔值")
    builder = BRepOffsetAPI_ThruSections(True, ruled, _TOL)
    builder.SetMutableInput(False)
    builder.CheckCompatibility(True)
    stations = []
    for index, profile in enumerate(profiles):
        if profile.ShapeType() != TopAbs_FACE:
            raise ValueError(f"第 {index + 1} 个截面需要封闭草图")
        face = TopoDS.Face_s(profile)
        surface = BRepAdaptor_Surface(face)
        wires = list(_subshapes(face, TopAbs_WIRE))
        if surface.GetType() != GeomAbs_Plane or len(wires) != 1 or not BRep_Tool.IsClosed_s(wires[0]):
            raise ValueError(f"第 {index + 1} 个截面需要单一平面闭合轮廓")
        plane = surface.Plane()
        if index == 0:
            normal = plane.Axis().Direction()
            origin = plane.Location()
        elif not plane.Axis().Direction().IsParallel(normal, Precision.Angular_s()):
            raise ValueError("截面平面需要相互平行")
        station = gp_Vec(origin, plane.Location()).Dot(gp_Vec(normal))
        stations.append(station)
        builder.AddWire(TopoDS.Wire_s(wires[0]))
    sign = 1 if stations[-1] > stations[0] else -1
    if any(sign * (b - a) <= _TOL for a, b in zip(stations, stations[1:])):
        raise ValueError("截面需要沿法线顺序分布，间距必须大于几何容差")
    builder.Build()
    if not builder.IsDone():
        raise ValueError(f"内核无法连接截面：{builder.GetStatus()}")
    shape = builder.Shape()
    if shape.IsNull() or shape.ShapeType() != TopAbs_SOLID:
        raise ValueError("放样未生成单一实体")
    check = BOPAlgo_ArgumentAnalyzer()
    check.SetShape1(shape)
    check.SelfInterMode = True
    check.StopOnFirstFaulty = True
    check.Perform()
    if check.HasErrors() or check.HasFaulty():
        raise ValueError("放样表面出现自交，请检查截面形状与位置")
    volume = GProp_GProps()
    BRepGProp.VolumeProperties_s(shape, volume)
    if not isfinite(volume.Mass()) or volume.Mass() <= _TOL**3:
        raise ValueError("放样结果退化，请检查截面面积与间距")
    return shape


def _run_boolean(op, left, right, intersections=None):
    operation = _BOOLEANS[op]() if intersections is None else _BOOLEANS[op](intersections)
    operation.SetArguments(left)
    operation.SetTools(right)
    # A feature graph can reuse operands in multiple branches.
    operation.SetNonDestructive(True)
    operation.Build()
    if not operation.IsDone():
        raise ValueError(f"{op} 布尔运算失败")
    return operation


def _boolean(op, source, tools, *, require_removal=False):
    left, right = TopTools_ListOfShape(), TopTools_ListOfShape()
    left.Append(source)
    for tool in tools:
        right.Append(tool)
    intersections = None
    if require_removal:
        # Share the costly surface intersections between the overlap check and
        # the cut. A tangent or already empty hole contains no common solid.
        operands = TopTools_ListOfShape(left)
        for tool in right:
            operands.Append(tool)
        intersections = BOPAlgo_PaveFiller()
        intersections.SetArguments(operands)
        intersections.SetNonDestructive(True)
        intersections.Perform()
        if intersections.HasErrors():
            raise ValueError("无法确定钻孔切除的材料")
        removed = _run_boolean("intersect", left, right, intersections)
        if not TopExp_Explorer(removed.Shape(), TopAbs_SOLID).More():
            raise ValueError("钻孔未切除材料，请检查孔位、孔径和孔深")
    operation = _run_boolean(op, left, right, intersections)
    operation.SimplifyResult()
    result = operation.Shape()
    if result.IsNull() or not _solid_only(result):
        if require_removal:
            raise ValueError("钻孔后没有剩余实体，请检查孔径和孔深")
        raise ValueError(f"{op} 没有得到三维实体，请检查输入的位置和尺寸")
    return result


def _hole(source, args):
    if not _solid_only(source):
        raise ValueError("钻孔需要三维实体")
    diameter = _length(args["diameter"], "diameter")
    x, y = (_real(args[d], d) for d in ("x", "y"))
    depth = args["depth"]
    if depth is not None:
        depth = _length(depth, "depth")
    _, _, zmin, _, _, zmax = _bounds(source)
    # Overrun the stock at each open end; the blind floor stays exactly at
    # zmax - depth. Limit overdeep tools to the current stock's envelope.
    margin = 10 * _TOL
    bottom = zmin - margin if depth is None or depth >= zmax - zmin else zmax - depth
    axis = gp_Ax2(gp_Pnt(x, y, bottom), gp_Dir(0, 0, 1))
    tool = BRepPrimAPI_MakeCylinder(axis, diameter / 2, (zmax - bottom) + margin).Shape()
    return _boolean("cut", source, [tool], require_removal=True)


def _pattern(op, source, args):
    if not _solid_only(source):
        raise ValueError(f"{op} 需要三维实体")
    count = _real(args["count"], "count")
    if not count.is_integer() or not 1 <= count <= MAX_PATTERN_COUNT:
        raise ValueError(f"count 必须是 1 至 {MAX_PATTERN_COUNT} 之间的整数（含原件）")
    count = int(count)
    step = gp_Trsf()
    if op == "linear_pattern":
        offset = gp_Vec(*(_real(args[key], key) for key in ("dx", "dy", "dz")))
        if count > 1 and offset.Magnitude() <= _TOL:
            raise ValueError("直线阵列的相邻实例间距必须大于几何容差")
        step.SetTranslation(offset)
    else:
        axis = args["axis"]
        if axis not in _AXES:
            raise ValueError("阵列旋转轴必须为 x、y 或 z")
        degrees = _real(args["degrees"], "degrees")
        if abs(degrees) > 360:
            raise ValueError("圆周阵列的总角度必须在 -360 至 360 度之间")
        # On a full turn the end coincides with the seed; on a partial arc
        # the last instance occupies the end angle itself.
        intervals = count if abs(degrees) == 360 else max(count - 1, 1)
        angle = radians(degrees / intervals)
        if count > 1 and abs(angle) <= Precision.Angular_s():
            raise ValueError("圆周阵列的相邻实例转角必须大于角度容差")
        step.SetRotation(gp_Ax1(gp_Pnt(0, 0, 0), gp_Dir(*_AXES[axis])), angle)
    if count == 1:
        return source
    copies = (BRepBuilderAPI_Transform(source, step.Powered(i), False).Shape() for i in range(1, count))
    return _boolean("union", source, copies)


def _operate(op, args, inputs):
    if op == "hole":
        return _hole(inputs[0], args)
    if op == "loft":
        return _loft(inputs, args["ruled"])
    if op in ("linear_pattern", "circular_pattern"):
        return _pattern(op, inputs[0], args)
    if op in ("fillet", "chamfer"):
        return _finish(op, inputs[0], args)
    if op == "polygon":
        return _polygon(args["points"])
    if op == "rectangle":
        x, y = (_length(args[d], d) / 2 for d in ("width", "height"))
        return _polygon([(-x, -y), (x, -y), (x, y), (-x, y)])
    if op == "circle":
        plane = gp_Ax2(gp_Pnt(0, 0, 0), gp_Dir(0, 0, 1))
        curve = gp_Circ(plane, _length(args["radius"], "radius"))
        edge = BRepBuilderAPI_MakeEdge(curve).Edge()
        return BRepBuilderAPI_MakeFace(BRepBuilderAPI_MakeWire(edge).Wire(), True).Face()
    if op == "box":
        w, d, h = (_length(args[key], key) for key in ("width", "depth", "height"))
        return BRepPrimAPI_MakeBox(gp_Pnt(-w / 2, -d / 2, 0), w, d, h).Shape()
    if op == "cylinder":
        r, h = (_length(args[key], key) for key in ("radius", "height"))
        return BRepPrimAPI_MakeCylinder(r, h).Shape()
    if op == "revolve":
        return _revolve(inputs[0], args["axis"], args["degrees"])
    if op == "extrude":
        if inputs[0].ShapeType() != TopAbs_FACE:
            raise ValueError("extrude 需要一个封闭草图面")
        height = _real(args["height"], "height")
        face = TopoDS.Face_s(inputs[0])
        normal_z = BRepAdaptor_Surface(face).Plane().Axis().Direction().Z()
        if abs(height * normal_z) <= _TOL:
            raise ValueError("沿 Z 方向的拉伸在草图法线上的分量必须大于几何容差")
        return BRepPrimAPI_MakePrism(face, gp_Vec(0, 0, height)).Shape()
    if op in ("rotate", "translate"):
        transform = gp_Trsf()
        if op == "rotate":
            axis = args["axis"]
            if axis not in _AXES:
                raise ValueError("旋转轴必须为 x、y 或 z")
            direction = gp_Ax1(gp_Pnt(0, 0, 0), gp_Dir(*_AXES[axis]))
            transform.SetRotation(direction, radians(_real(args["degrees"], "degrees")))
        else:
            transform.SetTranslation(gp_Vec(*(_real(args[d], d) for d in "xyz")))
        return BRepBuilderAPI_Transform(inputs[0], transform, False).Shape()
    if not all(_solid_only(s) for s in inputs):
        raise ValueError(f"{op} 的两个输入都必须是实体")
    return _boolean(op, inputs[0], inputs[1:])


def evaluate(op: str, args: dict, inputs: list):
    """Evaluate one feature and return its validated boundary representation."""
    if not isinstance(op, str) or op not in _OPERATIONS:
        raise ValueError(f"不支持的操作 {op!r}")
    fields, _ = _OPERATIONS[op]
    if not isinstance(args, dict) or set(args) != set(fields):
        raise ValueError(f"{op} 需要参数 {', '.join(sorted(fields)) or '（无）'}")
    _check_inputs(op, inputs, op)
    try:
        shape = _operate(op, args, inputs)
        if shape.IsNull() or not BRepCheck_Analyzer(shape).IsValid():
            raise ValueError(f"{op} 生成了无效几何")
        return shape
    except ValueError:
        raise
    except Exception as exc:
        raise ValueError(f"{op} 建模失败：{exc}") from exc


def _subshapes(shape, kind):
    explorer = TopExp_Explorer(shape, kind)
    while explorer.More():
        yield explorer.Current()
        explorer.Next()


def measure(shape):
    """Get analytic area, volume and world-axis-aligned bounds."""
    solids = sum(1 for _ in _subshapes(shape, TopAbs_SOLID))
    surface, volume = GProp_GProps(), GProp_GProps()
    BRepGProp.SurfaceProperties_s(shape, surface)
    if solids:
        # Adaptive integration also resolves the spline faces of offset lofts.
        BRepGProp.VolumeProperties_s(shape, volume, 1e-8)
    limits = _bounds(shape)
    return {
        "volume": volume.Mass(), "area": surface.Mass(),
        "bounds": [list(limits[:3]), list(limits[3:])], "solids": solids,
    }


def _triangulate(shape):
    tessellation = BRepMesh_IncrementalMesh(shape, 0.0025, True, 0.15, False)
    if not tessellation.IsDone():
        raise ValueError("无法生成三角网格")


def mesh(shape):
    """Return per-face vertices in world space and outward, zero-based triangles."""
    _triangulate(shape)
    vertices, triangles = [], []
    for subshape in _subshapes(shape, TopAbs_FACE):
        face, location = TopoDS.Face_s(subshape), TopLoc_Location()
        tri = BRep_Tool.Triangulation_s(face, location)
        if tri is None:
            raise ValueError("曲面缺少可用的三角网格")
        transform = location.Transformation()
        offset = len(vertices) - 1
        for i in range(1, tri.NbNodes() + 1):
            point = tri.Node(i).Transformed(transform)
            vertices.append([point.X(), point.Y(), point.Z()])
        for i in range(1, tri.NbTriangles() + 1):
            a, b, c = tri.Triangle(i).Get()
            if face.Orientation() == TopAbs_REVERSED:
                b, c = c, b
            triangles.append([offset + a, offset + b, offset + c])
    return vertices, triangles


def export_step(shape, path):
    """Write a CAD-exchange STEP file with analytic B-rep geometry."""
    writer = STEPControl_Writer()
    if writer.Transfer(shape, STEPControl_AsIs) != IFSelect_RetDone:
        raise OSError("无法将模型转换为 STEP")
    if writer.Write(str(path)) != IFSelect_RetDone:
        raise OSError(f"无法写入 STEP 文件 {path}")


def export_stl(shape, path):
    """Write a binary STL at the same tessellation settings as the preview."""
    _triangulate(shape)
    writer = StlAPI_Writer()
    writer.ASCIIMode = False
    if not writer.Write(shape, str(path)):
        raise OSError(f"无法写入 STL 文件 {path}")
