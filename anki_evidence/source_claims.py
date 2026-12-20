"""Version source-reviewed claims independently of Anki and verify their locators."""

import argparse
from contextlib import closing
import hashlib
import json
from pathlib import Path
import re
import sqlite3

from pypdf import PdfReader

from .workbench import file_sha256, now, read_only
from source_ingest.page_map import cite_coordinates, explicit_labels, reviewed_ordinals, stored_coordinates


STATUSES = {"supported", "qualified", "contradicted", "insufficient"}
HEX_ID = re.compile(r"[a-f0-9]{64}")


def encoded(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def fingerprint(value):
    return hashlib.sha256(encoded(value).encode("utf-8")).hexdigest()


def prepare(packet, book, intake, selection):
    """Bind an import to the reviewed chapter, explicit concepts, and optional reconciliations."""
    source, = intake["sources"]
    if (intake.get("approved_local_only") is not True or book.get("approved") is not True
            or source["source_sha256"] != packet["chapter_sha256"]
            or source["zotero_item_key"] != packet["zotero_item_key"]
            or source["original_book_item_key"] != book["zotero_book_key"]
            or book["source_sha256"] != packet["source_sha256"]):
        raise ValueError("Packet and approved source identities differ")
    chapters = [c for c in book["chapters"] if c.get("resolved_item_key") == source["zotero_item_key"]]
    if len(chapters) != 1 or chapters[0]["start_page"] != source["original_pdf_start"]:
        raise ValueError("Chapter mapping differs from the approved book")
    rows = {row["id"]: row for row in packet["claims"]}
    if len(rows) != len(packet["claims"]) or not selection or not set(selection) <= rows.keys():
        raise ValueError("Select existing unique packet claims")
    result = []
    for key, assignment in selection.items():
        row = rows[key]
        topics = assignment["concepts"]
        if (not topics or any(not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", t) for t in topics)
                or len(set(topics)) != len(topics)):
            raise ValueError("Assign reviewed concept IDs explicitly")
        equivalent = assignment.get("equivalent_legacy_claim")
        if equivalent is not None and not HEX_ID.fullmatch(equivalent):
            raise ValueError("An equivalent legacy claim needs its exact ID")
        status = assignment.get("status", "supported")
        if status not in STATUSES or row.get("status") != "supported_by_original_chapter":
            raise ValueError("Provide a disposition and a reviewed source packet claim")
        if (not row["claim"].strip() or not row["review_note"].strip() or not row["evidence"]
                or not row["kind"].strip() or not all(isinstance(ref, str) and ref.strip() for ref in row["references"])):
            raise ValueError("Incomplete reviewed claim")
        result.append({
            "id": fingerprint(["source-claim", source["zotero_library_id"], source["zotero_item_key"], key]),
            "local_key": key, "text": row["claim"], "kind": row["kind"], "status": status,
            "rationale": row["review_note"], "concepts": topics, "equivalent_legacy_claim": equivalent,
            "reported_references": row["references"], "evidence": row["evidence"],
            "extraction": packet["extraction_id"], "document": source["source_sha256"],
            "item": source["zotero_item_key"], "library": source["zotero_library_id"],
            "attachment": source["zotero_attachment_key"], "title": source["title"],
            "parent_path": str(Path(book["source_pdf"]).resolve()), "parent_hash": book["source_sha256"],
            "start": chapters[0]["start_page"], "end": chapters[0]["end_page"],
            "printed_start": source.get("printed_page_start"),
        })
    return result


class Registry:
    def __init__(self, path, evidence, *, readonly=True):
        self.path = Path(path)
        self.evidence = evidence
        self.readonly = readonly
        if not readonly:
            with closing(sqlite3.connect(self.path)) as db, db:
                app_id = db.execute("PRAGMA application_id").fetchone()[0]
                existing = db.execute("SELECT 1 FROM sqlite_master WHERE type='table' LIMIT 1").fetchone()
                if app_id != 0x50415343 and (app_id or existing):
                    raise ValueError("Choose a separate source claim registry database")
                db.execute("PRAGMA application_id=0x50415343")
                db.execute("""CREATE TABLE IF NOT EXISTS claim_revisions (
                    sequence INTEGER PRIMARY KEY, claim_id TEXT NOT NULL, revision TEXT NOT NULL UNIQUE,
                    previous TEXT, payload TEXT NOT NULL, reviewer TEXT NOT NULL, decided_at TEXT NOT NULL)""")

    def history(self, claim_id=None):
        query = "SELECT revision,previous,payload,reviewer,decided_at FROM claim_revisions"
        sql, args = (query, ()) if claim_id is None else (query + " WHERE claim_id=?", (claim_id,))
        with closing(read_only(self.path)) as db:
            rows = db.execute(sql + " ORDER BY sequence", args).fetchall()
        result = []
        for revision, previous, payload, reviewer, decided_at in rows:
            record = json.loads(payload)
            if fingerprint(record) != revision:
                raise ValueError("Source claim revision was altered")
            result.append({**record, "revision": revision, "previous": previous,
                           "reviewer": reviewer, "decided_at": decided_at})
        return result

    def active(self):
        return {row["id"]: row for row in self.history()}

    def admit(self, records, expected, reviewer):
        if self.readonly or not reviewer.strip() or fingerprint(records) != expected:
            raise ValueError("An explicit reviewer and the exact planned import digest are required")
        if len({r["id"] for r in records}) != len(records):
            raise ValueError("Each import needs unique claim identities")
        self.resolve_many(records, check_original=True)
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            for record in records:
                revision = fingerprint(record)
                row = db.execute("SELECT revision FROM claim_revisions WHERE claim_id=? ORDER BY sequence DESC LIMIT 1",
                                 (record["id"],)).fetchone()
                previous = row[0] if row else None
                if previous == revision:
                    continue
                if db.execute("SELECT 1 FROM claim_revisions WHERE revision=?", (revision,)).fetchone():
                    raise ValueError("Historical revision cannot replace the current decision by replay")
                db.execute("INSERT INTO claim_revisions VALUES (NULL,?,?,?,?,?,?)",
                           (record["id"], revision, previous, encoded(record), reviewer.strip(), now()))

    def resolve_many(self, records, *, check_original=False):
        """Return verified materials and diagnostics, preserving historical source identities."""
        from book_chapters.reviewed_study import normalized

        cache, page_maps, valid, problems = {}, {}, {}, {}
        with closing(read_only(self.evidence.source_db)) as db:
            for row in records:
                try:
                    key = (row["library"], row["item"], row["attachment"], row["document"])
                    chapter = self.evidence.attachments.get(key)
                    parent = Path(row["parent_path"])
                    for path, expected in ((chapter, row["document"]), (parent, row["parent_hash"])):
                        if (path, expected) not in cache:
                            cache[path, expected] = bool(path and path.is_file() and file_sha256(path) == expected)
                        if not cache[path, expected]:
                            raise ValueError("Reviewed PDF is missing or changed")
                    if key not in page_maps:
                        identity = row["library"], row["item"], row["document"]
                        page_maps[key] = stored_coordinates(db, *identity), reviewed_ordinals(db, *identity)
                    indexed, reviewed_folios = page_maps[key]
                    if check_original and parent not in cache:
                        reader = PdfReader(parent)
                        cache[parent] = (reader, explicit_labels(reader))
                    grouped = {}
                    for ref in row["evidence"]:
                        page, original = ref["chapter_pdf_page"], ref["book_pdf_page"]
                        mapped = cite_coordinates({"indexed_pages": indexed, "original_pdf_start": row["start"],
                                                   "printed_page_start": row["printed_start"]}, page)
                        if (original != row["start"] + page - 1 or not row["start"] <= original <= row["end"]
                                or mapped["book_pdf_page"] != original or mapped["printed_page"] != ref["printed_page"]):
                            raise ValueError("Reviewed page mapping differs")
                        found = db.execute("""SELECT e.content FROM elements e JOIN extractions x USING(extraction_id)
                              JOIN source_documents d ON d.document_id=x.document_id JOIN sources s USING(source_id)
                              WHERE e.extraction_id=? AND e.element_id=? AND e.local_page=? AND x.document_id=?
                                AND x.status='complete' AND e.kind='text'
                                AND s.zotero_library_id=? AND s.zotero_item_key=? AND d.zotero_attachment_key=?""",
                                           (row["extraction"], ref["element"], page, row["document"], *key[:3])).fetchone()
                        anchor = normalized(ref["anchor"])
                        if not found or not anchor or anchor not in normalized(found[0]):
                            raise ValueError("Reviewed passage no longer resolves")
                        if check_original:
                            pdf, labels = cache[parent]
                            if (anchor not in normalized(pdf.pages[original - 1].extract_text() or "")
                                    or (page not in reviewed_folios and labels is not None
                                        and labels[original - 1] != str(ref["printed_page"]))):
                                raise ValueError("Evidence differs from the original PDF page")
                        cite = grouped.setdefault(page, {
                            "zotero_item_key": row["item"], "title": row["title"], "pdf_page": page,
                            "document_sha256": row["document"], "locators": [],
                        })
                        loc = {"extraction_id": row["extraction"], "element_id": ref["element"]}
                        if loc not in cite["locators"]:
                            cite["locators"].append(loc)
                    if check_original:
                        evidence_text = [normalized(cache[parent][0].pages[r["book_pdf_page"] - 1].extract_text() or "")
                                         for r in row["evidence"]]
                        if any(not any(normalized(ref) in page for page in evidence_text)
                               for ref in row["reported_references"]):
                            raise ValueError("Reported reference is absent from the reviewed pages")
                    valid[row["id"]] = (row, list(grouped.values()), chapter)
                except (ValueError, OSError, IndexError) as exc:
                    if check_original:
                        raise
                    problems[row["id"]] = str(exc)
        return valid, problems

    def material(self, row, originals=None):
        resolved, _ = self.resolve_many([row])
        if row["status"] != "supported" or row["id"] not in resolved:
            raise ValueError(f"Claim {row['id']} needs current, unconflicted source support")
        _, cites, chapter = resolved[row["id"]]
        if originals is not None:
            for cite in cites:
                originals.setdefault((row["document"], cite["pdf_page"]), chapter)
        return {"claim_id": row["id"], "claim_revision": row["revision"], "kind": "paraphrase",
                "text": row["text"], "citations": cites, "reported_references": row["reported_references"]}


def main():
    from .queue import ReviewQueue

    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("packet", "book", "intake", "selection", "source-db", "registry"):
        parser.add_argument(f"--{name}", type=Path, required=True)
    parser.add_argument("--approve", help="Expected digest from the reviewed plan")
    parser.add_argument("--reviewer")
    args = parser.parse_args()
    load = lambda path: json.loads(path.read_text(encoding="utf-8-sig"))
    records = prepare(load(args.packet), load(args.book), load(args.intake), load(args.selection))
    summary = {"digest": fingerprint(records), "claims": {r["local_key"]: r["id"] for r in records}}
    if args.approve:
        if args.approve != summary["digest"] or not (args.reviewer or "").strip():
            parser.error("Approval requires the exact plan digest and reviewer")
        root = Path(__file__).resolve().parents[1] / "data"
        if not args.registry.resolve().is_relative_to(root):
            parser.error("Use the ignored local data directory for the private registry")
        evidence = ReviewQueue(None, args.source_db, [args.intake])
        Registry(args.registry, evidence, readonly=False).admit(records, args.approve, args.reviewer)
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
