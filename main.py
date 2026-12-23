"""Tenmiyuka local readiness server; the AI modules are not implemented yet."""
from __future__ import annotations

import argparse
from contextlib import closing
import hashlib
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import sqlite3
import ssl
import sys
import threading
import time
import urllib.request
import uuid
import webbrowser

ROOT = Path(os.environ.get("TENMIYUKA_ROOT", Path(__file__).resolve().parent))
SAFE_MODE = os.environ.get("TENMIYUKA_SAFE_MODE") == "1"
HOST = "127.0.0.1"

# Isolated and embeddable Python omit the script directory from sys.path.
sys.path.append(str(Path(__file__).absolute().parent))
from storage import Database, StorageError

DB = Database(ROOT)
DB_ERRORS = (sqlite3.Error, OSError, StorageError)


def database_health():
    try:
        info = DB.status()
        return {"status": "readonly" if SAFE_MODE else "ready",
                "schema": info["schema"], "launches": info["launches"]}
    except DB_ERRORS:
        return {"status": "unavailable"}


def check_runtime() -> None:
    if sys.version_info < (3, 13):
        raise RuntimeError("Python 3.13 or newer required.")
    with closing(sqlite3.connect(":memory:")) as connection:
        if connection.execute("SELECT 1").fetchone() != (1,):
            raise RuntimeError("SQLite check failed.")
    if hashlib.sha256(b"Tenmiyuka").digest_size != 32:
        raise RuntimeError("SHA-256 check failed.")


def create_server(preferred: int = 0) -> ThreadingHTTPServer:
    token = uuid.uuid4().hex

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            port = self.server.server_port
            if self.headers.get("Host") not in {f"127.0.0.1:{port}", f"localhost:{port}"}:
                self.send_error(HTTPStatus.BAD_REQUEST)
                return
            if self.path == "/health":
                content = json.dumps({
                    "status": "ready", "name": "Tenmiyuka", "instance": token,
                    "mode": "safe" if SAFE_MODE else "normal",
                    "python": sys.version.split()[0], "sqlite": sqlite3.sqlite_version,
                    "node": bool(os.environ.get("TENMIYUKA_NODE")) and not SAFE_MODE,
                    "port": port, "database": database_health(),
                }).encode("utf-8")
                mime = "application/json; charset=utf-8"
            elif self.path == "/":
                content = (ROOT / "web/index.html").read_bytes()
                mime = "text/html; charset=utf-8"
            else:
                self.send_error(HTTPStatus.NOT_FOUND)
                return
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", mime)
            self.send_header("Content-Length", str(len(content)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(content)

        def log_message(self, fmt: str, *args: object) -> None:
            pass  # Avoid noisy request logs; no sensitive requests on this starter.

    class LocalServer(ThreadingHTTPServer):
        allow_reuse_address = False
        allow_reuse_port = False

    try:
        server = LocalServer((HOST, preferred), Handler)
    except OSError:
        if preferred == 0:
            raise
        print(f"Requested port {preferred} busy; choosing a free port.", flush=True)
        server = LocalServer((HOST, 0), Handler)
    server.daemon_threads = True
    server.instance = token
    return server


def open_when_ready(url: str, token: str) -> None:
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    for _ in range(40):
        try:
            with opener.open(url + "health", timeout=1) as response:
                status = json.load(response)
            if status["status"] == "ready" and status["instance"] == token:
                try:
                    if not webbrowser.open(url, new=2):
                        print(f"Open manually: {url}", flush=True)
                except Exception:
                    print(f"Open manually: {url}", flush=True)
                return
        except (OSError, ValueError, KeyError):
            time.sleep(0.25)
    print(f"Browser readiness timed out. URL: {url}", flush=True)


def serve(no_browser: bool) -> int:
    try:
        preferred = int(os.environ.get("TENMIYUKA_PORT", "0"))
        if not 0 <= preferred <= 65535:
            raise ValueError
    except ValueError:
        print("Invalid TENMIYUKA_PORT; choosing a free port.", flush=True)
        preferred = 0
    with create_server(preferred) as server:
        url = f"http://{HOST}:{server.server_port}/"
        logs = ROOT / "logs"
        logs.mkdir(exist_ok=True)
        state = logs / "server.json"
        temporary = logs / f"server-{server.instance}.tmp"
        temporary.write_text(json.dumps({
            "pid": os.getpid(), "url": url, "port": server.server_port,
            "instance": server.instance, "mode": "safe" if SAFE_MODE else "normal",
        }), "utf-8")
        if not SAFE_MODE:
            DB.record_launch()
        temporary.replace(state)
        print(f"Tenmiyuka ready: {url}", flush=True)
        print("Press Ctrl+C to stop.", flush=True)
        if not no_browser:
            threading.Thread(target=open_when_ready, args=(url, server.instance), daemon=True).start()
        try:
            server.serve_forever(poll_interval=0.25)
        except KeyboardInterrupt:
            print("Stopping Tenmiyuka.", flush=True)
        finally:
            try:
                if json.loads(state.read_text("utf-8")).get("instance") == server.instance:
                    state.unlink(missing_ok=True)
            except (OSError, ValueError):
                pass
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Tenmiyuka runtime")
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument("--backup-db", action="store_true")
    args = parser.parse_args()
    if args.backup_db or os.environ.get("TENMIYUKA_BACKUP_DB") == "1":
        print(f"SQLite backup: {DB.backup()}", flush=True)
        return 0
    check_runtime()
    try:
        if SAFE_MODE:
            DB.inspect()
        else:
            DB.initialize()
        print(f"SQLite database checked: {DB.path}", flush=True)
    except DB_ERRORS as exc:
        print(f"Database unavailable: {exc}", file=sys.stderr, flush=True)
        if not SAFE_MODE or args.check:
            return 1
    # Only the normal launcher may provide isolated, locked app dependencies.
    lock = ROOT / "requirements.lock"
    has_requirements = lock.is_file() and any(
        line.strip() and not line.lstrip().startswith("#")
        for line in lock.read_text("utf-8").splitlines()
    )
    if not SAFE_MODE and has_requirements and (ROOT / ".runtime/site-packages").is_dir():
        sys.path.append(str(ROOT / ".runtime/site-packages"))
    print(f"Tenmiyuka | Python {sys.version.split()[0]} | SQLite {sqlite3.sqlite_version}", flush=True)
    print(f"Project: {ROOT}", flush=True)
    print(f"Runtime check: OK ({'safe' if SAFE_MODE else 'normal'})", flush=True)
    if args.check:
        with create_server() as server:
            print(f"Local port check: OK ({server.server_port})", flush=True)
        return 0
    return serve(args.no_browser or os.environ.get("TENMIYUKA_NO_BROWSER") == "1")


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, RuntimeError, sqlite3.Error) as exc:
        print(f"Startup failed: {exc}", file=sys.stderr, flush=True)
        raise SystemExit(1)
