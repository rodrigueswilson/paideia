"""Serve the private evidence review queue on IPv4 loopback."""

import argparse
from contextlib import closing
from html import escape
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
from pathlib import Path
import re
import secrets
from shutil import copyfileobj
from urllib.parse import parse_qs, urlsplit

from .workbench import ReviewStore, file_sha256, read_only
from source_ingest.page_map import cite_coordinates, stored_coordinates


class ReviewQueue:
    def __init__(self, store, source_db, manifests, claim_scope=None):
        self.store = store
        self.source_db = source_db
        self.claim_scope = claim_scope
        self.attachments = {}
        self.book_pages = {}
        self.book_index = {}
        for manifest in manifests:
            sources = json.loads(manifest.read_text(encoding="utf-8-sig"))["sources"]
            for source in sources:
                key = (source["zotero_library_id"], source["zotero_item_key"],
                       source["zotero_attachment_key"], source["source_sha256"])
                self.attachments[key] = Path(source["source_pdf"])
                if source.get("original_book_item_key"):
                    start = source.get("original_pdf_start")
                    printed = source.get("printed_page_start")
                    if (type(start) is not int or start < 1 or
                            (printed is not None and (type(printed) is not int or printed < 1))):
                        raise ValueError("Book chapter manifest needs checked page starts")
                    identity = source["zotero_item_key"], source["source_sha256"]
                    mapping = (start, printed)
                    if identity in self.book_pages and self.book_pages[identity] != mapping:
                        raise ValueError("Conflicting book chapter page mappings")
                    self.book_pages[identity] = mapping
                    self.book_index[identity] = key[0]
        if self.book_index:
            with closing(read_only(self.source_db)) as db:
                self.book_index = {identity: stored_coordinates(db, library, *identity)
                                   for identity, library in self.book_index.items()}

    def citation_pages(self, item, document, local_page):
        """Map a checked chapter attachment page to the original book PDF."""
        mapping = self.book_pages.get((item, document))
        if mapping is None:
            return None
        if type(local_page) is not int or local_page < 1:
            raise ValueError("Citation needs a positive PDF page")
        start, printed = mapping
        return cite_coordinates({"indexed_pages": self.book_index[(item, document)],
                                 "original_pdf_start": start, "printed_page_start": printed}, local_page)

    def pending(self):
        with closing(self.store.connect()) as db:
            rows = db.execute("""
                SELECT a.claim_id, a.statement, a.status, c.question
                FROM claims a JOIN cards c ON c.note_id=a.note_id
                WHERE a.atomic=1 AND a.card_fingerprint=c.fingerprint
                ORDER BY c.note_id,a.rowid
            """).fetchall()
            return [(cid, statement, state, question) for cid, statement, status, question in rows
                    if (self.claim_scope is None or cid in self.claim_scope)
                    and (state := self.store.effective_status(self.source_db, db, cid, status))
                    in {"unreviewed", "stale", "contested"}]

    def candidates(self, claim):
        with closing(self.store.connect()) as db:
            return db.execute("""
                SELECT k.candidate_id, k.zotero_item_key, k.local_page, k.retrieval_terms,
                       EXISTS(SELECT 1 FROM reviews r WHERE r.candidate_id=k.candidate_id)
                FROM candidates k JOIN claims a ON a.claim_id=k.claim_id
                JOIN cards c ON c.note_id=a.note_id
                WHERE k.claim_id=? AND a.card_fingerprint=c.fingerprint
                ORDER BY 5,k.rank_score DESC,k.zotero_item_key,k.local_page,k.candidate_id
            """, (claim,)).fetchall()

    def reviews(self, claim):
        with closing(self.store.connect()) as db:
            return db.execute("""
                SELECT k.zotero_item_key,r.original_pdf_page,r.stance,r.rationale
                FROM reviews r JOIN candidates k ON r.candidate_id=k.candidate_id
                WHERE r.claim_id=? ORDER BY r.reviewed_at
            """, (claim,)).fetchall()

    def original(self, claim, candidate):
        with closing(self.store.connect()) as db:
            row = db.execute("""
                SELECT k.source_id,k.zotero_item_key,k.document_id,k.extraction_id,k.element_id,k.local_page
                FROM candidates k JOIN claims a ON a.claim_id=k.claim_id
                JOIN cards c ON c.note_id=a.note_id
                WHERE k.claim_id=? AND k.candidate_id=? AND a.card_fingerprint=c.fingerprint
            """, (claim, candidate)).fetchone()
        if not row:
            raise ValueError("This candidate is missing or its card changed.")
        with closing(read_only(self.source_db)) as db:
            source = db.execute("""
                SELECT s.zotero_library_id,sd.zotero_attachment_key,s.title,e.content
                FROM sources s JOIN source_documents sd ON sd.source_id=s.source_id
                JOIN extractions x ON x.document_id=sd.document_id
                JOIN elements e ON e.extraction_id=x.extraction_id
                WHERE s.source_id=? AND s.zotero_item_key=? AND sd.document_id=?
                  AND x.extraction_id=? AND e.element_id=? AND e.local_page=? AND x.status='complete'
            """, row).fetchone()
        if not source:
            raise ValueError("The extraction locator changed. Search the current source again.")
        library, attachment, title, excerpt = source
        path = self.attachments.get((library, row[1], attachment, row[2]))
        if not path or not path.is_file() or file_sha256(path) != row[2]:
            raise ValueError("Original PDF missing or changed. Refresh the reviewed attachment manifest.")
        return path, row[5], row[1], title, excerpt


