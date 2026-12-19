"""Loopback HTTP interface for Paideia's pilot and optional private reader."""

from __future__ import annotations

import argparse
from hashlib import file_digest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
from shutil import copyfileobj
import sqlite3
from urllib.parse import urlsplit

from . import cmi5 as cmi5_module
from .core import PilotError, Store
from .frameworks_graph import original_pdf, project_graph
from .private_feed import open_private_feed, reader_posts

STATIC = Path(__file__).parent / "static"
FILES = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
    "/style.css": ("style.css", "text/css; charset=utf-8"),
    "/masthead.css": ("masthead.css", "text/css; charset=utf-8"),
}
READER_FILES = {
    "/frameworks": ("frameworks.html", "text/html; charset=utf-8"),
    "/frameworks.js": ("frameworks.js", "text/javascript; charset=utf-8"),
    "/frameworks.css": ("frameworks.css", "text/css; charset=utf-8"),
}
CMI5_FILES = {
    "/cmi5": ("cmi5.html", "text/html; charset=utf-8"),
    "/cmi5.js": ("cmi5.js", "text/javascript; charset=utf-8"),
    "/games": ("games.html", "text/html; charset=utf-8"),
    "/feed": ("feed.html", "text/html; charset=utf-8"),
    "/feed.js": ("feed.js", "text/javascript; charset=utf-8"),
    "/feed.css": ("feed.css", "text/css; charset=utf-8"),
    "/results.js": ("results.js", "text/javascript; charset=utf-8"),
}
CMI5_PREFIXES = ("/xapi/", "/cmi5/", "/api/cmi5/", "/api/feed")
GRAPH_FILES = {
    "/frameworks/graph": ("frameworks-graph.html", "text/html; charset=utf-8"),
    "/frameworks-graph.js": ("frameworks-graph.js", "text/javascript; charset=utf-8"),
    "/frameworks-graph.css": ("frameworks-graph.css", "text/css; charset=utf-8"),
}


