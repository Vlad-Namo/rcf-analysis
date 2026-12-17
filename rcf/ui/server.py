"""Local web UI: a stdlib HTTP server exposing projects, config, runs and
results as a small JSON API, plus the static page that drives it.

Runs are `rcf` CLI subprocesses with their output captured, so the UI is a
thin wrapper over the CLI and nothing in the pipeline knows it exists.
"""

import json
import mimetypes
import os
import shutil
import subprocess
import sys
import threading
import tomllib
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from .. import config, manifest, projects
from ..stages import STAGES

STATIC = Path(__file__).parent / "static"
PACKAGE_PARENT = Path(__file__).resolve().parents[2]


class HTTPError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


# --------------------------------------------------------------------------
# runs
# --------------------------------------------------------------------------

class Runs:
    def __init__(self, repo):
        self.repo = repo
        self.runs = {}
        self.lock = threading.Lock()

    def start(self, argv):
        # The package's own parent goes on PYTHONPATH so `-m rcf` resolves whether
        # running from a checkout or an install; -u streams the log unbuffered.
        path = os.pathsep.join(filter(None, [str(PACKAGE_PARENT), os.environ.get("PYTHONPATH")]))
        proc = subprocess.Popen(
            [sys.executable, "-u", "-m", "rcf", *argv], cwd=self.repo,
            env={**os.environ, "PYTHONPATH": path},
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, bufsize=1,
        )
        with self.lock:
            run = {"id": str(len(self.runs) + 1), "argv": argv, "status": "running",
                   "log": [], "proc": proc}
            self.runs[run["id"]] = run
        threading.Thread(target=self._pump, args=(run,), daemon=True).start()
        return run["id"]

    def _pump(self, run):
        for line in run["proc"].stdout:
            run["log"].append(line.rstrip("\n"))
        code = run["proc"].wait()
        run["status"] = "done" if code == 0 else "stopped" if code < 0 else "failed"

    @staticmethod
    def public(run):
        return {key: value for key, value in run.items() if key != "proc"}

    def get(self, run_id):
        if run_id not in self.runs:
            raise HTTPError(404, f"no run {run_id}")
        return self.public(self.runs[run_id])

    def stop(self, run_id):
        run = self.runs.get(run_id)
        if run and run["status"] == "running":
            run["proc"].terminate()
        return self.get(run_id)


# --------------------------------------------------------------------------
# api
# --------------------------------------------------------------------------

def _project(repo, name):
    root = projects.root(repo, name)
    if not root.is_dir():
        raise HTTPError(404, f"no project {name!r}")
    return root


def _safe(root, relative):
    path = (root / relative).resolve()
    if not path.is_relative_to(root.resolve()):
        raise HTTPError(403, "path escapes the project")
    return path


def _name(body):
    name = (body.get("name") or "").strip()
    if not name or "/" in name or "\\" in name or name.startswith("."):
        raise HTTPError(400, "project name must be a plain directory name")
    return name


def _summary(repo, name):
    cfg = config.load(_project(repo, name), repo)
    mode = cfg.section("colour_space")["mode"]
    if not cfg.input_dir.is_dir():
        return manifest.summary([], {})
    return manifest.summary(manifest.scan(cfg.input_dir, mode),
                            manifest.backgrounds(cfg.input_dir, mode))


def _import(repo, name, source):
    root = _project(repo, name)
    src = Path(source).expanduser()
    if not src.is_dir():
        raise HTTPError(400, f"not a directory: {source}")
    projects.clean(root)
    shutil.copytree(src, root / "Input", dirs_exist_ok=True)
    return _summary(repo, name)


def _config(method, repo, name, body):
    root = _project(repo, name)
    path = root / "config.toml"
    if method == "PUT":
        text = body.get("text", "")
        try:
            tomllib.loads(text)
        except tomllib.TOMLDecodeError as error:
            raise HTTPError(400, f"invalid TOML: {error}")
        path.write_text(text)
    return {"text": path.read_text() if path.exists() else "",
            "effective": config.load(root, repo).data}


def _options(repo, name):
    cfg = config.load(_project(repo, name), repo)
    return {"modes": cfg.section("modes"), "selections": list(cfg.section("selections")),
            "stages": list(STAGES)}