def make_handler(queue, port):
    host = f"127.0.0.1:{port}"
    origin = f"http://{host}"
    token = secrets.token_urlsafe(32)
    routes = re.compile(r"/claim/([a-f0-9]{64})(?:/(candidate|pdf)/([a-f0-9]{64}))?")

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def page(self, body, status=200):
            output = ("""<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Paideia evidence review</title><style>
body{font:1rem system-ui;max-width:52rem;margin:2rem auto;padding:0 1rem;color:#24342f;background:#f8f8f4}
li{margin:.65rem 0}a{color:#14583d}label{display:block;margin:.7rem 0}
input,textarea,select,button{font:inherit;padding:.4rem}textarea{width:min(100%,42rem)}
form,blockquote{margin:1rem 0;padding:1rem;border:1px solid #bdc9bf;background:white}
</style><body><nav><a href="/">Review queue</a></nav>""" + body + "</body></html>").encode()
            self.send_response(status)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(output)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'")
            self.end_headers()
            self.wfile.write(output)

        def form(self, action, fields):
            return f'<form method="post"><input type="hidden" name="token" value="{token}"><input type="hidden" name="action" value="{action}">{fields}</form>'

        def do_GET(self):
            if self.headers.get("Host") != host:
                return self.send_error(403)
            path = urlsplit(self.path).path
            try:
                pending = queue.pending()
                if path == "/":
                    links = "".join(
                        f'<li><a href="/claim/{cid}">{escape(statement)}</a> · {state}</li>'
                        for cid, statement, state, _ in pending
                    )
                    return self.page(f"<h1>Claims to review</h1><p>{len(pending)} pending</p><ul>{links}</ul>")
                match = routes.fullmatch(path)
                if not match:
                    return self.send_error(404)
                claim, action, candidate = match.groups()
                selected = next((row for row in pending if row[0] == claim), None)
                if not selected:
                    return self.send_error(404)
                body = f"<h1>{escape(selected[1])}</h1><p>{escape(selected[3])}</p>"
                if not action:
                    links = "".join(f'<li><a href="/claim/{claim}/candidate/{cid}">Zotero {escape(key)}, PDF page {page}</a> · {escape(terms)}{" · reviewed" if checked else ""}</li>'
                                    for cid, key, page, terms, checked in queue.candidates(claim))
                    reviews = "".join(f"<li>Zotero {escape(key)}, PDF page {page} · {stance} · {escape(rationale)}</li>"
                                      for key, page, stance, rationale in queue.reviews(claim))
                    return self.page(body + f"<h2>Candidate passages</h2><ul>{links}</ul>" + self.form(
                        "search", '<label>Search phrases, one per line<textarea name="terms" required></textarea></label>'
                                  '<label>Zotero item key (optional) <input name="item"></label><button>Find passages</button>') +
                        f"<h2>Recorded evidence</h2><ul>{reviews}</ul>" +
                        self.form("decide", '<label>Claim outcome <select name="status"><option>supported</option>'
                                  '<option>qualified</option><option>contradicted</option><option>insufficient</option></select></label>'
                                  '<label>Proposed wording <textarea name="edit"></textarea></label>' + reviewer_fields +
                                  '<button>Save outcome</button>'))
                pdf, page, item, title, excerpt = queue.original(claim, candidate)
                if action == "pdf":
                    with pdf.open("rb") as stream:
                        self.send_response(200)
                        self.send_header("Content-Type", "application/pdf")
                        self.send_header("Content-Length", str(pdf.stat().st_size))
                        self.send_header("Cache-Control", "no-store")
                        self.send_header("X-Content-Type-Options", "nosniff")
                        self.end_headers()
                        copyfileobj(stream, self.wfile)
                    return
                return self.page(body + f"<h2>{escape(title)}</h2><p>Zotero {escape(item)}, PDF page {page}</p>"
                                 f'<a href="/claim/{claim}/pdf/{candidate}#page={page}" target="_blank" rel="noopener">Open original PDF at page {page}</a>'
                                 f"<p>Candidate excerpt from Docling</p><blockquote>{escape(excerpt or '')}</blockquote>"
                                 + self.form("review", '<label><input type="checkbox" name="checked" value="yes" required> I checked the original PDF page</label>'
                                             '<label>Evidence stance <select name="stance"><option>supports</option><option>qualifies</option>'
                                             '<option>contradicts</option><option>irrelevant</option></select></label>'
                                             + reviewer_fields + '<button>Record evidence review</button>'))
            except (ValueError, FileNotFoundError) as exc:
                return self.page(f"<h1>Review unavailable</h1><p>{escape(str(exc))}</p>", 409)

        def do_POST(self):
            if self.headers.get("Host") != host or self.headers.get("Origin") != origin:
                return self.send_error(403)
            match = routes.fullmatch(urlsplit(self.path).path)
            length = self.headers.get("Content-Length", "")
            if not match or not length.isdecimal() or not 0 < int(length) <= 16000:
                return self.send_error(400)
            try:
                fields = parse_qs(self.rfile.read(int(length)).decode("utf-8"), max_num_fields=12)
            except ValueError:
                return self.send_error(400)
            def field(name):
                return fields.get(name, [""])[0]
            if not secrets.compare_digest(field("token"), token):
                return self.send_error(403)
            claim, route, candidate = match.groups()
            try:
                if claim not in {row[0] for row in queue.pending()}:
                    raise ValueError("This claim is already resolved or its card changed.")
                if route == "candidate" and field("action") == "review" and field("checked") == "yes":
                    pdf, page, *_ = queue.original(claim, candidate)
                    queue.store.review(queue.source_db, claim, candidate, pdf, field("stance"),
                                       field("rationale"), field("reviewer"), checked_page=page)
                elif route is None and field("action") == "search":
                    queue.store.search(queue.source_db, claim, field("terms").splitlines(), 25,
                                       item_key=field("item").strip() or None)
                elif route is None and field("action") == "decide":
                    queue.store.decide(queue.source_db, claim, field("status"), field("rationale"),
                                       field("reviewer"), field("edit"))
                else:
                    raise ValueError("Choose a valid action and confirm the original page check.")
            except (ValueError, FileNotFoundError) as exc:
                return self.page(f'<p>{escape(str(exc))}</p><p><a href="{escape(self.path, quote=True)}">Back to review</a></p>', 400)
            self.send_response(303)
            self.send_header("Location", "/" if field("action") == "decide" else f"/claim/{claim}")
            self.end_headers()

    reviewer_fields = ('<label>Reviewer <input name="reviewer" required></label>'
                       '<label>Rationale <textarea name="rationale" required></textarea></label>')
    return Handler


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", required=True, type=Path)
    parser.add_argument("--source-db", required=True, type=Path)
    parser.add_argument("--manifest", required=True, action="append", type=Path)
    parser.add_argument("--batch-receipt", type=Path, help="Show only claims from a queued.json receipt")
    parser.add_argument("--port", type=int, default=8767)
    args = parser.parse_args()
    scope = None
    if args.batch_receipt:
        receipt = json.loads(args.batch_receipt.read_text(encoding="utf-8"))
        if Path(receipt["review_db"]).resolve() != args.db.resolve():
            parser.error("The batch receipt belongs to a different review database")
        scope = frozenset(receipt["claim_ids"])
    queue = ReviewQueue(ReviewStore(args.db), args.source_db, args.manifest, scope)
    with HTTPServer(("127.0.0.1", args.port), None) as server:
        server.RequestHandlerClass = make_handler(queue, server.server_port)
        print(f"Evidence review queue at http://127.0.0.1:{server.server_port}/", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
