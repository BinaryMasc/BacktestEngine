# author: Claude Opus 5.5, Claude Fable 5.2
# hypothesis: n/a (tooling) - serve the research dashboard privately on the loopback interface
# version: 1.2.0

"""Loopback-only HTTP server for the research dashboard (standard library only)."""

import argparse
from datetime import datetime, timezone
from http import HTTPStatus
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import threading
import time
import traceback
import uuid
from urllib.parse import parse_qs, urlparse

from dashboard import catalog
from dashboard.catalog import PROJECT_ROOT, PathError, resolve_project_path

STATIC_DIR = Path(__file__).resolve().parent / "static"
DASHBOARD_RESULTS = "results/dashboard"
MAX_BODY = 1_000_000
CONFIG_FIELDS = {"initial_balance", "leverage", "slippage", "commission", "entry_equity_fraction",
                 "maintenance_margin_rate", "source_timeframe", "timestamp_unit"}


def python_executable():
    for candidate in (PROJECT_ROOT / ".venv/bin/python", PROJECT_ROOT / "venv/bin/python"):
        if candidate.is_file():
            return str(candidate)
    return sys.executable


# --------------------------------------------------------------------------- jobs

class Job:
    def __init__(self, kind, command, title, output=None):
        self.id = uuid.uuid4().hex[:12]
        self.kind, self.command, self.title, self.output = kind, command, title, output
        self.log = []
        self.status = "running"
        self.returncode = None
        self.started = time.time()
        self.finished = None
        self.process = None

    def as_dict(self, offset=0):
        return {"id": self.id, "kind": self.kind, "title": self.title, "status": self.status,
                "returncode": self.returncode, "started": self.started, "finished": self.finished,
                "output": self.output, "command": " ".join(self.command),
                "log": self.log[offset:], "logLength": len(self.log)}


class JobManager:
    def __init__(self):
        self.jobs = {}
        self.lock = threading.Lock()

    def start(self, kind, command, title, output=None):
        job = Job(kind, command, title, output)
        with self.lock:
            self.jobs[job.id] = job
            # Keep the 50 most recent jobs.
            for old in sorted(self.jobs.values(), key=lambda j: j.started)[:-50]:
                self.jobs.pop(old.id, None)
        threading.Thread(target=self._run, args=(job,), daemon=True).start()
        return job

    def _run(self, job):
        env = dict(os.environ, PYTHONUNBUFFERED="1", PYTHONPATH=str(PROJECT_ROOT))
        try:
            job.process = subprocess.Popen(job.command, cwd=PROJECT_ROOT, env=env, stdout=subprocess.PIPE,
                                           stderr=subprocess.STDOUT, text=True, bufsize=1)
            for line in job.process.stdout:
                job.log.append(line.rstrip("\n"))
                if len(job.log) > 20000:
                    del job.log[:5000]
            job.returncode = job.process.wait()
            job.status = "passed" if job.returncode == 0 else "failed"
        except Exception as error:  # pragma: no cover - surfaced in the UI
            job.log.append(f"Dashboard error: {error}")
            job.status = "failed"
        job.finished = time.time()

    def get(self, job_id):
        return self.jobs.get(job_id)

    def cancel(self, job_id):
        job = self.jobs.get(job_id)
        if job and job.process and job.status == "running":
            job.process.terminate()
            job.status = "cancelled"
        return job

    def listing(self):
        return [j.as_dict(offset=len(j.log)) for j in sorted(self.jobs.values(), key=lambda j: -j.started)]


JOBS = JobManager()


# --------------------------------------------------------------------------- API

def _slug(text):
    return re.sub(r"[^A-Za-z0-9_.-]+", "-", str(text)).strip("-") or "run"


