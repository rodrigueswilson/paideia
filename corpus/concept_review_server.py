"""Loopback review screen for R3 concept candidates (D-042 decisions; placement per the D-030 amendment).

    python -m corpus.concept_review_server --db data/retrieval/interference.sqlite [--port 8770] [--reviewer owner]

It serves server-rendered pages on 127.0.0.1 only, with no scripts. The security model follows
``anki_evidence/queue.py``: an exact Host header, an exact Origin on every POST, a per-process CSRF token, a strict
CSP, a body size limit and no request logging. Decisions go through ``corpus.concept_review``, which writes only
``decisions`` rows.

"Open in Zotero" links point at the PDF attachment whose SHA-256 equals the store's document, found through the
local Zotero API (read-only GETs). When the quote has a Paideia highlight in that PDF (D-069, made by the scripts of
``corpus.quote_highlights``), the link opens at the highlight; otherwise at the page. No file path or source text
leaves the machine; quotes are shown only here.
"""

from __future__ import annotations

import argparse
from contextlib import closing
from datetime import date
from hashlib import sha256
from html import escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import re
import secrets
import sqlite3
from urllib.parse import parse_qs, quote, unquote, urlencode, urlsplit
from urllib.request import url2pathname, urlopen

from . import concept_merging as M
from . import concept_review as R
from .quote_highlights import Readback, open_link

ZOTERO = "http://127.0.0.1:23119/api/users/0/items/{key}"
PAGE_SIZE = 50
QUOTES_ONLY = ("Quotes saved. The concept is still open: choose accept, reject or defer under Concept decision, "
               "then save. Until then it comes back as the next open concept.")
STYLE = """
body{font:1rem/1.45 system-ui,sans-serif;max-width:60rem;margin:1.5rem auto;padding:0 1rem;color:#1f2c28;background:#f7f7f3}
a{color:#14583d}nav a{margin-right:1rem}table{border-collapse:collapse;width:100%}td,th{padding:.35rem .5rem;
border-bottom:1px solid #dde3dc;text-align:left;vertical-align:top}blockquote{margin:.5rem 0;padding:.6rem .9rem;
border-left:4px solid #8fb5a0;background:white}fieldset{border:1px solid #c9d3ca;background:white;margin:1rem 0;
padding:.8rem 1rem}legend{font-weight:600}.tag{display:inline-block;font-size:.8rem;border:1px solid #b7c4b9;
border-radius:1rem;padding:0 .5rem;margin-right:.3rem}.muted{color:#5b6b64}.status-accepted{color:#1d6b3a}
.status-rejected{color:#8a2a1e}.status-deferred,.status-merged{color:#6a4c00}.err{background:#fde8e4;padding:.7rem;
border:1px solid #e3a598}.ok{background:#e6f3ea;padding:.5rem .7rem;border:1px solid #a9d1b5}label{margin-right:1rem}
textarea{width:100%;min-height:3.5rem;font:inherit}input[type=text],select{font:inherit;padding:.25rem}
button{font:inherit;padding:.35rem .9rem}.pair{display:grid;grid-template-columns:1fr 1fr;gap:1rem}
kbd{font-size:.8rem;border:1px solid #aab;border-radius:3px;padding:0 .25rem}
"""


