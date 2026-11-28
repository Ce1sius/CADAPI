"""Loopback HTTP interface for rebuilding and downloading a parametric model."""

import io
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib.resources import files
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZipFile

from .catalog import example_documents
from .drawing import section_svg
from .model import MAX_PATTERN_COUNT, Model, _json_object
from .output import export_model
from .preview import build_preview, render_preview
from .section import cross_section


_MAX_REQUEST = 1024 * 1024
_MAX_NESTED_COPIES = 4096
_SECTION_PATHS = ("/api/section", "/api/section.svg")
_POST_PATHS = ("/api/open", "/api/rebuild", "/api/feature", "/api/export", *_SECTION_PATHS)
_GET_PATHS = ("/", "/api/model", "/api/examples", "/studio-history.js")


def _json_bytes(value):
    return json.dumps(value, allow_nan=False, separators=(",", ":")).encode("utf-8")


def _export_zip(model, overrides):
    buffer = io.BytesIO()
    with TemporaryDirectory() as directory:
        export_model(model, directory, overrides=overrides)
        with ZipFile(buffer, "w", compression=ZIP_DEFLATED) as archive:
            for path in sorted(Path(directory).iterdir()):
                archive.write(path, arcname=path.name)
    return buffer.getvalue()


def _check_fields(path, body):
    if not isinstance(body, dict):
        raise ValueError("请求体必须是 JSON 对象。")
    if "model" in body and not isinstance(body["model"], dict):
        raise ValueError("model 必须是模型 JSON 对象。")
    if path == "/api/open":
        if set(body) != {"model"}:
            raise ValueError("打开模型需要 model 字段。")
        return
    required = {"overrides"}
    if path in _SECTION_PATHS:
        required.update(("axis", "position"))
    if path == "/api/feature" or (path in _SECTION_PATHS and "target" in body):
        required.add("target")
        if not isinstance(body.get("target"), str) or not body["target"].strip():
            raise ValueError("target 必须是有效的特征 ID。")
    if set(body) - {"model"} != required or not isinstance(body.get("overrides"), dict):
        raise ValueError(f"需要字段 {', '.join(sorted(required))}，可附加 model。overrides 必须是对象。")


def _check_pattern_expansion(model, overrides, target):
    """Bound multiplicative array expansion in documents submitted over HTTP."""
    features = model.features
    if not features:
        return
    target = features[-1]["id"] if target is None else target
    if not any(feature["id"] == target for feature in features):
        return  # The model builder reports the unknown target.
    needed = model._required_ids(target)
    parameters = model.parameters | overrides
    multipliers = {}
    for feature in features:
        key = feature["id"]
        if key not in needed:
            continue
        multiplier = max((multipliers[parent] for parent in feature["inputs"]), default=1)
        if feature["op"] in ("linear_pattern", "circular_pattern"):
            count = feature["args"]["count"]
            if isinstance(count, str):
                count = parameters[count]
            if type(count) in (int, float) and 1 <= count <= MAX_PATTERN_COUNT:
                multiplier *= count
            if multiplier > _MAX_NESTED_COPIES:
                raise ValueError(
                    f"特征 {key!r} 的嵌套阵列累计倍率超过网页构建上限 {_MAX_NESTED_COPIES}。"
                )
        multipliers[key] = multiplier