def start_backtest(body):
    data = resolve_project_path(body.get("data"))
    strategy = resolve_project_path(body.get("strategy"))
    config = resolve_project_path(body.get("config") or "config.json")
    class_name = body.get("className") or "Strategy"
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", class_name):
        raise PathError("Invalid class name.")
    timeframe = (body.get("timeframe") or "").strip()
    if timeframe and not re.fullmatch(r"[A-Za-z0-9]+", timeframe):
        raise PathError("Invalid timeframe.")
    overrides = {}
    for key, value in (body.get("overrides") or {}).items():
        if key in CONFIG_FIELDS and value not in (None, ""):
            overrides[key] = value if key in ("source_timeframe", "timestamp_unit") else float(value)
    symbol = catalog.normalize_symbol(body.get("symbol")) or catalog.symbol_from_csv(data) or "UNKNOWN"
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    name = body.get("outputName") or f"{strategy.stem}-{class_name}-{timeframe or 'raw'}-{stamp}"
    output = PROJECT_ROOT / DASHBOARD_RESULTS / symbol / f"{_slug(name)}.json"
    command = [python_executable(), "-m", "dashboard.runner", "--data", catalog.rel(data),
               "--strategy", catalog.rel(strategy), "--class-name", class_name,
               "--config", catalog.rel(config), "--config-overrides", json.dumps(overrides),
               "--symbol", symbol, "--output", catalog.rel(output)]
    if timeframe:
        command += ["--timeframe", timeframe]
    title = f"Backtest {strategy.stem}:{class_name} on {symbol} {timeframe or 'raw'}"
    return JOBS.start("backtest", command, title, output=catalog.rel(output))


def start_tests(body):
    pattern = body.get("pattern") or "test*.py"
    if not re.fullmatch(r"[A-Za-z0-9_*.\-]+", pattern):
        raise PathError("Invalid pattern.")
    directory = body.get("directory") or "tests"
    start = resolve_project_path(directory)
    command = [python_executable(), "-m", "unittest", "discover", "-v", "-s", catalog.rel(start), "-p", pattern]
    if (start / "__init__.py").is_file():
        command += ["-t", "."]
    return JOBS.start("tests", command, f"unittest {catalog.rel(start)} ({pattern})")


def compare(paths):
    rows = []
    for path in paths:
        detail = catalog.result_detail(resolve_project_path(path))
        rows.append({"summary": detail["summary"], "stats": detail["stats"], "report": detail["report"],
                     "equity": detail["series"]["equity"], "drawdown": detail["series"]["drawdown"],
                     "monthly": detail["monthly"]})
    return {"rows": rows}


def read_config():
    try:
        return json.loads((PROJECT_ROOT / "config.json").read_text())
    except (OSError, ValueError):
        return {}


# --------------------------------------------------------------------------- HTTP