class Attachments:
    """Zotero PDF attachment key for (item key, document SHA-256), found through the local API and cached."""

    def __init__(self, enabled: bool = True):
        self.enabled = enabled
        self.cache: dict[tuple[str, str], tuple[str, bool, Path] | None] = {}
        self.hashes: dict[tuple[str, int, int], str] = {}
        self.creators: dict[str, list[str]] = {}

    def _get(self, url: str):
        with urlopen(url, timeout=5) as response:
            return response.read()

    def _sha(self, path: Path) -> str:
        stat = path.stat()
        key = (str(path), stat.st_size, stat.st_mtime_ns)
        if key not in self.hashes:
            digest = sha256()
            with path.open("rb") as stream:
                for block in iter(lambda: stream.read(1 << 20), b""):
                    digest.update(block)
            self.hashes[key] = digest.hexdigest()
        return self.hashes[key]

    def _pages(self, path: Path) -> int | None:
        try:
            from pypdf import PdfReader
            return len(PdfReader(path).pages)
        except Exception:  # an unreadable PDF just gets no link
            return None

    def authors(self, item_key: str | None) -> list[str] | None:
        """Creator names of a Zotero item for citations: authors, else editors marked "(Ed.)" or "(Eds.)".

        None when Zotero is off or cannot be reached; [] when the item names no creator.
        """
        if not self.enabled or not item_key:
            return None
        if item_key not in self.creators:
            try:
                creators = json.loads(self._get(ZOTERO.format(key=item_key))).get("data", {}).get("creators", [])
            except (OSError, ValueError):
                return None  # not cached, so a later page tries again once Zotero is running
            name = lambda c: (c.get("lastName") or c.get("name") or "").strip()
            names = [name(c) for c in creators if c.get("creatorType") == "author" and name(c)]
            if not names:
                editors = [name(c) for c in creators if c.get("creatorType") == "editor" and name(c)]
                names = editors and [*editors[:-1], f'{editors[-1]} ({"Eds." if len(editors) > 1 else "Ed."})']
            self.creators[item_key] = names
        return self.creators[item_key]

    def key(self, item_key: str | None, document_id: str, page_count: int | None = None) -> tuple[str, bool] | None:
        """``(attachment key, exact)``: exact when the bytes match; otherwise the item's only PDF attachment with the
        same page count (Zotero copies were relabelled with printed folios after ingest, D-066)."""
        found = self.pdf(item_key, document_id, page_count)
        return found[:2] if found else None

    def pdf(self, item_key: str | None, document_id: str,
            page_count: int | None = None) -> tuple[str, bool, Path] | None:
        """``(attachment key, exact, local file)`` of the Zotero PDF that :meth:`key` chooses."""
        if not self.enabled or not item_key:
            return None
        if (item_key, document_id) not in self.cache:
            found, same_pages = None, []
            try:
                children = json.loads(self._get(ZOTERO.format(key=item_key) + "/children?limit=100"))
                for child in children:
                    data = child.get("data", {})
                    if data.get("itemType") != "attachment" or data.get("contentType") != "application/pdf":
                        continue
                    url = self._get(ZOTERO.format(key=child["key"]) + "/file/view/url").decode().strip()
                    if not url.startswith("file:"):
                        continue
                    path = Path(url2pathname(unquote(urlsplit(url).path)))
                    if not path.is_file():
                        continue
                    if self._sha(path) == document_id:
                        found = (child["key"], True, path)
                        break
                    if page_count and self._pages(path) == page_count:
                        same_pages.append((child["key"], path))
            except (OSError, ValueError):
                found = None
            if found is None and len(same_pages) == 1:
                found = (same_pages[0][0], False, same_pages[0][1])
            self.cache[(item_key, document_id)] = found
        return self.cache[(item_key, document_id)]


def esc(value) -> str:
    return escape("" if value is None else str(value), quote=True)


FOUND_BY = {"local": "local pipeline", "search": "local search", "agent": "agent", "owner": "owner quote"}


def author_list(names: list[str] | None) -> str:
    """"Odlin", "Jarvis & Pavlenko", "Ringbom, Jarvis & Odlin"; more than five names keep the first three."""
    if names is None:
        return "Author not loaded from Zotero"
    if not names:
        return "No author named"
    if len(names) > 5:
        return f"{', '.join(names[:3])} et al."
    return names[0] if len(names) == 1 else f"{', '.join(names[:-1])} & {names[-1]}"