def handler_for(store: Store, private_feed=None, learning=None):
    graph_enabled = private_feed is not None and private_feed.graph_topics is not None

    class Handler(BaseHTTPRequestHandler):
        server_version = "PaideiaPilot/0.1"

        def _json(self, status: int, payload: dict | list | None):
            body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("Cross-Origin-Resource-Policy", "same-origin")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Security-Policy", "default-src 'self'; script-src 'self'; style-src 'self'; connect-src 'self'")
            self.end_headers()
            self.wfile.write(body)

        def _allowed_host(self) -> bool:
            host = self.headers.get("Host", "")
            return host in {f"127.0.0.1:{self.server.server_port}", f"localhost:{self.server.server_port}"}

        def _cmi5(self, method: str) -> bool:
            """cmi5 launch, course content and the local LRS (D-058). True when the request was answered."""
            parts = urlsplit(self.path)
            if learning is None or not parts.path.startswith(CMI5_PREFIXES):
                return False
            if method != "GET":
                origin = self.headers.get("Origin")
                if origin not in (None, f"http://127.0.0.1:{self.server.server_port}", f"http://localhost:{self.server.server_port}"):
                    self._json(403, {"error": "Cross-origin request refused"})
                    return True
            try:
                length = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                length = -1
            if length < 0 or length > cmi5_module.MAX_BODY:
                self._json(413, {"error": "Request too large"})
                return True
            body = self.rfile.read(length) if length else b""
            status, headers, out = cmi5_module.handle(learning, method, parts.path, parts.query, self.headers, body,
                                                      f"http://{self.headers.get('Host')}")
            self.send_response(status)
            for name, value in headers.items():
                self.send_header(name, value)
            self.send_header("Content-Length", str(len(out)))
            self.send_header("Cross-Origin-Resource-Policy", "same-origin")
            if "Content-Security-Policy" not in headers:
                self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(out)
            return True

        def do_PUT(self):
            if not self._allowed_host():
                self._json(403, {"error": "Loopback host required"})
            elif not self._cmi5("PUT"):
                self._json(404, {"error": "Not found"})

        def do_DELETE(self):
            if not self._allowed_host():
                self._json(403, {"error": "Loopback host required"})
            elif not self._cmi5("DELETE"):
                self._json(404, {"error": "Not found"})

        def do_GET(self):
            if not self._allowed_host():
                self._json(403, {"error": "Loopback host required"})
                return
            if self._cmi5("GET"):
                return
            path = urlsplit(self.path).path
            asset = (FILES.get(path) or (READER_FILES.get(path) if private_feed is not None else None)
                     or (GRAPH_FILES.get(path) if graph_enabled else None)
                     or (CMI5_FILES.get(path) if learning is not None else None))
            if asset:
                filename, mime = asset
                body = (STATIC / filename).read_bytes()
                self.send_response(200)
                self.send_header("Content-Type", mime)
                self.send_header("Content-Length", str(len(body)))
                self.send_header("X-Content-Type-Options", "nosniff")
                self.send_header("Cache-Control", "no-store")
                self.send_header("Content-Security-Policy", "default-src 'self'; script-src 'self'; style-src 'self'; connect-src 'self'; frame-ancestors 'none'; form-action 'none'")
                self.end_headers()
                self.wfile.write(body)
            elif path == "/api/state":
                self._json(200, {"summary": store.summary(), "objects": store.objects(), "mode": "synthetic-only",
                                 "private_feed": private_feed is not None, "knowledge_graph": graph_enabled,
                                 "cmi5": learning is not None})
            elif path == "/api/next":
                self._json(200, {"next": store.next_object()})
            elif path == "/api/frameworks" and private_feed is not None:
                try:
                    self._json(200, {"posts": reader_posts(private_feed), "knowledge_graph": graph_enabled})
                except (OSError, sqlite3.Error, ValueError):
                    self._json(503, {"error": "The private feed is unavailable. Try reloading the posts."})
            elif path == "/api/frameworks/graph" and graph_enabled:
                try:
                    graph, _ = project_graph(private_feed)
                    self._json(200, graph)
                except (OSError, sqlite3.Error, ValueError):
                    self._json(503, {"error": "The Frameworks graph is unavailable. Try reloading the graph."})
            elif path.startswith("/api/frameworks/graph/pdf/") and graph_enabled:
                self._graph_pdf(path.removeprefix("/api/frameworks/graph/pdf/"))
            else:
                self._json(404, {"error": "Not found"})

        def _graph_pdf(self, key):
            try:
                original = original_pdf(private_feed, key)
                if original is None:
                    return self._json(404, {"error": "No current evidence page matches this link"})
                pdf, document = original
                content = pdf.open("rb")
            except (OSError, sqlite3.Error, ValueError):
                return self._json(404, {"error": "The original PDF is unavailable or changed"})
            with content:
                if file_digest(content, "sha256").hexdigest() != document:
                    return self._json(404, {"error": "The original PDF is unavailable or changed"})
                content.seek(0)
                self.send_response(200)
                self.send_header("Content-Type", "application/pdf")
                self.send_header("Content-Length", str(os.fstat(content.fileno()).st_size))
                self.send_header("Cache-Control", "no-store")
                self.send_header("Cross-Origin-Resource-Policy", "same-origin")
                self.send_header("X-Content-Type-Options", "nosniff")
                self.end_headers()
                copyfileobj(content, self.wfile)

        def do_POST(self):
            if not self._allowed_host():
                self._json(403, {"error": "Loopback host required"})
                return
            if self._cmi5("POST"):
                return
            origin = self.headers.get("Origin")
            if origin not in (None, f"http://127.0.0.1:{self.server.server_port}", f"http://localhost:{self.server.server_port}"):
                self._json(403, {"error": "Cross-origin request refused"})
                return
            if self.headers.get("Content-Type", "").split(";", 1)[0] != "application/json":
                self._json(415, {"error": "JSON required"})
                return
            try:
                length = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                length = 0
            if length < 0 or length > 16384:
                self._json(413, {"error": "Request too large"})
                return
            try:
                body = json.loads(self.rfile.read(length))
                if not isinstance(body, dict):
                    raise ValueError
            except (ValueError, UnicodeDecodeError):
                self._json(400, {"error": "Invalid JSON object"})
                return
            path = urlsplit(self.path).path
            try:
                if path == "/api/import-sample":
                    result = store.import_sample()
                    self._json(200, result)
                elif path.startswith("/api/objects/") and path.endswith("/approve"):
                    object_id = path[len("/api/objects/") : -len("/approve")]
                    self._json(200, store.approve(object_id))
                elif path == "/api/attempts":
                    result = store.record_attempt(body)
                    self._json(200 if result["replayed"] else 201, result)
                else:
                    self._json(404, {"error": "Not found"})
            except PilotError as exc:
                self._json(409, {"error": str(exc)})

    return Handler


def main() -> None:
    parser = argparse.ArgumentParser(description="Paideia local study app")
    parser.add_argument("--port", type=int, default=8766)
    parser.add_argument("--db", type=Path, default=Path("data/pilot.sqlite"))
    parser.add_argument("--private-feed-config", type=Path)
    parser.add_argument("--learning-records", type=Path, default=Path("data/learning_records.sqlite"),
                        help="the local LRS for cmi5 courses (D-058)")
    parser.add_argument("--cmi5-courses", type=Path, default=Path("data/cmi5/courses"))
    args = parser.parse_args()
    try:
        feed = open_private_feed(args.private_feed_config) if args.private_feed_config else None
    except (ValueError, OSError, sqlite3.Error, KeyError, TypeError):
        parser.error("Could not open the private feed configuration, databases, or manifests")
    store = Store(args.db)
    learning = cmi5_module.Cmi5(args.learning_records, args.cmi5_courses)
    server = ThreadingHTTPServer(("127.0.0.1", args.port), handler_for(store, feed, learning))
    path = "/frameworks" if feed is not None else "/"
    print(f"Paideia: http://127.0.0.1:{server.server_port}{path}", flush=True)
    print(f"cmi5 courses: http://127.0.0.1:{server.server_port}/cmi5", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
