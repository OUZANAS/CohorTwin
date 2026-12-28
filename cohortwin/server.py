"""Loopback-only HTTP facade. No filesystem serving, database downloads or request logs."""

import json
import socket
import sqlite3
from contextlib import closing
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from .assistant import plan
from .challenges import probe
from .privacy import ReleaseHistory
from .query import InvalidQuery, count
from .research import public_stages
from .rules import HERE, INGREDIENTS, UNITS
from .study import compare, follow_up

STATIC = {
    "/": ("index.html", "text/html"),
    "/app.js": ("app.js", "text/javascript"),
    "/ask.js": ("ask.js", "text/javascript"),
    "/ask.css": ("ask.css", "text/css"),
    "/style.css": ("style.css", "text/css"),
    "/brand.svg": ("brand.svg", "image/svg+xml"),
}


def connect(path):
    db = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)
    db.execute("PRAGMA query_only=ON")
    return db


def summary(db):
    payload = json.loads(db.execute("SELECT payload FROM report").fetchone()[0])
    # Reapply the public policy even when opening a previous build.
    study = payload["research"]
    study["stages"] = public_stages(study["stages"])
    if study["stages"][-2] is None:
        study["bands"] = []
    if study["stages"][0] is None:
        payload["files"] = {}
    return payload


def unique(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise InvalidQuery()
    return result


class Handler(BaseHTTPRequestHandler):
    server_version = "CohorTwin"
    sys_version = ""

    def log_message(self, *args):
        pass

    def send_error(self, code, *args, **kwargs):
        self.reply(code, {"error": "request_rejected"})

    def reply(self, status, payload, mime="application/json"):
        data = payload if isinstance(payload, bytes) else json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("Content-Type", mime + "; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Cache-Control", "no-store")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; style-src 'self' 'unsafe-inline'; "
            "object-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'",
        )
        self.end_headers()
        self.wfile.write(data)

    def allowed(self):
        hosts = {
            f"{host}:{self.server.server_port}" for host in ("localhost", "127.0.0.1")
        }
        return self.headers.get("Host") in hosts and (
            not self.headers.get("Origin")
            or self.headers.get("Origin") == "http://" + self.headers.get("Host", "")
        )

    def do_GET(self):
        if not self.allowed():
            return self.send_error(403)
        if self.path in STATIC:
            file, mime = STATIC[self.path]
            return self.reply(200, (HERE / "web" / file).read_bytes(), mime)
        if self.path == "/api/report":
            with closing(connect(self.server.db_path)) as db:
                return self.reply(200, summary(db))
        if self.path == "/api/catalog":
            return self.reply(
                200,
                {
                    "drugs": sorted(INGREDIENTS),
                    "units": UNITS,
                    "openai": self.server.planner is not None,
                    "models": getattr(self.server.planner, "models", ()),
                },
            )
        self.send_error(404)

    def do_POST(self):
        if not self.allowed():
            return self.send_error(403)
        if self.headers.get_content_type() != "application/json":
            return self.send_error(415)
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size <= 4096:
                return self.send_error(413)
            body = json.loads(
                self.rfile.read(size).decode("utf-8"), object_pairs_hook=unique
            )
            if self.path == "/api/probe" and body == {}:
                return self.reply(200, probe())
            if self.path == "/api/plan":
                return self.reply(200, plan(body, self.server.planner))
            if self.path == "/api/study-plan":
                return self.reply(200, follow_up(body, self.server.planner))
            if self.path == "/api/models":
                if body != {} or self.server.planner is None:
                    raise InvalidQuery()
                return self.reply(200, self.server.planner.list_models())
            if self.path not in {"/api/count", "/api/study-compare"}:
                return self.send_error(404)
            with closing(connect(self.server.db_path)) as db:
                def read_count(query):
                    result = count(db, query, history=self.server.history)
                    return (403 if "withheld" in result else 200), result

                if self.path == "/api/study-compare":
                    bands = summary(db)["research"]["bands"]
                    return self.reply(*compare(body, read_count, bands))
                return self.reply(*read_count(body))
        except (InvalidQuery, ValueError, RecursionError, OverflowError):
            self.reply(400, {"error": "invalid_query"})
        except (OSError, sqlite3.Error, RuntimeError):
            self.reply(500, {"error": "operation_failed"})


class LocalServer(ThreadingHTTPServer):
    """Prevent two Windows processes from sharing the same dashboard port."""

    allow_reuse_address = not hasattr(socket, "SO_EXCLUSIVEADDRUSE")

    def server_bind(self):
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


def create_server(path, port, planner=None):
    with closing(connect(path)) as db:
        history = ReleaseHistory.from_dashboard(db, summary(db)["research"])
    server = LocalServer(("127.0.0.1", port), Handler)
    server.db_path = path
    server.history = history
    server.planner = planner
    return server


def serve(path, port, launch=False, planner=None):
    with create_server(path, port, planner) as server:
        print(
            f"Open http://127.0.0.1:{server.server_port}  |  Ctrl+C to stop", flush=True
        )
        if launch:
            import webbrowser

            target = "#ask" if planner is not None else ""
            webbrowser.open(f"http://127.0.0.1:{server.server_port}/{target}")
        server.serve_forever()
