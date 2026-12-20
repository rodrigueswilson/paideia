"""Loopback Frameworks feed with Anki-owned review actions."""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import secrets
from threading import Lock
import time
from urllib.request import urlopen
from urllib.parse import parse_qs, urlsplit

from .adapter import project_feed
from .anki import AnkiConnect, AnkiUnavailable, interleave_anki


STATIC = Path(__file__).parent / "static"
FILES = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
    "/style.css": ("style.css", "text/css; charset=utf-8"),
}


def read_json(port: int, path: str) -> dict:
    with urlopen(f"http://127.0.0.1:{port}{path}", timeout=12) as response:
        if response.status != 200 or response.headers.get_content_type() != "application/json":
            raise ValueError("Frameworks endpoint is unavailable")
        body = response.read(4_000_001)
        if len(body) > 4_000_000:
            raise ValueError("Frameworks endpoint is too large")
    value = json.loads(body)
    if not isinstance(value, dict):
        raise ValueError("Frameworks endpoint returned an invalid shape")
    return value


def load_feed(upstream_port: int) -> dict:
    with ThreadPoolExecutor(max_workers=2) as pool:
        posts_future = pool.submit(read_json, upstream_port, "/api/frameworks")
        graph_future = pool.submit(read_json, upstream_port, "/api/frameworks/graph")
        return project_feed(posts_future.result(), graph_future.result())


