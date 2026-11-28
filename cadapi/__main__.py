import argparse
import json
import math
from pathlib import Path

from . import Model, cross_section, export_model, measure, section_svg
from .catalog import EXAMPLES


def assignment(text):
    name, separator, raw = text.partition("=")
    if separator and name:
        try:
            value = float(raw)
            if math.isfinite(value):
                return name, value
        except ValueError:
            pass
    raise argparse.ArgumentTypeError(f"参数应形如 hole_radius=4，收到 {text!r}")


def main(argv=None):
    parser = argparse.ArgumentParser(prog="course-cad", description="本地参数化实体建模")
    commands = parser.add_subparsers(dest="command", required=True)
    demo = commands.add_parser("demo", help="生成内置参数化建模示例")
    demo.add_argument("--example", choices=EXAMPLES, default="flange",
                      help="示例零件，默认 flange")
    studio = commands.add_parser("studio", help="打开统一工作台，选择示例或编辑自己的模型")
    studio.add_argument("--port", type=int, default=8780, help="本地端口，0 表示自动选择")
    edit = commands.add_parser("edit", help="在本机网页中编辑尺寸、重建和导出")
    edit.add_argument("model", type=Path, help="模型 JSON 文件")
    edit.add_argument("--port", type=int, default=8765, help="本地端口，0 表示自动选择")
    build = commands.add_parser("build", help="根据 JSON 特征历史重建并导出")
    inspect = commands.add_parser("inspect", help="测量模型或其中一个特征")
    section = commands.add_parser("section", help="计算轴向剖面并可输出 SVG 剖面图")
    section.add_argument("--axis", choices=("x", "y", "z"), required=True, help="剖切面法向")
    section.add_argument("--position", type=float, required=True, help="剖切面在世界坐标中的位置（mm）")
    section.add_argument("--svg", type=Path, help="另存带尺寸和剖面线的 SVG 图纸")
    for command in (build, inspect, section):
        command.add_argument("model", type=Path, help="模型 JSON 文件")
    for command in (demo, build):
        command.add_argument("--out", type=Path, required=True, help="输出目录")
    for command in (demo, build, inspect, section):
        command.add_argument("--set", metavar="NAME=VALUE", type=assignment, action="append",
                             default=[], help="覆盖一个命名参数，可重复使用")
    for command in (inspect, section):
        command.add_argument("--target", help="需要测量的特征 ID，默认取最后一个")
    args = parser.parse_args(argv)
    try:
        if args.command in ("edit", "studio"):
            from .editor import serve

            if not 0 <= args.port <= 65535:
                parser.error("端口必须在 0 至 65535 之间")
            if args.command == "studio":
                serve(EXAMPLES["flange"](), port=args.port, studio=True)
            else:
                serve(Model.load(args.model), port=args.port)
            return 0
        overrides = dict(args.set)
        if args.command == "demo":
            model = EXAMPLES[args.example]()
        else:
            model = Model.load(args.model)
        if args.command == "inspect":
            metrics = measure(model.build(args.target, overrides=overrides))
        elif args.command == "section":
            metrics = cross_section(model.build(args.target, overrides=overrides), args.axis, args.position)
            if args.svg:
                if args.svg.resolve() == args.model.resolve():
                    raise ValueError("SVG 输出与输入模型需要使用不同的文件。")
                drawing = section_svg(metrics, title=model.name, target=args.target)
                args.svg.parent.mkdir(parents=True, exist_ok=True)
                args.svg.write_text(drawing, encoding="utf-8")
        else:
            metrics = export_model(model, args.out, overrides=overrides)
    except (OSError, ValueError, RuntimeError) as exc:
        parser.exit(1, f"建模失败：{exc}\n")
    print(json.dumps(metrics, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
