# CAD API 1.2 · 计算机图形学课程设计

本项目实现一个 Python 参数化实体建模库。调用者用命名尺寸描述草图和实体，通过拉伸、变换和布尔运算构造零件。项目保留每个特征及其输入关系，因此可以改动一个尺寸，重新得到可测量、可交换的三维模型。

项目提供本地 Python SDK、命令行、网页参数编辑器和离线查看器。几何运算采用 OpenCASCADE 的边界表示（B-rep）。本项目实现参数和特征图、重建逻辑、文件导出流程，以及预览中的正投影、三角形光栅化和深度测试。代码建模流程与预览交互参考了 SimpleCADAPI 及其云平台。[SimpleCADAPI](https://github.com/PhySpace/SimpleCADAPI) · [云平台参考](https://test.aiad.physpace.tech/) · [OpenCASCADE Python 绑定](https://pypi.org/project/cadquery-ocp-novtk/7.9.3.1.1/)

## 安装与运行

解压提交包并进入含 `pyproject.toml` 的目录。使用 Python 3.11–3.14。首次安装会下载对应系统和 Python 版本的几何内核，安装后工作台和示例均在本机运行。macOS 或 Linux 使用以下命令。

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install .
python -m cadapi studio
```

Windows PowerShell 可直接指定虚拟环境的解释器。

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install .
.\.venv\Scripts\python.exe -m cadapi studio
```

打开终端打印的地址，默认是 [本地工作台](http://127.0.0.1:8780/)。`--port 0` 会自动选取空闲端口，Ctrl+C 停止服务。已有项目虚拟环境的用户可直接运行最后一行。要先看成品，可双击任一示例的 `preview.html`。[偏心变径接管离线预览](examples/duct/preview.html) · [课程设计报告](docs/课程设计报告.pdf)

提交包内的 `wheel/` 另附本项目已构建的 Python 安装包。使用该文件安装时，pip 会照常解析几何内核依赖。

## 在一个页面里完成建模

![双沉孔定位板及经过两个孔中心的纵剖面](docs/工作台.png)

1. 点击「新建模型」，选择矩形或圆形，输入尺寸。可以直接拉伸成实体，也可以先选「仅创建草图」，检查面积后再点「拉伸草图」。例如，新建 12 × 6 mm 的矩形并拉伸 −3 mm，可得到沿负 Z 方向延伸的薄板，体积为 216 mm³。表单会保存命名尺寸和建模历史。
2. 调整命名尺寸并重建，在特征历史中检查草图、过程实体与成品。编辑源码后需应用，成功后才会替换当前几何。无效草图或操作会报告有关的特征 ID。
3. 保存 JSON 可继续编辑参数和构建历史。导出 ZIP 可同时取得当前已应用尺寸的 JSON、STEP、STL 和离线 HTML。同一标签页刷新时，工作台会尝试恢复最近的模型和源码草稿；要跨会话保留设计，请保存文件。

示例库提供法兰、带轮、安装板、格栅、偏心接管和双沉孔定位板。「导入 JSON」可打开自己的零件或草图。模型源代码在 `cadapi/`，示例在 `examples/`，自动化回归在 `tests/`。在项目目录可复跑 Python 回归；若已安装 Node.js，也可单独运行工作台编辑历史测试。

```sh
python -m unittest discover -s tests -v
node --test tests/history.test.cjs
```

本次交付在 macOS ARM64、CPython 3.12.14 的全新虚拟环境中完成普通源码安装，72 项 Python 测试与 4 项 Node.js 编辑历史测试全部通过。六种示例均已生成四个导出文件。重新读取 STEP 后，六个模型的体积与各自构建值的绝对差均小于 0.000001 mm³。

## 定位孔、沉孔与撤销重做

新建或打开一个实体，点「打孔」，在俯视图点击孔心，或精确输入世界坐标 X、Y。输入的是直径，单位为 mm。通孔随实体当前的 Z 范围贯通所有穿过的材料。盲孔沿 −Z 钻入，深度从整个输入实体的最高 Z 平面量起；在斜面或台阶零件上，要留意该基准与局部表面的距离。

先做一个通孔，再添加直径较大的盲孔并选择「沿用上一孔心」，即可得到平底沉孔。原孔心使用命名参数时，两步会共用相同的位置参数。打孔、应用源码和参数重建都可以通过「撤销」「重做」逐步回看。当前模型最多保留最近 24 步，较大的模型受历史缓存容量限制。还可以使用 Ctrl/Cmd+Z 撤销、Ctrl/Cmd+Shift+Z 重做。打开其他模型会开始该模型的编辑历史。

**可复现的演示**　选择「双沉孔定位板」，在「剖面分析」中选择 Y 法向、坐标 0。两个安装孔的下部为 Ø8 mm，上部为 Ø16 mm，沉孔深 4 mm。将 `plate_thickness` 从 12 改为 18 mm 并重建，台阶从 Z = 8 移至 Z = 14 mm。固定在 Z = 10 mm 检查时，两孔的截面直径从 16 变为 8 mm。点击撤销即可回到原板厚。[定位板离线预览](examples/counterbore/preview.html) · [Y = 0 纵剖面 SVG](examples/counterbore/section-y0.svg)

```python
from cadapi import Model

part = Model("沉孔试件")
thickness = part.param("thickness", 12)
x = part.param("hole_x", 15)
blank = part.box("板坯", width=80, depth=50, height=thickness)
pilot = part.hole("通孔", blank, diameter=8, x=x)
part.hole("沉孔", pilot, diameter=16, x=x, depth=4)
```

```sh
python -m cadapi demo --example counterbore --out output/counterbore
python -m cadapi section examples/counterbore/model.json --axis y --position 0 --svg output/plate.svg
```

## 剖开零件，核对孔腔和壁厚

在本机工作台打开法兰，点「剖面分析」，选择 Z 法向，输入坐标 4 mm。三维视图标出剖切平面，旁边的等比例剖面显示材料和孔。将 `bolt_count` 改为 6 并重建，此处可数出六个安装孔和一个轴孔。把平面移到 Z = 13 mm，截面只穿过凸台和轴孔。选择历史中的实体特征可以检查切孔前的材料分布。

在偏心接管上输入 Z = 24 mm。这一层的外、内半径分别为 22 和 18 mm，面积应为 160π ≈ 502.655 mm²，含孔边界的周长为 80π ≈ 251.327 mm。「下载 SVG」保存带剖面线、两个方向的外廓尺寸及实测数值的矢量图，可直接用于实验报告。[打开接管剖面图](examples/duct/section-z24.svg)

命令行输出 JSON。附加 `--svg` 同时生成图纸，`--set` 和 `--target` 分别切换参数和历史特征。

```sh
python -m cadapi section examples/duct/model.json --axis z --position 24 --svg output/duct-z24.svg
```

```python
from cadapi import Model, cross_section, section_svg
from pathlib import Path

duct = Model.load("examples/duct/model.json")
section = cross_section(duct.build(), "z", 24)
print(section["area"], section["perimeter"])
Path("duct-z24.svg").write_text(section_svg(section, title=duct.name), encoding="utf-8")
```

剖面法向支持世界坐标 X、Y、Z。面积和周长由 B-rep 截面计算，二维轮廓采样用于绘图。每个材料区域各有一个外环及若干内环。切平面与端面重合时保留该端面，只接触点、线或落在实体外时，材料面积和周长均为零。网页计算需要本机服务，导出的 SVG 可独立离线打开。[OpenCASCADE 布尔求交](https://dev.opencascade.org/doc/refman/html/class_b_rep_algo_a_p_i___common.html) · [几何量计算](https://dev.opencascade.org/doc/refman/html/class_b_rep_g_prop.html)

## 用三个截面构造偏心接管

选择「偏心变径接管」。入口为外半径 28、内半径 24 mm 的圆环，前 8 mm 保持直筒；出口的外、内半径分别为 16、12 mm，圆心沿 X 偏移 8 mm。代码分别对入口、直段末端和出口圆作外壁与内腔放样，再切出贯通孔。[接管源码](cadapi/duct.py)

在参数栏把 `height` 从 40 改为 52 mm。默认成品体积为 21,312.56 mm³，改动后为 27,344.42 mm³。沿轴向的任一截面都是圆环，横向偏移不改变它的面积，因此截面积分可用同高度的圆台差独立验算。每个圆台的体积为 πh(R² + Rr + r²)/3，直筒段另算。编辑示例时，各端内半径应小于对应的外半径，直段高度应介于零与总高之间。

```sh
python -m cadapi demo --example duct --out output/duct
python -m cadapi build examples/duct/model.json --set height=52 --out output/duct-52
```

## 改变阵列数量

在 `cad-api` 目录启动法兰编辑器，在浏览器中打开终端打印的本机地址。

```sh
source .venv/bin/activate
python -m cadapi edit examples/flange/model.json --port 8767
```

选择「顶视」，把 `bolt_count` 从 4 改为 6 并重建。六个安装孔均布在半径 27 mm 的圆周上，相邻孔中心对应的圆心角由 90° 改为 60°。在特征历史中点 `bolt_pattern` 可看到六个圆柱刀具，点 `drilled_plate` 可看到完成钻孔的底盘。新增的两个半径 3 mm、深 8 mm 的通孔共切除 144π ≈ 452.3893 mm³。

直线阵列示例位于 `examples/grille`。格栅将板坯单元和槽刀沿 X 轴按同一间距排列。默认 6 个槽、间距 12 mm，总宽 72 mm；改成 8 个槽后板宽增至 96 mm，槽宽仍为 6 mm。可用下列命令导出八槽版本，再打开输出目录的 `preview.html` 观察。

```sh
python -m cadapi build examples/grille/model.json --set slot_count=8 --out output/grille-8
```

## 在网页中检查圆角、孔口倒角和特征历史

在项目目录运行以下命令可直接进入安装板的独立编辑页。

```sh
source .venv/bin/activate
python -m cadapi edit examples/mount/model.json --port 8766
```

示例是一块 84 × 48 × 10 mm 的安装板，中央通孔半径 10 mm，左右安装孔半径各 4 mm。源模型位于 `cadapi/mount.py`，可通过 `python -m cadapi demo --example mount --out output/mount` 重新生成。

![安装板成品、上孔口倒角和可逐项查看的建模历史](examples/mount.png)

1. 在特征历史中选择「板坯轮廓」「拉伸板坯」「外缘圆角」，依次查看二维截面、直角板坯和圆角板。倒圆操作选取平行于 Z 轴的四条直边，圆角半径为 8 mm。
2. 选择「三孔板」并与成品「孔口倒角」对照。成品在三个孔的上端切出 1.5 mm 等距倒角。选边规则取整块板最高处的完整圆周，四个外角上的四分之一圆弧不参与这次加工。
3. 返回成品，将 `plate_thickness` 从 10 改为 14，重建后再对照同两步。选边规则随板厚重新求值，倒角自动移到 z = 14 mm 的新顶面。网页导出的 ZIP 对应完整零件，中间特征可用命令行单独测量，如 `python -m cadapi inspect examples/mount/model.json --target 三孔板`。

| 默认板厚下的特征 | 体积（mm³） |
| --- | ---: |
| 拉伸板坯 | 40,320.0000 |
| 外缘圆角 | 39,770.6193 |
| 三孔板 | 35,623.7170 |
| 孔口倒角（成品） | 35,485.8796 |

对于半径为 r 的通孔，在上端加工距离为 d 的 45° 倒角，切除的体积是 π(rd² + d³/3)。将三个孔分别代入，得到 137.8374 mm³，与后两步的体积差一致。

## 在网页中修改带轮

在本项目目录启动编辑器，并打开终端显示的本机地址。未安装依赖时，可先按下文“在新环境安装”配置。

```sh
source .venv/bin/activate
python -m cadapi edit examples/pulley/model.json
```

![带轮编辑器，可在右侧修改尺寸并在模型下方核对测量结果](examples/pulley.png)

1. 切到前视，观察轮缘两侧的 V 形槽。带轮外半径是 36 mm，槽底半径 `groove_root_radius` 是 30 mm，因此默认槽深是 6 mm。
2. 将 `groove_root_radius` 改为 27，点击重建。槽深增至 9 mm，体积由 54,833.3582 mm³ 降至 51,327.3408 mm³，外径和总宽仍为 72 mm 和 26 mm。若输入导致截面自交，页面会指出失败的特征并保留上一次成功的预览。
3. 下载当前结果的 ZIP，内含本次尺寸的模型 JSON、STEP、STL 及离线 HTML。再次启动编辑器并加载下载的 JSON，即可从修改后的版本继续。Ctrl+C 停止本机服务；端口冲突时可加 `--port 0` 自动选择。

带轮的源码在 `cadapi/pulley.py`。它在一条轮廓上画出轴孔、轮毂、辐板和 V 形槽，将截面转入 XZ 平面，再用 `revolve("pulley", section, axis="z")` 旋转一整圈。这个设计的五个半径从内到外依次是轴孔、轮毂、轮缘内壁、槽底和外圆。示例可通过 `python -m cadapi demo --example pulley --out output/pulley` 从头生成。

体积验算用三个同心圆环分别计算无槽轮坯的轮毂、辐板和轮缘。槽口宽为 12 mm，槽深为 d 时，三角形截面面积为 6d，形心的回转半径为 36 − d/3，因此槽体积为 2π × (36 − d/3) × 6d。两种槽深的体积差为 1116π ≈ 3,506.0174 mm³。

## 本地 HTTP 接口

下表中的路径均相对于编辑器打印的地址。POST 请求使用 `Content-Type: application/json`。覆盖值仅对本次请求生效，源文件保留原尺寸。

| 方法与路径 | 输入 | 输出 |
| --- | --- | --- |
| `GET /api/examples` | 无 | 六个示例的 ID、名称与完整模型 JSON |
| `GET /api/model` | 无 | 启动时载入的模型 JSON，含参数、特征和依赖 |
| `POST /api/open` | `{"model": 模型对象}` | 包含该模型的交互式编辑页 HTML |
| `POST /api/rebuild` | `{"overrides":{"groove_root_radius":27}}` | 当前参数、测量值、顶点与三角形，可用于绘制新模型 |
| `POST /api/feature` | `{"target":"axial_section","overrides":{"groove_root_radius":27}}` | 指定特征的网格与测量值。草图返回面积，体积和实体数为零 |
| `POST /api/section` | `{"axis":"z","position":4,"overrides":{}}`，可附加 `target` | 面积、总周长、投影轴、二维边界框以及分区保存的外环与孔环 |
| `POST /api/section.svg` | 与剖面 JSON 接口相同 | 可离线使用的 SVG 剖面图 |
| `POST /api/export` | `{"overrides":{"groove_root_radius":27}}` | 完整模型的四文件 ZIP |

重建、预览特征、剖切和导出均可在请求体里带上 `model`。以下 Python 示例可从另一程序调用已运行的工作台。

```python
import json
from pathlib import Path
from urllib.request import Request, urlopen

model = json.loads(Path("examples/duct/model.json").read_text(encoding="utf-8"))
body = json.dumps({"model": model, "overrides": {"height": 52}}).encode()
request = Request("http://127.0.0.1:8780/api/rebuild", data=body,
                  headers={"Content-Type": "application/json"})
with urlopen(request) as response:
    print(json.load(response)["metrics"]["volume"])  # 27344.42… mm³
```

请求体上限为 1 MiB。对内联模型，服务按本次覆盖参数计算目标依赖路径上的阵列数量乘积，上限为 4,096。HTTP 400 表示请求结构有误，422 表示模型尺寸、结构或几何不满足构建条件。

## 从示例开始

打开 `examples/flange/preview.html` 即可离线查看四孔法兰。拖动旋转，滚轮缩放；切换到顶视可检查四个安装孔，打开“三角网格”可查看曲面的离散结果。右栏列出几何测量、命名参数和特征历史。

![法兰编辑器中的六孔圆周阵列](examples/flange.png)

已有虚拟环境时，在项目目录运行以下命令即可重建。参数 `hole_radius` 表示安装孔的**半径**，从 3 改为 4，即把直径从 6 mm 改到 8 mm。

```sh
source .venv/bin/activate
python -m cadapi inspect examples/flange/model.json
python -m cadapi build examples/flange/model.json --set hole_radius=4 --out output/wider-holes
```

打开 `output/wider-holes/preview.html` 查看修改结果。`--out` 会更新该目录的 `model.json`、`model.step`、`model.stl` 和 `preview.html` 四个同名文件。使用不同输出目录可保留各次设计。

## 用 Python 编写零件

下面用一个圆柱从安装板中切出中心通孔。模型对象记录特征，`build()` 对目标特征求值，`measure()` 返回边界表示上的测量值。

```python
from cadapi import Model, export_model, measure

part = Model("单孔安装板")
thickness = part.param("thickness", 6)
radius = part.param("hole_radius", 4)
outline = part.rectangle("outline", width=60, height=40)
blank = part.extrude("blank", outline, height=thickness)
tool = part.cylinder("drill", radius=radius, height=thickness)
part.cut("plate", blank, tool)

print(measure(part.build())["volume"])
export_model(part, "output/plate")
export_model(part, "output/plate-wide", overrides={"hole_radius": 5})
```

每个建模方法的首个参数是唯一的特征 ID，返回的 ID 可作为后续操作的输入。长度单位为 mm，面积为 mm²，体积为 mm³，旋转角使用度数。

| 操作 | 调用及约定 |
| --- | --- |
| 命名参数 | `param(name, value)` 返回可用于尺寸的参数名。 |
| 平面草图 | `rectangle(id, width, height)`、`circle(id, radius)` 位于 XY 平面并以原点为中心。`polygon(id, points)` 按给定的 XY 顶点形成简单闭合轮廓。 |
| 拉伸和基本实体 | `extrude(id, profile, height)` 沿世界 Z 轴拉伸，负值向下。`box(id, width, depth, height)`、`cylinder(id, radius, height)` 在 XY 居中，底面位于 z = 0。 |
| 旋转成形 | `revolve(id, profile, axis, degrees=360)` 将封闭截面绕穿过原点的 x、y 或 z 轴扫成实体。截面所在平面须包含该轴，截面可接触该轴。支持有符号的部分圈和整圈，转角也可引用命名参数。 |
| 多截面放样 | `loft(id, profiles, ruled=False)` 将两个或更多按空间次序排列的单轮廓草图变成实体。截面平面须平行且依次推进，可偏心或在面内旋转。`ruled=True` 在相邻截面间生成直纹面，默认生成平滑过渡。空心件可先构造内、外实体再取差集。 |
| 空间变换 | `translate(id, source, x=0, y=0, z=0)` 和 `rotate(id, source, axis, degrees)`。旋转轴穿过世界原点，可取 x、y、z。 |
| 直线阵列 | `linear_pattern(id, source, count, dx=0, dy=0, dz=0)`，相邻实例的位移为 (dx, dy, dz)，可沿正、负或斜向排列。 |
| 圆周阵列 | `circular_pattern(id, source, count, axis="z", degrees=360)`，实例绕穿过原点的所选世界轴旋转，同时改变位置和朝向。整圈等分，部分圆弧包含起点和终点，角度正负决定方向。 |
| 实体布尔运算 | `union(id, left, right)` 取并集，`cut(id, left, right)` 从左实体切去右实体，`intersect(id, left, right)` 取交集。空结果会报告发生问题的特征。 |
| 倒圆角与等距倒角 | `fillet(id, source, radius, edges=...)` 和 `chamfer(id, source, distance, edges=...)`。尺寸可使用命名参数。用 `{"parallel":"z"}` 选取与指定世界轴平行的直边；用 `{"at":"zmax","kind":"full_circle"}` 选取顶面完整圆周。平面支持 xmin、xmax、ymin、ymax、zmin、zmax，边型支持 line 与 full_circle。 |
| 重建与测量 | `build(target=None, overrides=None)` 默认构建最后一个特征，只计算目标的依赖。`measure(shape)` 返回体积、面积、包围盒和实体数。 |
| 沿 −Z 打孔 | `hole(id, source, diameter, x=0, y=0, depth=None)` 基于世界 XY 孔心和输入实体的最高 Z 面加工。省略深度得到通孔，指定正深度得到平底盲孔；孔位或直径允许引用命名参数。 |
| 剖面与图纸 | `cross_section(shape, axis, position)` 返回剖面位置、测量值与带孔轮廓。`section_svg(section, title=..., target=...)` 返回可写入文件的 SVG 字符串。 |
| 保存与导出 | 在实例上调用 `part.save(path)` 保存当前模型，`Model.load(path)` 恢复参数及历史。`export_model(model, directory, overrides=...)` 将本次尺寸写入输出模型，同时生成 STEP、STL 及 HTML。单独写文件可用 `export_step(shape, path)`、`export_stl(shape, path)`。 |

两种阵列都使用实体作为输入，数量包含原件。每次阵列支持 1 至 256 个实例，以控制本机交互重建的开销。`count=1` 保留原位置；多个实例有体积交叠时取几何并集，相离的实例可作为一组刀具参与布尔切除。数量、位移和角跨度可绑定命名参数。

倒圆与倒角的选择器会在每次重建时查找满足条件的锐边。OpenCASCADE 会沿与所选边相切的相邻边延续加工轮廓。若一种选择规则同时命中多个孔口，所有命中的孔口都会参与加工。

`model.json` 使用版本 1 的格式。顶层包含 `version`、`name`、`parameters`、`features`。每个特征记录操作类型、ID、参数和依赖的特征 ID。尺寸位置的数字表示常量，字符串引用命名参数。依赖只能指向之前定义的特征。临时参数覆盖仅作用于本次构建。也可用 `python -m cadapi inspect examples/flange/model.json --target plate` 单独测量切孔前的圆盘。

## 用法兰验收几何结果

示例代码在 `cadapi/flange.py`。底盘半径 36 mm、厚 8 mm，凸台半径 18 mm、高 10 mm，中心通孔半径 8 mm。安装孔均匀分布在半径 27 mm 的圆周上，默认四孔。先从底盘切除阵列刀具，再将带中心孔的凸台平移到底盘顶面并合并。

设 n 个互不重叠的安装孔半径均为 r，且都位于凸台外、底盘内，则零件体积为 **π × [(36² − 8² − nr²) × 8 + (18² − 8²) × 10] mm³**。

| 验收项 | 预期结果 |
| --- | --- |
| 默认模型，r = 3 mm | 一个实体，尺寸 72 × 72 × 18 mm，体积 38,226.8994 mm³。 |
| 六孔，r = 3 mm | 体积 37,774.5101 mm³，外形尺寸与四孔相同。 |
| 加大安装孔，r = 4 mm | 体积 37,523.1827 mm³，减少 224π ≈ 703.7168 mm³。 |
| 导出与重建 | 重读 STEP 后仍为一个实体且体积一致；STL 可读且高度为 18 mm；从 JSON 重建可恢复本次修改后的尺寸。 |

项目中 `cadapi/model.py` 负责参数与依赖求值，`cadapi/kernel.py` 调用几何内核并取出曲面网格，`cadapi/output.py` 组织导出，`cadapi/viewer.html` 实现离线渲染。STEP 适合继续交换实体几何，STL 用于三角网格，JSON 保存本项目的参数化建模历史。查看器显示导出时的模型；修改尺寸后重新构建即可更新预览。