def handler_for(upstream_port: int, anki_deck: str | None = None, anki_port: int = 8765):
    review_permits: dict[str, dict] = {}
    permit_lock = Lock()
    undo_state: dict[str, object] = {}
    undo_lock = Lock()

    def offer_undo(anki: AnkiConnect, session_before: str) -> str | None:
        try:
            if anki.session_id() != session_before:
                return None
        except AnkiUnavailable:
            return None
        token = secrets.token_urlsafe(24)
        with undo_lock:
            undo_state.clear()
            undo_state.update(token=token, session=session_before, expires=time.monotonic() + 60)
        return token

    class Handler(BaseHTTPRequestHandler):
        server_version = "PaideiaFeed/0.1"

        def log_message(self, format, *args):
            pass

        def _send(self, status: int, payload: bytes, mime: str):
            self.send_response(status)
            self.send_header("Content-Type", mime)
            self.send_header("Content-Length", str(len(payload)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("Cross-Origin-Resource-Policy", "same-origin")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("X-Content-Type-Options", "nosniff")
            csp = ("sandbox; default-src 'none'; img-src data:; style-src 'unsafe-inline'"
                   if mime == "image/svg+xml" else
                   "default-src 'self'; script-src 'self'; style-src 'self'; connect-src 'self'; base-uri 'none'; object-src 'none'")
            self.send_header("Content-Security-Policy", csp)
            self.end_headers()
            self.wfile.write(payload)

        def do_GET(self):
            if self.headers.get("Host") not in {f"127.0.0.1:{self.server.server_port}",
                                                f"localhost:{self.server.server_port}"}:
                self._send(403, b'{"error":"Loopback host required"}', "application/json")
                return
            parsed = urlsplit(self.path)
            path = parsed.path
            if path in FILES:
                name, mime = FILES[path]
                self._send(200, (STATIC / name).read_bytes(), mime)
            elif path == "/api/feed":
                try:
                    data = load_feed(upstream_port)
                    data["anki"] = {"state": "unavailable", "scope": "all_decks", "next_cursor": None,
                                    "decks": []}
                    data["counts"]["anki_card"] = 0
                    try:
                        page = AnkiConnect(anki_port).cards_page()
                        data["items"] = interleave_anki(data["items"], page["cards"])
                        data["counts"]["anki_card"] = len(page["cards"])
                        data["anki"] = {"state": "connected", "scope": "all_decks",
                                        "next_cursor": page["next_cursor"],
                                        "decks": AnkiConnect(anki_port).deck_names()}
                    except AnkiUnavailable:
                        pass
                    data["source_port"] = upstream_port
                    payload = json.dumps(data, ensure_ascii=False).encode("utf-8")
                    self._send(200, payload, "application/json; charset=utf-8")
                except (OSError, TimeoutError, ValueError, KeyError, json.JSONDecodeError):
                    self._send(503, b'{"error":"Existing Frameworks content is unavailable. Check the local source service and reload."}', "application/json")
            elif path == "/api/anki/cards":
                params = parse_qs(parsed.query, keep_blank_values=True)
                values = params.get("cursor", [])
                if len(values) != 1 or not values[0] or len(values[0]) > 2000 or set(params) != {"cursor"}:
                    self._send(400, b'{"error":"Invalid Anki cursor"}', "application/json")
                    return
                try:
                    page = AnkiConnect(anki_port).cards_page(values[0])
                    self._send(200, json.dumps(page, ensure_ascii=False).encode("utf-8"),
                               "application/json; charset=utf-8")
                except AnkiUnavailable:
                    self._send(409, b'{"error":"Anki card list changed. Reload the feed."}', "application/json")
            elif path == "/api/anki/study":
                if parsed.query:
                    self._send(400, b'{"error":"Invalid study request"}', "application/json")
                    return
                try:
                    queue = AnkiConnect(anki_port).study_queue()
                    self._send(200, json.dumps(queue).encode("utf-8"), "application/json; charset=utf-8")
                except AnkiUnavailable:
                    self._send(503, b'{"error":"Anki study queue is unavailable. Check Anki and retry."}', "application/json")
            elif path == "/api/anki/search":
                params = parse_qs(parsed.query, keep_blank_values=True)
                if (set(params) - {"q", "deck", "state", "cursor"} or
                        any(len(values) != 1 for values in params.values()) or
                        len(params.get("q", [""])[0]) > 300 or
                        len(params.get("deck", [""])[0]) > 255 or
                        len(params.get("cursor", [""])[0]) > 2000):
                    self._send(400, b'{"error":"Invalid Anki search"}', "application/json")
                    return
                try:
                    page = AnkiConnect(anki_port).search_page(
                        params.get("q", [""])[0], params.get("deck", [""])[0],
                        params.get("state", [""])[0], params.get("cursor", [None])[0])
                    self._send(200, json.dumps(page, ensure_ascii=False).encode("utf-8"),
                               "application/json; charset=utf-8")
                except ValueError:
                    self._send(400, b'{"error":"Invalid Anki search or deck"}', "application/json")
                except AnkiUnavailable:
                    self._send(503, b'{"error":"Anki search is unavailable. Check Anki and retry."}', "application/json")
            elif path == "/api/anki/media":
                params = parse_qs(parsed.query, keep_blank_values=True)
                ids, filenames = params.get("card_id", []), params.get("filename", [])
                if (set(params) != {"card_id", "filename"} or len(ids) != 1 or
                        len(filenames) != 1 or not ids[0].isdecimal() or len(ids[0]) > 19):
                    self._send(400, b'{"error":"Invalid media request"}', "application/json")
                    return
                try:
                    media = AnkiConnect(anki_port).media_for_card(int(ids[0]), filenames[0])
                    if media is None:
                        self._send(404, b'{"error":"Card media not found"}', "application/json")
                    else:
                        self._send(200, media[0], media[1])
                except AnkiUnavailable:
                    self._send(503, b'{"error":"Anki media unavailable"}', "application/json")
            else:
                self._send(404, b'{"error":"Not found"}', "application/json")

        def do_POST(self):
            host = f"127.0.0.1:{self.server.server_port}"
            path = urlsplit(self.path).path
            if path not in {"/api/anki/open", "/api/anki/reveal", "/api/anki/grade",
                            "/api/anki/card-action", "/api/anki/undo"}:
                self._send(405, b'{"error":"This feed does not change study data"}', "application/json")
                return
            if (self.headers.get("Host") != host or
                self.headers.get("Origin") != f"http://{host}" or
                self.headers.get("Content-Type") != "application/json"):
                self._send(403, b'{"error":"Same-origin request required"}', "application/json")
                return
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if not 0 < length < 500:
                    raise ValueError("invalid length")
                request = json.loads(self.rfile.read(length))
                if not isinstance(request, dict):
                    raise ValueError("invalid request")
                anki = AnkiConnect(anki_port)
                if path == "/api/anki/undo":
                    token = request.get("token")
                    if not isinstance(token, str):
                        raise ValueError("invalid undo token")
                    with undo_lock:
                        permit = undo_state.copy() if undo_state.get("token") == token else None
                        if permit:
                            undo_state.clear()
                    if (not permit or time.monotonic() > permit["expires"]
                            or anki.session_id() != permit["session"]):
                        self._send(409, b'{"error":"Anki undo is no longer available."}', "application/json")
                        return
                    result = anki.undo_last()
                    if not result["changed"]:
                        self._send(409, b'{"error":"Anki had no action to undo."}', "application/json")
                        return
                    self._send(200, json.dumps({"undone": True, "label": result["label"]}).encode(),
                               "application/json")
                    return
                if path == "/api/anki/grade":
                    permit_id = request.get("permit")
                    rating = request.get("rating")
                    elapsed_ms = request.get("elapsed_ms")
                    if (not isinstance(permit_id, str) or not isinstance(rating, str)
                            or not isinstance(elapsed_ms, int) or isinstance(elapsed_ms, bool)
                            or not 0 <= elapsed_ms <= 3_600_000):
                        raise ValueError("invalid grade")
                    with permit_lock:
                        permit = review_permits.pop(permit_id, None)
                    if (not permit or time.monotonic() > permit["expires"]
                            or rating not in permit["ratings"]):
                        self._send(409, b'{"error":"Review expired. Reveal the card again."}', "application/json")
                        return
                    if not anki.card_exists(permit["card_id"]):
                        self._send(409, b'{"error":"This card is no longer current in Anki. Reload the feed."}', "application/json")
                        return
                    session_before = anki.session_id()
                    if session_before != permit["session"]:
                        self._send(409, b'{"error":"Anki profile changed. Reveal the card again."}', "application/json")
                        return
                    if permit["reviewer_current"]:
                        anki.grade_reviewer(permit["card_id"], rating, permit["state_token"])
                    else:
                        anki.grade(permit["card_id"], rating, elapsed_ms,
                                   permit["card_snapshot"], permit["answers"])
                    token = offer_undo(anki, session_before)
                    self._send(200, json.dumps({"graded": True, "undo": token}).encode(),
                               "application/json")
                    return
                card_id = request.get("card_id")
                if not isinstance(card_id, int) or isinstance(card_id, bool):
                    raise ValueError("invalid card ID")
                if not anki.card_exists(card_id):
                    self._send(409, b'{"error":"This card is no longer current in Anki. Reload the feed."}', "application/json")
                    return
                if path == "/api/anki/card-action":
                    action = request.get("action")
                    if action == "set_suspended":
                        suspended = request.get("suspended")
                        if not isinstance(suspended, bool):
                            raise ValueError("invalid suspend action")
                    elif action == "set_flag":
                        flag = request.get("flag")
                        if (not isinstance(flag, int) or isinstance(flag, bool)
                                or not 0 <= flag <= 7):
                            raise ValueError("invalid flag action")
                    else:
                        raise ValueError("invalid card action")
                    session_before = anki.session_id()
                    changed = (anki.set_suspended(card_id, suspended) if action == "set_suspended"
                               else anki.set_flag(card_id, flag))
                    token = offer_undo(anki, session_before) if changed else None
                    self._send(200, json.dumps({"changed": changed, "undo": token}).encode(),
                               "application/json")
                    return
                if path == "/api/anki/reveal":
                    review = anki.prepare_review(card_id, reviewable=anki.is_reviewable(card_id))
                    public_review = {key: review[key] for key in ("front", "front_html", "answer", "answer_html", "answers")}
                    if review["answers"]:
                        permit_id = secrets.token_urlsafe(24)
                        with permit_lock:
                            now = time.monotonic()
                            for old in [key for key, value in review_permits.items() if value["expires"] < now]:
                                del review_permits[old]
                            review_permits[permit_id] = {
                                "card_id": card_id, "state_token": review["state_token"],
                                "reviewer_current": review.get("reviewer_current", False),
                                "ratings": {value["rating"] for value in review["answers"]},
                                "answers": review["answers"],
                                "card_snapshot": review.get("card_snapshot"),
                                "session": anki.session_id(),
                                "expires": now + 300,
                            }
                        public_review["permit"] = permit_id
                    self._send(200, json.dumps(public_review).encode(), "application/json")
                    return
                anki.call("guiBrowse", {"query": f"cid:{card_id}"})
                if anki.call("guiSelectCard", {"card": card_id}) is not True:
                    raise AnkiUnavailable("Anki browser is unavailable")
                self._send(200, b'{"opened":true}', "application/json")
            except AnkiUnavailable as error:
                if error.code == "editorConflict":
                    message = "Anki has an open card editor. Finish or close it in Anki."
                    status = 409
                elif error.code in {"conflict", "invalidState", "staleSession"}:
                    message = "Anki's review state changed."
                    status = 409
                elif error.code == "vetoed":
                    message = "Anki or an add-on stopped this review. Check the card in Anki."
                    status = 409
                else:
                    message = "Anki could not complete this action. Check Anki."
                    status = 503
                self._send(status, json.dumps({"error": message}).encode(), "application/json")
            except OSError:
                self._send(503, b'{"error":"Anki is unavailable. Open Anki and try again."}', "application/json")
            except (ValueError, TypeError, json.JSONDecodeError):
                self._send(400, b'{"error":"Invalid card request"}', "application/json")

    return Handler


def main() -> None:
    parser = argparse.ArgumentParser(description="Existing-content feed with optional Anki review")
    parser.add_argument("--port", type=int, default=8789)
    parser.add_argument("--upstream-port", type=int, default=8767)
    parser.add_argument("--anki-deck", help="Deprecated; all decks are included regardless of this value")
    parser.add_argument("--anki-port", type=int, default=8765)
    args = parser.parse_args()
    if not (1 <= args.port <= 65535 and 1 <= args.upstream_port <= 65535 and
            1 <= args.anki_port <= 65535 and len({args.port, args.upstream_port, args.anki_port}) == 3):
        parser.error("Use distinct valid loopback ports")
    server = ThreadingHTTPServer(("127.0.0.1", args.port), handler_for(args.upstream_port, args.anki_deck, args.anki_port))
    print(f"Paideia existing-content feed: http://127.0.0.1:{server.server_port}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