class Handler(SimpleHTTPRequestHandler):
    server_version = "BacktestDashboard/1.0"

    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(STATIC_DIR), **kwargs)

    def log_message(self, fmt, *args):
        if os.environ.get("DASHBOARD_VERBOSE"):
            super().log_message(fmt, *args)

    def _host_ok(self):
        # Reject DNS-rebinding requests: only loopback host names are served.
        host = (self.headers.get("Host") or "").rsplit(":", 1)[0].strip("[]").lower()
        return host in ("127.0.0.1", "localhost", "::1")

    def _origin_ok(self):
        origin = self.headers.get("Origin")
        if not origin:
            return True
        return urlparse(origin).hostname in ("127.0.0.1", "localhost", "::1")

    def _send_json(self, payload, status=HTTPStatus.OK):
        body = json.dumps(payload, allow_nan=False, default=str).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def end_headers(self):
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Content-Security-Policy",
                         "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:")
        super().end_headers()

    def _error(self, message, status=HTTPStatus.BAD_REQUEST):
        self._send_json({"error": message}, status)

    def do_GET(self):
        if not self._host_ok():
            return self._error("Forbidden host.", HTTPStatus.FORBIDDEN)
        url = urlparse(self.path)
        if not url.path.startswith("/api/"):
            if url.path in ("", "/"):
                self.path = "/index.html"
            return super().do_GET()
        query = {k: v[-1] for k, v in parse_qs(url.query).items()}
        try:
            self._send_json(self._get(url.path, query))
        except PathError as error:
            self._error(str(error), HTTPStatus.NOT_FOUND)
        except Exception as error:
            traceback.print_exc()
            self._error(f"{type(error).__name__}: {error}", HTTPStatus.INTERNAL_SERVER_ERROR)

    def _get(self, path, query):
        if path == "/api/overview":
            return {"strategies": catalog.list_strategies(), "results": catalog.list_results(),
                    "research": catalog.list_research(), "data": catalog.list_data_files(),
                    "config": read_config(), "root": PROJECT_ROOT.name}
        if path == "/api/strategies":
            return catalog.list_strategies()
        if path == "/api/results":
            return catalog.list_results()
        if path == "/api/research/search":
            return catalog.search_research(query.get("q", "")[:200])
        if path == "/api/result":
            return catalog.result_detail(resolve_project_path(query.get("path")))
        if path == "/api/benchmarks":
            return catalog.result_benchmarks(resolve_project_path(query.get("path")))
        if path == "/api/compare":
            return compare([p for p in query.get("paths", "").split(",") if p])
        if path == "/api/file":
            target = resolve_project_path(query.get("path"))
            if target.suffix not in (".md", ".py", ".json", ".txt", ".csv") or target.stat().st_size > 5_000_000:
                raise PathError("File type not viewable.")
            if target.suffix == ".csv":
                with target.open(encoding="utf-8", errors="replace") as file:
                    return {"path": catalog.rel(target), "text": "".join(file.readline() for _ in range(50))}
            return {"path": catalog.rel(target), "text": target.read_text(encoding="utf-8", errors="replace")}
        if path == "/api/candles":
            def num(name):
                return int(float(query[name])) if query.get(name) else None
            return catalog.candle_window(query.get("data"), query.get("timeframe") or None,
                                         num("start"), num("end"), min(num("max") or 1200, 5000),
                                         source_timeframe=query.get("source_timeframe") or None,
                                         timestamp_unit=query.get("timestamp_unit") or None)
        if path == "/api/jobs":
            return JOBS.listing()
        if path.startswith("/api/jobs/"):
            job = JOBS.get(path.rsplit("/", 1)[-1])
            if not job:
                raise PathError("Unknown job.")
            return job.as_dict(int(query.get("offset") or 0))
        raise PathError("Unknown endpoint.")

    def do_POST(self):
        if not self._host_ok() or not self._origin_ok():
            return self._error("Forbidden origin.", HTTPStatus.FORBIDDEN)
        if "application/json" not in (self.headers.get("Content-Type") or ""):
            return self._error("Expected application/json.", HTTPStatus.UNSUPPORTED_MEDIA_TYPE)
        length = int(self.headers.get("Content-Length") or 0)
        if length > MAX_BODY:
            return self._error("Body too large.", HTTPStatus.REQUEST_ENTITY_TOO_LARGE)
        try:
            body = json.loads(self.rfile.read(length) or b"{}")
            if not isinstance(body, dict):
                raise ValueError("Expected a JSON object.")
            path = urlparse(self.path).path
            if path == "/api/run":
                job = start_backtest(body)
            elif path == "/api/tests":
                job = start_tests(body)
            elif path.startswith("/api/jobs/") and path.endswith("/cancel"):
                job = JOBS.cancel(path.split("/")[3])
                if not job:
                    raise PathError("Unknown job.")
            else:
                raise PathError("Unknown endpoint.")
            self._send_json(job.as_dict())
        except (PathError, ValueError, TypeError) as error:
            self._error(str(error))


def serve(host="127.0.0.1", port=8765):
    if host not in ("127.0.0.1", "localhost", "::1"):
        raise SystemExit("The dashboard only binds to a loopback address.")
    server = ThreadingHTTPServer((host, port), Handler)
    server.daemon_threads = True
    print(f"Backtest dashboard: http://{host}:{port}/  (Ctrl+C to stop)")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


def main(argv=None):
    parser = argparse.ArgumentParser(description="Serve the private Backtest Engine dashboard.")
    parser.add_argument("--host", default="127.0.0.1", help="Loopback address to bind (default 127.0.0.1).")
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args(argv)
    serve(args.host, args.port)


if __name__ == "__main__":
    main()