def citation(names: list[str] | None, year, title: str | None, page: str | None) -> str:
    """Author(s) (year). Title, p. N. Escaped HTML with the title in italics."""
    return (f'{esc(author_list(names))} ({esc(year or "n.d.")}). <i>{esc(title or "Untitled")}</i>, '
            f'p. {esc(page or "?")}.')


def status_tag(status: str) -> str:
    return f'<span class="tag status-{esc(status)}">{esc(status)}</span>'


def merged_into(res, labels: dict[str, str], concept_id: str) -> str:
    """A note in the concept list when this concept is merged into another (D-075)."""
    kept = res.of(concept_id)
    if kept == concept_id:
        return ""
    return f' <span class="muted">→ <a href="/concept/{quote(kept, safe=":")}">{esc(labels.get(kept, kept))}</a></span>'


def make_handler(db_path: Path, port: int, reviewer: str, attachments: Attachments,
                 highlights: Readback | None = None):
    highlights = highlights or Readback(attachments.enabled)

    host = f"127.0.0.1:{port}"
    origin = f"http://{host}"
    token = secrets.token_urlsafe(32)
    concept_route = re.compile(r"/concept/([A-Za-z0-9:_.\-]{1,200})")
    merge_route = re.compile(r"/merge/([a-f0-9]{16,64})")

    def connect(write: bool = False):
        if write:
            db = sqlite3.connect(db_path, timeout=10)
        else:
            db = sqlite3.connect(f"file:{db_path.as_posix()}?mode=ro", uri=True, timeout=10)
        db.row_factory = sqlite3.Row
        return db

    class Handler(BaseHTTPRequestHandler):
        server_version = "PaideiaConceptReview"
        sys_version = ""

        def log_message(self, *_):
            pass

        def send_page(self, title: str, body: str, status: int = 200):
            nav = ('<nav><a href="/" accesskey="c">Concepts</a><a href="/merges" accesskey="m">Merges</a>'
                   '<a href="/next" accesskey="n">Next open concept</a></nav>')
            output = (f'<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" '
                      f'content="width=device-width,initial-scale=1"><title>{esc(title)} · concept review</title>'
                      f"<style>{STYLE}</style><body>{nav}{body}</body></html>").encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(output)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "same-origin")  # no-referrer makes browsers post Origin: null
            self.send_header("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'; "
                             "form-action 'self'; frame-ancestors 'none'; base-uri 'none'")
            self.end_headers()
            self.wfile.write(output)

        def redirect(self, location: str):
            self.send_response(303)
            self.send_header("Location", location)
            self.send_header("Content-Length", "0")
            self.end_headers()

        def hidden(self, **fields) -> str:
            pairs = {"token": token, **fields}
            return "".join(f'<input type="hidden" name="{esc(k)}" value="{esc(v)}">' for k, v in pairs.items())

        # ---- pages -------------------------------------------------------------------------------------------
        def concept_list(self, query: dict):
            show = query.get("show", ["open"])[0]
            text = query.get("q", [""])[0].strip().lower()
            raw = query.get("page", ["1"])[0]
            page = int(raw) if raw.isdecimal() and int(raw) > 0 else 1
            with closing(connect()) as db:
                items, done, res = R.concept_queue(db), R.progress(db), M.resolve(db)
                labels = {g["canonical"]: g["label"] for g in res.groups}
            if show == "open":
                items = [c for c in items if c["status"] == "candidate"]
            elif show == "decided":
                items = [c for c in items if c["status"] != "candidate"]
            if text:
                items = [c for c in items if text in c["pref_label"].lower()]
            total = len(items)
            items = items[(page - 1) * PAGE_SIZE: page * PAGE_SIZE]
            counts = " · ".join(f"{n} {s}" for s, n in done["concepts"].items() if n)
            rows = "".join(
                f'<tr><td><a href="/concept/{quote(c["concept_id"], safe=":")}">{esc(c["pref_label"])}</a></td>'
                f'<td>{c["n_sources"]}</td><td>{c["n_defines"]} / {c["n_defs"]}</td><td>{esc(c["origin"])}</td>'
                f'<td>{status_tag(c["status"])}{merged_into(res, labels, c["concept_id"])}</td></tr>' for c in items)
            options = "".join(f'<option value="{v}"{" selected" if v == show else ""}>{label}</option>'
                              for v, label in (("open", "open"), ("decided", "decided"), ("all", "all")))
            pager = ""
            if total > page * PAGE_SIZE:
                pager = f'<p><a href="/?{urlencode({"show": show, "q": text, "page": page + 1})}">Next {PAGE_SIZE}</a></p>'
            self.send_page("Concepts", f"""<h1>Concept review</h1><p class="muted">{counts}. Open concepts come first,
ordered by how many sources define them. Nothing is accepted until you decide (D-042).</p>
<form method="get" action="/"><input type="text" name="q" value="{esc(text)}" placeholder="Filter by label" accesskey="f">
<select name="show">{options}</select> <button>Filter</button></form>
<p class="muted">{total} shown</p><table><tr><th>Concept</th><th>Sources</th><th>Full / all definitions</th>
<th>Origin</th><th>State</th></tr>{rows}</table>{pager}""")

        def concept_page(self, concept_id: str, message: str = "", status: int = 200):
            with closing(connect()) as db:
                c = R.concept_detail(db, concept_id)
                res = M.resolve(db)
                labels = {cid: label for cid, label in db.execute("SELECT concept_id, pref_label FROM concepts")}
            if c is None:
                return self.send_error(404)
            kept = res.of(concept_id)
            if kept != concept_id:
                merging = (f'<p class="ok">Merged into <a href="/concept/{quote(kept, safe=":")}">{esc(labels[kept])}</a>'
                           f' (D-075): its quotes count for that concept.</p>')
            else:
                others = [m for m in res.members(concept_id) if m != concept_id]
                merging = ("" if not others else '<p class="muted">Merged into this concept (D-075): ' + ", ".join(
                    f'<a href="/concept/{quote(m, safe=":")}">{esc(labels[m])}</a>' for m in others) + "</p>")
            blocks = []
            for i, d in enumerate(c["definitions"]):
                attachment = attachments.key(d["source"], d["document_id"], d["page_count"])
                link = ""
                if attachment and d["pdf_page"]:
                    note = "" if attachment[1] else ' <span class="muted">(current Zotero copy, same page count)</span>'
                    marked = highlights.find(attachment[0], d["pdf_page"] - 1, d["quote"])
                    link = (f' · <a href="{esc(open_link(attachment[0], d["pdf_page"], marked))}">'
                            f'Open in Zotero at this {"quote" if marked else "page"}</a>{note}')
                elif d["source"]:
                    link = f' · <a href="zotero://select/library/items/{esc(d["source"])}">Select in Zotero</a>'
                members = ",".join(f'{m["definition_id"]}:{m["revision"]}' for m in d["members"])
                radios = "".join(
                    f'<label><input type="radio" name="def{i}" value="{v}"{" checked" if v == "" else ""}> {label}</label>'
                    for v, label in (("", "leave"), ("accept", "accept quote"), ("reject", "reject quote")))
                tags = "".join(f'<span class="tag">{esc(FOUND_BY.get(t, t))}</span>' for t in [d["strength"], *d["found_by"]])
                skipped = (f'<p class="muted">Runs onto the next page. Left out at the page break: '
                           f'{" | ".join(f"“{esc(s)}”" for s in d["skipped"])}</p>' if d.get("skipped") else "")
                moved = (f'<p class="muted">Decision carried over: {esc("; ".join(d["carried"]))}</p>'
                         if d.get("carried") else "")
                blocks.append(f"""<fieldset><legend>Definition {i + 1} {status_tag(d["status"])}</legend>
<blockquote>{esc(d["quote"])}</blockquote>{skipped}{moved}<p>{tags}</p>
<p>{citation(attachments.authors(d["source"]), d["year"], d["title"] or d["source"], d["page"])}{link}</p>
<input type="hidden" name="members{i}" value="{esc(members)}">{radios}</fieldset>""")
            merges = "".join(
                f'<li><a href="/merge/{m["merge_id"]}">{esc(m["label_a"])} ↔ {esc(m["label_b"])}</a> '
                f'({esc(m["relation"] or m["method"] + " alias")}) {status_tag(m["status"])}</li>' for m in c["merges"])
            reasons = "".join(f'<option value="{k}">{esc(v)}</option>' for k, v in R.REJECT_REASONS.items())
            aliases = f'<p class="muted">Also called: {esc(", ".join(c["aliases"]))}</p>' if c["aliases"] else ""
            note = f'<p class="err">{esc(message)}</p>' if status >= 400 else (f'<p class="ok">{esc(message)}</p>' if message else "")
            self.send_page(c["pref_label"], f"""{note}<h1>{esc(c["pref_label"])} {status_tag(c["status"])}</h1>{aliases}{merging}
<p class="muted">Check each quote against its page before accepting it. Accepting the concept needs at least one
accepted quote.</p>
<form method="post" action="/concept/{quote(concept_id, safe=":")}">{self.hidden(revision=c["revision"], shown=R.now(),
count=len(c["definitions"]))}{"".join(blocks)}
<fieldset><legend>Concept decision</legend>
<label><input type="radio" name="decision" value="accept" accesskey="a"> <kbd>Alt+A</kbd> accept</label>
<label><input type="radio" name="decision" value="reject" accesskey="r"> <kbd>Alt+R</kbd> reject</label>
<label><input type="radio" name="decision" value="defer" accesskey="d"> <kbd>Alt+D</kbd> defer</label>
<label><input type="radio" name="decision" value="" checked> quotes only (the concept stays open)</label>
<p><label>Reason for rejecting <select name="reason"><option value="">—</option>{reasons}</select></label></p>
<p><label>Rationale (optional unless the reason is "Other")<textarea name="rationale"></textarea></label></p>
<p><label>Reviewer <input type="text" name="reviewer" value="{esc(reviewer)}" required></label>
<button accesskey="s"><kbd>Alt+S</kbd> Save</button></p>
<p class="muted">With a concept decision, saving opens the next open concept. With "quotes only", this concept stays
open and comes back as the next open concept.</p></fieldset></form>
{"<h2>Merge proposals</h2><ul>" + merges + "</ul>" if merges else ""}""", status)

        def merge_list(self):
            with closing(connect()) as db:
                items, done = R.merge_queue(db), R.progress(db)
            counts = " · ".join(f"{n} {s}" for s, n in done["merges"].items() if n)
            rows = "".join(
                f'<tr><td><a href="/merge/{m["merge_id"]}">{esc(m["label_a"])} ↔ {esc(m["label_b"])}</a></td>'
                f'<td>{esc(m["relation"] or "alias")}</td><td>{esc(m["method"])}</td><td>{status_tag(m["status"])}</td></tr>'
                for m in items)
            self.send_page("Merges", f"""<h1>Merge proposals</h1><p class="muted">{counts}. "Same" verdicts and alias
proposals. A merge decision is recorded only; the candidate rows are not changed.</p><table><tr><th>Pair</th>
<th>Verdict</th><th>Method</th><th>State</th></tr>{rows}</table>""")

        def merge_page(self, merge_id: str, message: str = "", status: int = 200):
            with closing(connect()) as db:
                m = next((x for x in R.merge_queue(db) if x["merge_id"] == merge_id), None)
                sides = [R.concept_detail(db, m["concept_a"]), R.concept_detail(db, m["concept_b"])] if m else []
            if m is None:
                return self.send_error(404)
            columns = []
            for side in sides:
                quotes = "".join(f'<blockquote>{esc(d["quote"])}</blockquote><p class="muted">'
                                 f'{citation(attachments.authors(d["source"]), d["year"], d["title"] or d["source"], d["page"])}'
                                 f'</p>' for d in side["definitions"])
                columns.append(f'<div><h2><a href="/concept/{quote(side["concept_id"], safe=":")}">{esc(side["pref_label"])}</a> '
                               f'{status_tag(side["status"])}</h2>{quotes or "<p class=muted>No kept definition.</p>"}</div>')
            # preselect the side with more definitions, then the longer (usually spelled-out) label
            preferred = max(sides, key=lambda c: (len(c["definitions"]), len(c["pref_label"])))["concept_id"]
            options = "".join(f'<option value="{esc(c["concept_id"])}"{" selected" if c["concept_id"] == preferred else ""}>'
                              f'{esc(c["pref_label"])}</option>' for c in sides)
            note = f'<p class="err">{esc(message)}</p>' if message else ""
            self.send_page("Merge", f"""{note}<h1>Same concept? {status_tag(m["status"])}</h1>
<p class="muted">Proposed by {esc(m["method"])}{", verifier: " + esc(m["relation"]) if m["relation"] else ""}.</p>
<div class="pair">{"".join(columns)}</div>
<form method="post" action="/merge/{m["merge_id"]}">{self.hidden(revision=m["revision"], shown=R.now())}<fieldset>
<legend>Decision</legend>
<label><input type="radio" name="decision" value="merge" accesskey="a"> merge, keeping</label>
<select name="keep">{options}</select>
<label><input type="radio" name="decision" value="reject" accesskey="r"> different concepts</label>
<label><input type="radio" name="decision" value="defer" accesskey="d"> defer</label>
<p><label>Rationale<textarea name="rationale"></textarea></label></p>
<p><label>Reviewer <input type="text" name="reviewer" value="{esc(reviewer)}" required></label>
<button accesskey="s">Save and go to the next open pair</button></p></fieldset></form>""", status)

        def next_open(self, kind: str, after: str | None = None) -> str:
            with closing(connect()) as db:
                items = R.concept_queue(db) if kind == "concept" else R.merge_queue(db)
            key = "concept_id" if kind == "concept" else "merge_id"
            open_items = [i for i in items if i["status"] == "candidate" and i[key] != after]
            if not open_items:
                return "/" if kind == "concept" else "/merges"
            if kind == "concept":
                return f'/concept/{quote(open_items[0][key], safe=":")}?saved=next'
            return f"/merge/{open_items[0][key]}"

        # ---- HTTP --------------------------------------------------------------------------------------------
        def do_GET(self):
            try:
                return self._get()
            except ConnectionError:  # the browser closed the connection (reload, fast click); nothing to answer
                return None
            except Exception as exc:  # show the failure instead of dropping the connection
                return self.send_page("Error", f'<h1>Something went wrong</h1><p class="err">{esc(type(exc).__name__)}: {esc(exc)}</p>', 500)

        def _get(self):
            if self.headers.get("Host") != host:
                return self.send_error(403)
            parts = urlsplit(self.path)
            query = parse_qs(parts.query, max_num_fields=8)
            path = unquote(parts.path)
            if path == "/":
                return self.concept_list(query)
            if path == "/merges":
                return self.merge_list()
            if path == "/next":  # the nav link: nothing was saved, so no "Saved." note
                return self.redirect(self.next_open("concept").removesuffix("?saved=next"))
            if match := concept_route.fullmatch(path):
                return self.concept_page(match.group(1), {"next": "Saved. This is the next open concept.",
                                                                 "here": QUOTES_ONLY}.get(query.get("saved", [""])[0], ""))
            if match := merge_route.fullmatch(path):
                return self.merge_page(match.group(1))
            return self.send_error(404)

        def do_POST(self):
            try:
                return self._post()
            except ConnectionError:  # the browser closed the connection (reload, fast click); nothing to answer
                return None
            except Exception as exc:
                return self.send_page("Error", f'<h1>Something went wrong</h1><p class="err">{esc(type(exc).__name__)}: {esc(exc)}</p>', 500)

        def _post(self):
            if self.headers.get("Host") != host or self.headers.get("Origin") != origin:
                return self.send_error(403)
            length = self.headers.get("Content-Length", "")
            if not length.isdecimal() or not 0 < int(length) <= 64000:
                return self.send_error(400)
            try:
                fields = parse_qs(self.rfile.read(int(length)).decode("utf-8"), max_num_fields=400)
            except (UnicodeDecodeError, ValueError):
                return self.send_error(400)
            field = lambda name: fields.get(name, [""])[0]
            if not secrets.compare_digest(field("token"), token):
                return self.send_error(403)
            path = unquote(urlsplit(self.path).path)
            if match := concept_route.fullmatch(path):
                concept_id = match.group(1)
                try:
                    definitions = {}
                    count = int(field("count") or 0)
                    for i in range(min(count, 200)):
                        choice = field(f"def{i}")
                        if choice not in ("", "accept", "reject"):
                            raise ValueError("Unknown definition decision")
                        if choice:
                            for member in field(f"members{i}").split(","):
                                definition_id, _, revision = member.rpartition(":")
                                definitions[definition_id] = (choice, revision)
                    with closing(connect(write=True)) as db:
                        R.ensure_schema(db)
                        db.commit()
                        R.review_concept(db, concept_id=concept_id, revision=field("revision"),
                                         decision=field("decision") or None, definitions=definitions,
                                         reviewer=field("reviewer"), rationale=field("rationale"),
                                         reason=field("reason"), shown_at=field("shown"))
                except ValueError as exc:
                    return self.concept_page(concept_id, str(exc), 400)
                if field("decision"):
                    return self.redirect(self.next_open("concept", after=concept_id))
                return self.redirect(f'/concept/{quote(concept_id, safe=":")}?saved=here')
            if match := merge_route.fullmatch(path):
                merge_id = match.group(1)
                try:
                    with closing(connect(write=True)) as db:
                        R.ensure_schema(db)
                        db.commit()
                        R.review_merge(db, merge_id=merge_id, revision=field("revision"), decision=field("decision"),
                                       reviewer=field("reviewer"), keep=field("keep"), rationale=field("rationale"),
                                       shown_at=field("shown"))
                except ValueError as exc:
                    return self.merge_page(merge_id, str(exc), 400)
                return self.redirect(self.next_open("merge", after=merge_id))
            return self.send_error(404)

    return Handler


