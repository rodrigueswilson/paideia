"""Loopback-only UI for one authorized local PDF trial."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
from threading import Lock, Timer
from urllib.parse import urlsplit

from paideia_pilot.core import PilotError

from .core import TrialStore, delete_trial_files


TRIAL_DIR = Path("data/real_trial")
STATIC = Path(__file__).parent / "static"
FILES = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
    "/style.css": ("style.css", "text/css; charset=utf-8"),
}


def handler_for(store: TrialStore):
    event_lock = Lock()

    class Handler(BaseHTTPRequestHandler):
        server_version = "PaideiaTrial/0.1"

        def log_message(self, format, *args):
            pass  # Keep source and learner data out of access logs.

        def _send(self, code: int, body: bytes, mime: str):
            self.send_response(code)
            self.send_header("Content-Type", mime)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("Content-Security-Policy", "default-src 'self'; script-src 'self'; style-src 'self'; connect-src 'self'; base-uri 'none'; object-src 'none'")
            self.end_headers()
            self.wfile.write(body)

        def _json(self, code: int, payload):
            self._send(code, json.dumps(payload, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")

        def _allowed_host(self) -> bool:
            return self.headers.get("Host", "") in {
                f"127.0.0.1:{self.server.server_port}", f"localhost:{self.server.server_port}"
            }

        def do_GET(self):
            if not self._allowed_host():
                self._json(403, {"error": "Loopback host required"})
                return
            path = urlsplit(self.path).path
            if path in FILES:
                filename, mime = FILES[path]
                self._send(200, (STATIC / filename).read_bytes(), mime)
            elif path == "/api/state":
                self._json(200, {"mode": "local real-data trial", "summary": store.summary(),
                                 "meta": store.metadata(), "objects": store.objects(), "expired": store.expired()})
            elif path == "/api/pages":
                self._json(200, {"pages": store.pages()})
            elif path == "/api/next":
                self._json(200, {"next": None if store.expired() else store.next_object()})
            else:
                self._json(404, {"error": "Not found"})

        def do_POST(self):
            if not self._allowed_host():
                self._json(403, {"error": "Loopback host required"})
                return
            origin = self.headers.get("Origin")
            if origin not in (None, f"http://127.0.0.1:{self.server.server_port}",
                              f"http://localhost:{self.server.server_port}"):
                self._json(403, {"error": "Cross-origin request refused"})
                return
            if self.headers.get("Content-Type", "").split(";", 1)[0] != "application/json":
                self._json(415, {"error": "JSON required"})
                return
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if not 0 <= length <= 4096:
                    raise ValueError
                data = json.loads(self.rfile.read(length))
                if not isinstance(data, dict):
                    raise ValueError
            except (ValueError, UnicodeDecodeError):
                self._json(400, {"error": "Invalid JSON request"})
                return
            path = urlsplit(self.path).path
            try:
                if path == "/api/questions":
                    result = store.add_question(data)
                    self._json(201, result)
                elif path.startswith("/api/objects/") and path.endswith("/approve"):
                    object_id = path[len("/api/objects/"):-len("/approve")]
                    self._json(200, store.approve(object_id))
                elif path == "/api/attempts":
                    backup = store.path.with_name("backup.sqlite")
                    with event_lock:
                        store.backup(backup)
                        if not store.verify_backup(backup):
                            raise PilotError("Trial backup verification failed; attempt was not recorded")
                        result = store.record_attempt(data)
                        store.backup(backup)
                        if not store.verify_backup(backup):
                            raise PilotError("Attempt saved, but current backup verification failed")
                    self._json(200 if result["replayed"] else 201, result)
                else:
                    self._json(404, {"error": "Not found"})
            except PilotError as exc:
                self._json(409, {"error": str(exc)})

    return Handler


def main() -> None:
    parser = argparse.ArgumentParser(description="One-source local Paideia real-data trial")
    sub = parser.add_subparsers(dest="command", required=True)
    importer = sub.add_parser("import", help="Read one authorized local PDF into the isolated trial")
    importer.add_argument("--pdf", type=Path, required=True)
    importer.add_argument("--label", required=True)
    importer.add_argument("--source-key", required=True)
    serving = sub.add_parser("serve", help="Serve the local trial UI")
    serving.add_argument("--port", type=int, default=8788)
    sub.add_parser("backup", help="Back up and verify the isolated trial")
    sub.add_parser("status", help="Show counts and retention date without content")
    sub.add_parser("delete", help="Delete the isolated trial and backup")
    args = parser.parse_args()
    trial_path = TRIAL_DIR / "trial.sqlite"
    if args.command == "delete":
        print(f"Deleted {len(delete_trial_files(TRIAL_DIR))} trial files")
        return
    if args.command != "import" and not trial_path.is_file():
        if args.command == "status":
            print("No local trial exists")
            return
        raise SystemExit("Import an authorized source before this command")
    store = TrialStore(trial_path)
    if store.expired():
        delete_trial_files(TRIAL_DIR)
        print("Expired trial deleted; import a newly authorized source to continue")
        return
    if args.command == "import":
        if not args.pdf.is_file() or args.pdf.stat().st_size > 5_000_000:
            raise SystemExit("PDF missing or exceeds the 5 MB trial limit")
        result = store.import_authorized_pdf(args.pdf.read_bytes(), args.label, args.source_key)
        print(f"Imported {result['pages']} pages; deletion due {result['delete_after']}")
    elif args.command == "backup":
        if store.metadata() is None:
            raise SystemExit("Import a source before backup")
        destination = TRIAL_DIR / "backup.sqlite"
        store.backup(destination)
        if not store.verify_backup(destination):
            raise SystemExit("Backup verification failed")
        print("Trial backup verified")
    elif args.command == "status":
        print({"summary": store.summary(), "delete_after": (store.metadata() or {}).get("delete_after"),
               "backup_verified": store.verify_backup(TRIAL_DIR / "backup.sqlite")})
    elif args.command == "serve":
        if store.metadata() is None:
            raise SystemExit("Import a source before serving the trial")
        server = ThreadingHTTPServer(("127.0.0.1", args.port), handler_for(store))
        deadline = datetime.fromisoformat(store.metadata()["delete_after"])
        retention_timer = Timer(max(0, (deadline - datetime.now(timezone.utc)).total_seconds()), server.shutdown)
        retention_timer.daemon = True
        retention_timer.start()
        print(f"Local real-data trial: http://127.0.0.1:{server.server_port}")
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            retention_timer.cancel()
            server.server_close()
            if store.expired():
                delete_trial_files(TRIAL_DIR)


if __name__ == "__main__":
    main()