def _output(repo, name):
    project = _project(repo, name)
    root = project / "Output"
    files = sorted(p for p in root.rglob("*") if p.is_file()) if root.is_dir() else []
    return {"files": [{"path": str(p.relative_to(project)), "size": p.stat().st_size}
                      for p in files]}


def _browse(path):
    directory = Path(path).expanduser().resolve()
    if not directory.is_dir():
        raise HTTPError(400, f"not a directory: {path}")
    dirs = sorted(p.name for p in directory.iterdir() if p.is_dir() and not p.name.startswith("."))
    return {"path": str(directory), "parent": str(directory.parent), "dirs": dirs}


def _argv(body):
    argv = [*(body.get("words") or ["default"]),
            "--project", body.get("project", "default"),
            "--selection", body.get("selection", "all")]
    if body.get("force"):
        argv.append("--force")
    if body.get("reset"):
        argv.append("--reset")
    return argv


def route(method, parts, query, body, repo, runs):
    head = parts[0] if parts else None

    if head == "projects":
        if len(parts) == 1:
            if method == "GET":
                return {"projects": projects.names(repo)}
            if method == "POST":
                return {"created": str(projects.create(repo, _name(body)))}
        name, action = parts[1], parts[2] if len(parts) > 2 else None
        if action is None and method == "DELETE":
            _project(repo, name)
            projects.delete(repo, name)
            return {"deleted": name}
        if action == "clean" and method == "POST":
            projects.clean(_project(repo, name))
            return {"cleaned": name}
        if action == "input" and method == "GET":
            return _summary(repo, name)
        if action == "import" and method == "POST":
            return _import(repo, name, body.get("source", ""))
        if action == "config" and method in ("GET", "PUT"):
            return _config(method, repo, name, body)
        if action == "options" and method == "GET":
            return _options(repo, name)
        if action == "output" and method == "GET":
            return _output(repo, name)
        if action == "file" and method == "GET":
            return _safe(_project(repo, name), query.get("path", ""))

    if head == "browse" and method == "GET":
        return _browse(query.get("path") or str(Path.home()))

    if head == "runs":
        if len(parts) == 1:
            if method == "GET":
                return {"runs": [Runs.public(run) for run in runs.runs.values()]}
            if method == "POST":
                return {"id": runs.start(_argv(body))}
        if len(parts) == 2 and method == "GET":
            return runs.get(parts[1])
        if len(parts) == 3 and parts[2] == "stop" and method == "POST":
            return runs.stop(parts[1])

    raise HTTPError(404, f"no route {method} /api/{'/'.join(parts)}")


# --------------------------------------------------------------------------
# http
# --------------------------------------------------------------------------

class Handler(BaseHTTPRequestHandler):
    repo = None
    runs = None

    def log_message(self, *args):
        pass

    def _body(self):
        length = int(self.headers.get("Content-Length") or 0)
        return json.loads(self.rfile.read(length)) if length else {}

    def _send(self, status, data, content_type):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _json(self, status, payload):
        self._send(status, json.dumps(payload).encode(), "application/json")

    def _file(self, path):
        if not path.is_file():
            raise HTTPError(404, f"no file {path.name}")
        mime = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        self._send(200, path.read_bytes(), mime)

    def _handle(self):
        url = urlparse(self.path)
        parts = [p for p in url.path.split("/") if p]
        query = {key: values[0] for key, values in parse_qs(url.query).items()}
        try:
            if not parts:
                return self._file(STATIC / "index.html")
            if parts[0] == "static":
                return self._file(_safe(STATIC, "/".join(parts[1:])))
            if parts[0] != "api":
                raise HTTPError(404, "not found")
            result = route(self.command, parts[1:], query, self._body(), self.repo, self.runs)
            self._file(result) if isinstance(result, Path) else self._json(200, result)
        except HTTPError as error:
            self._json(error.status, {"error": str(error)})
        except Exception as error:
            self._json(500, {"error": f"{type(error).__name__}: {error}"})

    do_GET = do_POST = do_PUT = do_DELETE = _handle


def serve(repo, port=8765, open_browser=True):
    Handler.repo = Path(repo)
    Handler.runs = Runs(Path(repo))
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    url = f"http://127.0.0.1:{port}/"
    print(f"rcf-analysis ui at {url}  (ctrl-c to stop)")
    if open_browser:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