def backup(db_path: Path) -> Path | None:
    """One consistent copy of the store per day before the first write of that day, beside the store."""
    target = db_path.with_name(f"{db_path.stem}.pre-review-{date.today():%Y%m%d}{db_path.suffix}")
    if target.exists():
        return None
    with closing(sqlite3.connect(f"file:{db_path.as_posix()}?mode=ro", uri=True)) as src, \
            closing(sqlite3.connect(target)) as dst:
        src.backup(dst)
    return target


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--db", required=True, type=Path, help="Retrieval store with R3 concept candidates")
    parser.add_argument("--port", type=int, default=8770)
    parser.add_argument("--reviewer", default="owner", help="Default reviewer name shown in the forms")
    parser.add_argument("--no-zotero", action="store_true", help="Do not look up attachments in local Zotero")
    parser.add_argument("--no-backup", action="store_true", help="Skip today's backup copy of the store")
    args = parser.parse_args(argv)
    if not args.db.is_file():
        parser.error(f"No store at {args.db}")
    if not args.no_backup:
        made = backup(args.db)
        if made:
            print(f"Backed up the store to {made.name}")
    handler = make_handler(args.db.resolve(), args.port, args.reviewer, Attachments(not args.no_zotero))
    server = ThreadingHTTPServer(("127.0.0.1", args.port), handler)
    print(f"Concept review on http://127.0.0.1:{args.port}/ (Ctrl+C to stop)")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