class _EditorHandler(BaseHTTPRequestHandler):
    def _respond(self, status, content, mime, filename=None):
        self.send_response(status)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(content)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        if filename:
            self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
        self.end_headers()
        if self.command != "HEAD":
            try:
                self.wfile.write(content)
            except (BrokenPipeError, ConnectionResetError):
                pass  # A newer slider request or a closed tab can cancel the response.

    def send_error(self, code, message=None, explain=None):
        self.close_connection = True
        self._respond(code, _json_bytes({"error": message or self.responses[code][0]}),
                      "application/json")

    def _is_local_request(self):
        port = self.server.server_port
        suffix = "" if port == 80 else f":{port}"
        host = self.headers.get("Host", "").lower()
        if host not in {f"127.0.0.1{suffix}", f"localhost{suffix}"}:
            self.send_error(403, "请使用服务启动时显示的本机地址。")
            return False
        origin = self.headers.get("Origin")
        if origin is not None and origin.lower() != f"http://{host}":
            self.send_error(403, "请求来源与本地编辑器地址不一致。")
            return False
        return True

    def do_GET(self):
        if not self._is_local_request():
            return
        if self.path == "/":
            self._respond(200, self.server.initial_page, "text/html; charset=utf-8")
        elif self.path == "/api/model":
            self._respond(200, self.server.source_json, "application/json")
        elif self.path == "/api/examples":
            self._respond(200, self.server.examples_json, "application/json")
        elif self.path == "/studio-history.js":
            self._respond(200, files(__package__).joinpath("history.js").read_bytes(),
                          "text/javascript; charset=utf-8")
        elif self.path == "/favicon.ico":
            self._respond(204, b"", "image/x-icon")
        elif self.path in _POST_PATHS:
            self.send_error(405, "此接口需要 POST 请求。")
        else:
            self.send_error(404, "路径不存在。")

    def do_POST(self):
        if not self._is_local_request():
            return
        if self.path not in _POST_PATHS:
            self.send_error(405 if self.path in _GET_PATHS else 404, "该路径不支持 POST 请求。")
            return
        if self.headers.get_content_type() != "application/json":
            self.send_error(415, "请求体需要 application/json。")
            return
        try:
            length = int(self.headers.get("Content-Length", ""))
        except ValueError:
            self.send_error(411, "请提供有效的 Content-Length。")
            return
        if length < 0 or length > _MAX_REQUEST:
            self.send_error(413, "请求体大小超出允许范围。")
            return
        try:
            body = json.loads(self.rfile.read(length).decode("utf-8"),
                              object_pairs_hook=_json_object)
            _check_fields(self.path, body)
        except (ValueError, RecursionError) as exc:
            self.send_error(400, str(exc))
            return

        try:
            model = self.server.model
            overrides = body.get("overrides", {})
            target = body.get("target")
            if "model" in body:
                model = Model.from_dict(body["model"])
                _check_pattern_expansion(model, overrides, target)
            # Native STEP exchange uses process-wide kernel settings. Serialize
            # modeling work while letting the browser open other connections.
            with self.server.kernel_lock:
                if self.path == "/api/export":
                    content = _export_zip(model, overrides)
                elif self.path in _SECTION_PATHS:
                    # Moving a plane reuses the same B-rep. Keep only the last
                    # model/parameter/feature combination under the kernel lock.
                    key = _json_bytes([body.get("model"), overrides, target])
                    if key != self.server.section_key:
                        shape = model.build(target=target, overrides=overrides)
                        self.server.section_shape = shape
                        self.server.section_key = key
                    data = cross_section(self.server.section_shape, body["axis"], body["position"])
                    if self.path == "/api/section.svg":
                        content = section_svg(data, title=model.name, target=target).encode("utf-8")
                    else:
                        content = _json_bytes(data)
                else:
                    _, data = build_preview(model, overrides, target=target,
                                            require_solid="model" not in body)
                    data["live"] = True
                    if self.path == "/api/open":
                        data.update(source_model=model.to_dict(), embedded=True)
                        content = render_preview(data).encode("utf-8")
                    else:
                        content = _json_bytes(data)
        except ValueError as exc:
            self.send_error(422, str(exc))
            return
        except (OSError, RuntimeError) as exc:
            self.send_error(500, f"生成模型失败：{exc}")
            return
        if self.path == "/api/export":
            self._respond(200, content, "application/zip", "cad-model.zip")
        elif self.path == "/api/section.svg":
            self._respond(200, content, "image/svg+xml; charset=utf-8", "section.svg")
        elif self.path == "/api/open":
            self._respond(200, content, "text/html; charset=utf-8")
        else:
            self._respond(200, content, "application/json")


def create_server(model: Model, port: int = 0, *, studio=False) -> ThreadingHTTPServer:
    """Create a loopback editor. Port zero lets the OS select an available port."""
    if type(port) is not int or not 0 <= port <= 65535:
        raise ValueError("端口必须是 0 至 65535 之间的整数。")
    source = model.to_dict()
    snapshot = Model.from_dict(source)
    if studio:
        page = files(__package__).joinpath("studio.html").read_bytes()
    else:
        _, initial = build_preview(snapshot)
        page = render_preview(dict(initial, live=True)).encode("utf-8")
    examples = _json_bytes({"examples": example_documents()})
    server = ThreadingHTTPServer(("127.0.0.1", port), _EditorHandler)
    server.model = snapshot
    server.kernel_lock = threading.Lock()
    server.section_key = None
    server.section_shape = None
    server.initial_page = page
    server.source_json = _json_bytes(source)
    server.examples_json = examples
    return server


def serve(model: Model, port: int = 8765, *, studio=False):
    """Serve the local editor until interrupted."""
    with create_server(model, port, studio=studio) as server:
        title = "CAD 工作台" if studio else "CAD 编辑器"
        print(f"本地 {title}：http://127.0.0.1:{server.server_port}/  （Ctrl+C 停止）",
              flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
