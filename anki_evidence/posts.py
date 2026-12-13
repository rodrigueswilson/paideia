"""Draft private study posts from reviewed claims and gate the local feed."""

import argparse
from contextlib import closing
import hashlib
import json
from pathlib import Path
import re
import sqlite3

from .concepts import load_topics
from .post_packet import write_packet
from .queue import ReviewQueue
from .workbench import ReviewStore, now, read_only


class PostQueue:
    def __init__(self, path, evidence, *, readonly=False, topics=None, registry=None):
        self.path = Path(path)
        self.evidence = evidence
        self.readonly = readonly
        self.topics = topics
        self.registry = registry
        if readonly:
            with closing(self.connect()) as db:
                db.execute("SELECT 1 FROM posts LEFT JOIN editorial_decisions USING(revision) LIMIT 1")
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(self.connect()) as db, db:
            app_id = db.execute("PRAGMA application_id").fetchone()[0]
            tables = {row[0] for row in db.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
            )}
            if app_id not in {0, 0x50415054} or (tables and tables != {"posts", "editorial_decisions"}):
                raise ValueError("Choose a separate Paideia editorial database")
            db.execute("PRAGMA application_id=0x50415054")
            db.execute("CREATE TABLE IF NOT EXISTS posts (revision TEXT PRIMARY KEY, "
                       "payload TEXT NOT NULL, queued_at TEXT NOT NULL)")
            db.execute("""CREATE TABLE IF NOT EXISTS editorial_decisions (
                revision TEXT PRIMARY KEY REFERENCES posts(revision),
                outcome TEXT NOT NULL CHECK(outcome IN ('approved','changes_requested')),
                editor TEXT NOT NULL, rationale TEXT NOT NULL, decided_at TEXT NOT NULL
            )""")

    def connect(self):
        db = read_only(self.path) if self.readonly else sqlite3.connect(self.path)
        db.execute("PRAGMA foreign_keys=ON")
        return db

    def material(self, claim_ids, originals=None):
        result = []
        source_claims = self.registry.active() if self.registry else {}
        store = self.evidence.store
        with closing(store.connect()) as db:
            db.execute("BEGIN")
            for claim_id in dict.fromkeys(claim_ids):
                if claim_id in source_claims:
                    result.append(self.registry.material(source_claims[claim_id], originals))
                    continue
                claim = db.execute("""
                    SELECT a.statement,a.kind,a.card_fingerprint,a.status FROM claims a
                    JOIN cards c ON c.note_id=a.note_id
                    WHERE a.claim_id=? AND a.atomic=1 AND a.card_fingerprint=c.fingerprint
                """, (claim_id,)).fetchone()
                if (not claim or claim[1] != "paraphrase" or claim[3] != "supported"
                        or store.effective_status(self.evidence.source_db, db, claim_id, claim[3]) != "supported"):
                    raise ValueError(f"Claim {claim_id} needs current, unconflicted paraphrase support")
                citations = {}
                reviewed = store.current_evidence(self.evidence.source_db, db, claim_id)
                for stance, item, page, element, extraction, document, source in reviewed:
                    if stance != "supports":
                        continue
                    candidate = db.execute("""
                        SELECT candidate_id FROM candidates WHERE claim_id=? AND source_id=? AND element_id=?
                    """, (claim_id, source, element)).fetchone()[0]
                    pdf, checked_page, checked_item, title, _ = self.evidence.original(claim_id, candidate)
                    if (item, page) != (checked_item, checked_page):
                        raise ValueError("A source locator changed during the post check")
                    if originals is not None:
                        originals.setdefault((document, page), pdf)
                    stored = citations.setdefault((item, document, page), {
                        "zotero_item_key": item, "title": title, "pdf_page": page,
                        "document_sha256": document, "locators": [],
                    })
                    locator = {"extraction_id": extraction, "element_id": element}
                    if locator not in stored["locators"]:
                        stored["locators"].append(locator)
                if not citations:
                    raise ValueError(f"Claim {claim_id} lacks an original PDF citation")
                ordered = [citations[key] for key in sorted(citations)]
                for cite in ordered:
                    cite["locators"].sort(key=lambda row: (row["extraction_id"], row["element_id"]))
                result.append({"claim_id": claim_id, "card_fingerprint": claim[2],
                               "kind": claim[1], "text": claim[0], "citations": ordered})
        return result

    def concept_material(self, concept_ids, claims, originals=None):
        if not self.topics:
            raise ValueError("Concept profiles require the private topic file")
        labels, assignments, profiles = self.topics
        known = {claim["claim_id"]: claim for claim in claims}
        result = []

        def citations(refs):
            citations = []
            for ref in refs:
                cid = ref["claim_id"]
                if cid not in known:
                    [known[cid]] = self.material([cid], originals)
                matches = [cite for cite in known[cid]["citations"]
                           if (cite["zotero_item_key"], cite["pdf_page"]) == (ref["item"], ref["page"])]
                if len(matches) != 1:
                    raise ValueError("A concept profile source page no longer resolves")
                if matches[0] not in citations:
                    citations.append(matches[0])
            return citations

        for concept in dict.fromkeys(concept_ids):
            if concept not in profiles or not any(concept in assignments.get(row["claim_id"], [])
                                                   for row in claims):
                raise ValueError(f"Concept {concept} needs a profile and a related claim in the post")
            profile = profiles[concept]
            example = profile["example"]
            result.append({
                "id": concept, "title": labels[concept], "definition": profile["definition"],
                "citations": citations(profile["definition_sources"]),
                "example": {"kind": example["kind"], "text": example["text"],
                            **({"interpretation": example["interpretation"]} if "interpretation" in example else {}),
                            "citations": citations(example.get("sources", []))},
                "practice": profile["practice"],
            })
        return result

    def enqueue(self, title, objective, prompt, claim_ids, *, concepts=(), supersedes=None):
        if not all(v.strip() for v in (title, objective, prompt)) or not claim_ids:
            raise ValueError("Provide a title, objective, practice prompt, and at least one claim")
        if not prompt.strip().endswith("?"):
            raise ValueError("Write the practice prompt as a question")
        payload = {"title": title.strip(), "objective": objective.strip(), "prompt": prompt.strip(),
                   "claims": self.material(claim_ids)}
        if concepts:
            payload["concepts"] = self.concept_material(concepts, payload["claims"])
        if supersedes:
            _, status, *_ = self.get(supersedes)
            if status != "approved":
                raise ValueError("A replacement must name an approved revision")
            payload["supersedes"] = supersedes
        body = json.dumps(payload, sort_keys=True, ensure_ascii=False)
        revision = hashlib.sha256(body.encode()).hexdigest()
        with closing(self.connect()) as db, db:
            db.execute("INSERT OR IGNORE INTO posts VALUES (?,?,?)", (revision, body, now()))
        return revision

    def list_items(self):
        with closing(self.connect()) as db:
            return [{"revision": revision, "title": json.loads(body)["title"], "status": status}
                    for revision, body, status in db.execute("""
                        SELECT p.revision,p.payload,COALESCE(d.outcome,'pending')
                        FROM posts p LEFT JOIN editorial_decisions d USING(revision)
                        ORDER BY p.queued_at,p.revision
                    """)]

    def get(self, revision):
        with closing(self.connect()) as db:
            row = db.execute("""
                SELECT p.payload,COALESCE(d.outcome,'pending'),d.editor,d.rationale
                FROM posts p LEFT JOIN editorial_decisions d USING(revision) WHERE p.revision=?
            """, (revision,)).fetchone()
        if not row or hashlib.sha256(row[0].encode()).hexdigest() != revision:
            raise ValueError("Post revision is missing or its content changed")
        return json.loads(row[0]), row[1], row[2], row[3]

    def check_current(self, payload, originals=None):
        claims = self.material([row["claim_id"] for row in payload["claims"]], originals)
        if claims != payload["claims"]:
            raise ValueError("Post wording or original PDF evidence changed")
        if payload.get("concepts"):
            if self.concept_material([row["id"] for row in payload["concepts"]], claims, originals) != payload["concepts"]:
                raise ValueError("Concept profile wording or evidence changed")

    def decide(self, revision, outcome, editor, rationale):
        if outcome not in {"approved", "changes_requested"} or not editor.strip() or not rationale.strip():
            raise ValueError("Enter a valid outcome, editor, and rationale")
        payload, status, *_ = self.get(revision)
        if status != "pending":
            raise ValueError("This exact revision already has a decision")
        if outcome == "approved":
            self.check_current(payload)
        with closing(self.connect()) as db, db:
            parent = payload.get("supersedes")
            if outcome == "approved" and parent:
                db.execute("BEGIN IMMEDIATE")
                approved = db.execute("SELECT payload FROM posts JOIN editorial_decisions USING(revision) "
                                      "WHERE outcome = 'approved'")
                if any(json.loads(body).get("supersedes") == parent for (body,) in approved):
                    raise ValueError("The previous revision already has an approved replacement")
            db.execute("INSERT INTO editorial_decisions VALUES (?,?,?,?,?)",
                       (revision, outcome, editor.strip(), rationale.strip(), now()))
        if outcome == "approved":
            return self.verify_feed(revision)

    def feed(self, *, diagnostics=None, source_review=None):
        ready, stale_source_posts = [], []
        for item in self.list_items():
            if item["status"] != "approved":
                continue
            revision = item["revision"]
            try:
                payload, _, _, _ = self.get(revision)
            except (ValueError, OSError) as exc:
                if diagnostics is not None:
                    diagnostics[revision] = str(exc)
                continue
            try:
                self.check_current(payload)
            except (ValueError, OSError) as exc:
                if diagnostics is not None:
                    diagnostics[revision] = str(exc)
                if any("claim_revision" in claim for claim in payload["claims"]):
                    stale_source_posts.append(payload)
                    if source_review is not None:
                        source_review[revision] = (payload, str(exc))
                continue
            ready.append({"revision": revision, **payload})
        superseded = set()
        for post in ready + stale_source_posts:
            parent = post.get("supersedes")
            while parent and parent not in superseded:
                superseded.add(parent)
                previous, _, *_ = self.get(parent)
                parent = previous.get("supersedes")
        return [post for post in ready if post["revision"] not in superseded]

    def verify_feed(self, revision):
        payload, status, *_ = self.get(revision)
        if status != "approved":
            raise ValueError("Feed verification requires a manually approved revision")
        matches = [row for row in self.feed() if row["revision"] == revision]
        if matches != [{"revision": revision, **payload}]:
            raise ValueError("Approval is recorded but the exact revision and citations are not in the feed. "
                             "Check source and claim currency before retrying verify-feed.")
        return {"revision": revision, "feed_verified": True, "claims": len(payload["claims"]),
                "citations": sum(len(claim["citations"]) for claim in payload["claims"])}


def markdown(payload, revision, status, citation_pages=None):
    def literal(text):
        return re.sub(r"([\\`*_{}\[\]<>#|])", r"\\\1", " ".join(text.split()))

    def sources(citations):
        def page_label(cite):
            mapped = citation_pages(cite["zotero_item_key"], cite["document_sha256"], cite["pdf_page"]) if citation_pages else None
            if mapped:
                return (f"chapter PDF p. {mapped['chapter_pdf_page']}; book PDF p. "
                        f"{mapped['book_pdf_page']} (printed p. {mapped['printed_page']})")
            return f"original PDF p. {cite['pdf_page']}"
        return "; ".join(f"*{literal(cite['title'])}*, {page_label(cite)} "
                         f"(Zotero {literal(cite['zotero_item_key'])})" for cite in citations)

    lines = [f"# {literal(payload['title'])}", "",
             f"Private study post · Editorial status: **{status}**", "",
             f"**Study goal:** {literal(payload['objective'])}", ""]
    if payload.get("concepts"):
        lines.extend(["## Concepts in practice", ""])
        for concept in payload["concepts"]:
            example = concept["example"]
            label = "Example from the sources" if example["kind"] == "source" else "Illustrative example"
            example_sources = f" — {sources(example['citations'])}" if example["citations"] else ""
            lines.extend([f"### {literal(concept['title'])}", "",
                          f"**Definition:** {literal(concept['definition'])} — {sources(concept['citations'])}", "",
                          f"**{label}:** {literal(example['text'])}{example_sources}", ""])
            if "interpretation" in example:
                lines.extend([f"**Interpretation:** {literal(example['interpretation'])}", ""])
            lines.extend([f"**Bilingual classroom suggestion:** {literal(concept['practice'])}", ""])
    lines.extend(["## What the sources say", ""])
    for claim in payload["claims"]:
        lines.extend([f"{literal(claim['text'])} — {sources(claim['citations'])}", ""])
    lines.extend(["## Quick recall", "", literal(payload["prompt"]), "", f"Revision: `{revision}`", ""])
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", required=True, type=Path)
    parser.add_argument("--review-db", required=True, type=Path)
    parser.add_argument("--source-db", required=True, type=Path)
    parser.add_argument("--manifest", required=True, action="append", type=Path)
    parser.add_argument("--graph-topics", type=Path)
    parser.add_argument("--source-claims", type=Path)
    commands = parser.add_subparsers(dest="command", required=True)
    submit = commands.add_parser("enqueue")
    for option in ("title", "objective", "prompt"):
        submit.add_argument(f"--{option}", required=True)
    submit.add_argument("--claim", required=True, action="append")
    submit.add_argument("--concept", action="append", default=[])
    submit.add_argument("--supersedes")
    show = commands.add_parser("show")
    show.add_argument("revision")
    show.add_argument("--output", type=Path)
    packet = commands.add_parser("packet")
    packet.add_argument("revision")
    packet.add_argument("--output", required=True, type=Path)
    decide = commands.add_parser("decide")
    decide.add_argument("revision")
    decide.add_argument("outcome", choices=["approved", "changes_requested"])
    decide.add_argument("--editor", required=True)
    decide.add_argument("--rationale", required=True)
    commands.add_parser("list")
    commands.add_parser("feed")
    verify = commands.add_parser("verify-feed")
    verify.add_argument("revision")
    args = parser.parse_args()
    if args.db.resolve() in {args.review_db.resolve(), args.source_db.resolve()}:
        parser.error("Use a separate database for the editorial queue")
    try:
        topics = load_topics(args.graph_topics) if args.graph_topics else None
        from .source_claims import Registry
        evidence = ReviewQueue(ReviewStore(args.review_db), args.source_db, args.manifest)
        registry = Registry(args.source_claims, evidence) if args.source_claims else None
        queue = PostQueue(args.db, evidence, topics=topics, registry=registry)
        if args.command == "enqueue":
            output = {"revision": queue.enqueue(args.title, args.objective, args.prompt, args.claim,
                                                concepts=args.concept, supersedes=args.supersedes)}
        elif args.command == "show":
            payload, status, *_ = queue.get(args.revision)
            text = markdown(payload, args.revision, status, queue.evidence.citation_pages)
            if args.output:
                with args.output.open("x", encoding="utf-8") as file:
                    file.write(text)
            else:
                print(text, end="")
            return
        elif args.command == "decide":
            proof = queue.decide(args.revision, args.outcome, args.editor, args.rationale)
            output = {"revision": args.revision, "status": args.outcome}
            if proof:
                output.update(proof)
        elif args.command == "packet":
            output = write_packet(queue, args.revision, args.output)
        elif args.command == "verify-feed":
            output = queue.verify_feed(args.revision)
        elif args.command == "list":
            output = queue.list_items()
        else:
            output = queue.feed()
    except (ValueError, OSError, sqlite3.Error) as exc:
        parser.exit(1, f"{exc}\n")
    print(json.dumps(output, ensure_ascii=True, indent=2))


if __name__ == "__main__":
    main()
