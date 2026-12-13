"""Local, read-only checks for a reviewed chapter study workflow."""

import argparse
from contextlib import closing
import json
from pathlib import Path
import re
import sqlite3

from pypdf import PdfReader

from anki_evidence.concepts import load_topics
from anki_evidence.expansion import claims_by_text, verified_additions
from anki_evidence.workbench import file_sha256, read_only
from paideia_pilot.private_feed import load_bibliography, open_private_feed, reader_posts
from paideia_pilot.frameworks_graph import project_graph
from source_ingest.page_map import explicit_labels, printed_value, reviewed_ordinals, stored_coordinates


def load(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def chapter_source(book, chapter, intake):
    """Check identity and page mapping shared by bibliography and readiness."""
    if not book.get("approved") or not book.get("zotero_book_key"):
        raise ValueError("The parent book manifest needs reviewed approval and identity")
    if not chapter.get("resolved_item_key") or not chapter.get("attachment_key"):
        raise ValueError("The chapter has no reviewed Zotero item and attachment")
    sources = intake.get("sources", [])
    if len(sources) != 1:
        raise ValueError("A chapter intake manifest must contain one source")
    source = sources[0]
    if (source.get("zotero_item_key") != chapter["resolved_item_key"]
            or source.get("item_type") != "bookSection"
            or source.get("zotero_attachment_key") != chapter["attachment_key"]
            or source.get("original_book_item_key") != book["zotero_book_key"]
            or source.get("original_pdf_start") != chapter["start_page"]
            or source.get("title") != chapter["title"]
            or source.get("pages") != chapter["printed_pages"]):
        raise ValueError("Chapter intake identity or source page mapping changed")
    printed = chapter["printed_pages"].split("-", 1)[0]
    if source.get("printed_page_start") is not None and str(source["printed_page_start"]) != printed:
        raise ValueError("Chapter printed page mapping changed")
    if not re.fullmatch(r"[a-f0-9]{64}", source.get("source_sha256", "")):
        raise ValueError("Chapter source hash is missing")
    return source


def creator_name(creator):
    if not isinstance(creator, dict):
        raise ValueError("Chapter creator needs reviewed name parts")
    parts = (creator.get("firstName", ""), creator.get("lastName", ""))
    if any(not isinstance(part, str) for part in parts):
        raise ValueError("Chapter creator needs reviewed name parts")
    name = " ".join(part.strip() for part in parts if part.strip())
    if not name:
        raise ValueError("Chapter creator name is missing")
    return name


def bibliography_candidates(book_manifest, intake_manifests, bibliography):
    """Propose missing entries; never install them as verified bibliography."""
    book = load(book_manifest)
    if file_sha256(Path(book["source_pdf"])) != book["source_sha256"]:
        raise ValueError("Parent book PDF changed")
    existing = load_bibliography(Path(bibliography))
    chapters = {row.get("resolved_item_key"): row for row in book.get("chapters", []) if row.get("include")}
    if not chapters or len(chapters) != sum(bool(row.get("include")) for row in book.get("chapters", [])):
        raise ValueError("Book manifest needs unique reviewed chapters")
    entries = []
    seen = set()
    for path in intake_manifests:
        intake = load(path)
        sources = intake.get("sources", [])
        item = sources[0].get("zotero_item_key") if len(sources) == 1 else None
        if item not in chapters or item in seen:
            raise ValueError("Intake does not identify one unique reviewed chapter")
        seen.add(item)
        source = chapter_source(book, chapters[item], intake)
        status = source.get("citation_status", "")
        if (not intake.get("approved_local_only") or not status.startswith("verified_original_pdf_")
                or not status.endswith("_mapping")):
            raise ValueError("Chapter intake is not approved with checked citation mapping")
        if file_sha256(Path(source["source_pdf"])) != source["source_sha256"]:
            raise ValueError("Chapter PDF changed")
        identity = item, source["source_sha256"]
        if identity in existing:
            continue
        year = str(source.get("date", ""))[:4]
        if not re.fullmatch(r"\d{4}", year):
            raise ValueError("Chapter publication year needs review")
        authors = [creator_name(value) for value in chapters[item].get("authors", [])]
        if not authors:
            raise ValueError("Chapter authors need review")
        entries.append({"zotero_item_key": item, "document_sha256": source["source_sha256"],
                        "authors": authors, "year": int(year),
                        "basis": "Candidate from reviewed parent edition and checked chapter intake; confirm before merging."})
    return {"schema_version": 1, "review_status": "pending", "entries": entries,
            "checked_chapters": len(seen), "note": "Review candidates and merge into the private bibliography explicitly."}


def chapter_readiness(book_manifest, ledger_path, chapter_number, config_path):
    """Recheck a completed chapter without changing Zotero, sources, posts or Anki."""
    book, ledger = load(book_manifest), load(ledger_path)
    if type(chapter_number) is not int or not 1 <= chapter_number <= len(book.get("chapters", [])):
        raise ValueError("Choose a chapter in the reviewed book")
    chapter = book["chapters"][chapter_number - 1]
    row = ledger["chapters"][chapter_number - 1]
    if row.get("number") != chapter_number:
        raise ValueError("Chapter ledger order changed")
    errors = []
    def require(condition, message):
        if not condition:
            errors.append(message)

    require(all(previous.get("status", "").startswith("complete") for previous in ledger["chapters"][:chapter_number - 1]),
            "An earlier chapter is incomplete")
    require(row.get("status", "").startswith("complete"), "Chapter disposition is incomplete")
    require(row.get("book_pdf_start") == chapter.get("start_page") and row.get("book_pdf_end") == chapter.get("end_page"),
            "Chapter ledger page range changed")
    if not row.get("ingestion"):
        errors.append("Chapter intake and extraction are missing")
        return {"chapter": chapter_number, "ready": False, "checks": ["ordered_disposition"], "errors": errors}
    intake_path = Path(ledger_path).parent / row["ingestion"]["manifest"]
    intake = load(intake_path)
    source = chapter_source(book, chapter, intake)
    require(bool(intake.get("approved_local_only")), "Local-only intake approval is missing")
    require(file_sha256(Path(book["source_pdf"])) == book["source_sha256"], "Parent book PDF changed")
    require(file_sha256(Path(source["source_pdf"])) == source["source_sha256"], "Chapter PDF changed")
    parent, split = PdfReader(book["source_pdf"]), PdfReader(source["source_pdf"])
    start, end = chapter["start_page"], chapter["end_page"]
    require(len(split.pages) == end - start + 1, "Chapter PDF page count differs from reviewed range")
    if len(split.pages) == end - start + 1:
        require(all(split.pages[offset].extract_text() == parent.pages[start - 1 + offset].extract_text()
                    for offset in range(len(split.pages))), "Split pages differ from the parent PDF")
    if row.get("evidence"):
        local_pages = row["evidence"]["chapter_local_pages"]
        book_pages = row["evidence"]["original_book_pdf_pages"]
        require([start + page - 1 for page in local_pages] == book_pages, "Evidence page mapping changed")

    config = load(config_path)
    source_db = Path(config["source_db"])
    with closing(read_only(source_db)) as db:
        identity = source["zotero_library_id"], source["zotero_item_key"], source["source_sha256"]
        indexed = stored_coordinates(db, *identity)
        reviewed_folios = reviewed_ordinals(db, *identity)
        extraction = db.execute("""SELECT 1 FROM extractions
            WHERE document_id=? AND extraction_id=? AND status='complete'""",
                                (source["source_sha256"], row["ingestion"]["extraction_id"])).fetchone()
    require(extraction is not None, "The ledger's exact chapter extraction is missing or incomplete")
    labels = explicit_labels(parent)
    printed_start = source.get("printed_page_start")
    if indexed:
        expected = {local: {"chapter_pdf_page": local, "book_pdf_page": page,
                            "printed_page": (printed_value(labels[page - 1]) if labels is not None
                                             else printed_start + local - 1 if printed_start is not None else None)}
                    for local, page in enumerate(range(start, end + 1), 1)}
        for local in reviewed_folios & expected.keys():
            expected[local]["printed_page"] = indexed[local]["printed_page"]
        require(indexed == expected, "Stored page index differs from original PDF mapping")
    elif labels is not None and printed_start is not None:
        require(all(labels[page - 1] == str(printed_start + local)
                    for local, page in enumerate(range(start, end + 1))),
                "Printed page labels differ from reviewed mapping; index exact page labels first")

    if row.get("status") == "complete_verified_no_new_content":
        disposition = row.get("no_new_content") or {}
        require(bool(disposition.get("rationale", "").strip()), "No-new-content disposition needs a rationale")
        require(bool(disposition.get("covered_claim_ids")), "No-new-content disposition needs existing claim links")
        if disposition.get("covered_claim_ids"):
            review = open_private_feed(Path(config_path)).graph_queue.evidence.store
            with closing(review.connect()) as db:
                for claim in disposition["covered_claim_ids"]:
                    status = db.execute("SELECT status FROM claims WHERE claim_id=?", (claim,)).fetchone()
                    require(status is not None and review.effective_status(source_db, db, claim, status[0]) == "supported",
                            "Previously covered claim lacks current support")
        return {"chapter": chapter_number, "ready": not errors,
                "checks": ["ordered_disposition", "verified_pdf_mapping", "complete_extraction",
                           "no_new_content_rationale_and_links"], "errors": errors}

    if not all(row.get(field) for field in ("evidence", "concept_claim_links", "post", "anki")):
        errors.append("Chapter evidence, concept links, post or Anki proposal is missing")
        return {"chapter": chapter_number, "ready": False,
                "checks": ["ordered_disposition", "verified_pdf_mapping", "complete_extraction"], "errors": errors}

    feed = open_private_feed(Path(config_path))
    review = feed.graph_queue.evidence.store
    claims = row["concept_claim_links"]["claims"]
    require(len(claims) == row["evidence"]["supported_claims"], "Claim count differs from ledger")
    with closing(review.connect()) as db:
        for claim in claims:
            status = db.execute("SELECT status FROM claims WHERE claim_id=?", (claim,)).fetchone()
            require(status is not None and review.effective_status(source_db, db, claim, status[0]) == "supported",
                    "Claim lacks current support")
    concepts, assignments, profiles = load_topics(Path(config["graph_claim_topics"]))
    for concept in row["concept_claim_links"]["concepts"]:
        require(concept in concepts and concept in profiles
                and any(concept in assignments.get(claim, []) for claim in claims),
                "Chapter concept is not linked to a supported claim and profile")
    post = row["post"]
    revisions = post.get("revisions") or [post.get("revision")]
    try:
        ready_posts = {item["id"] for item in reader_posts(feed)}
        require(all(revision in ready_posts for revision in revisions), "Approved chapter post is absent from reader")
    except (ValueError, OSError) as exc:
        errors.append(f"Reader projection failed: {exc}")

    prefix = f"chapter-{chapter_number:02d}"
    run = Path(ledger_path).parent / f"{prefix}-rehearsal"
    record, additions = verified_additions(run)
    require(len(additions) == row["anki"]["cards"], "Chapter proposal count differs from rehearsal")
    require(set(claims_by_text(additions).values()) == set(claims), "Rehearsed claims differ from reviewed claims")
    require(file_sha256(run / "rehearsal.json") == row["anki"]["rehearsal_sha256"],
            "Chapter rehearsal hash differs from ledger")
    batch = load(Path(ledger_path).parent / f"{prefix}-batch.json")
    require(len(batch["edits"]) == len(additions)
            and all(edit["action"] == "add" for edit in batch["edits"]), "Chapter batch differs from additions")
    return {"chapter": chapter_number, "ready": not errors, "checks": [
        "ordered_disposition", "verified_pdf_mapping", "complete_extraction", "current_claims_and_concepts",
        "approved_post", "intact_anki_copy_rehearsal"], "errors": errors}


def projection_readiness(config_path, stage, expected_posts=()):
    feed = open_private_feed(Path(config_path))
    registry = feed.graph_queue.registry
    errors, details = [], {}
    if stage == "source":
        if registry is None:
            errors.append("No source claim registry configured")
        else:
            active = registry.active()
            valid, issues = registry.resolve_many(active.values())
            details["verified_claims"] = len(valid)
            errors.extend(f"{claim}: {reason}" for claim, reason in issues.items())
            if not active:
                errors.append("No reviewed source claims")
    elif stage == "graph":
        graph, _ = project_graph(feed, include_evidence=False)
        details["counts"] = graph["counts"]
        errors.extend(f"{claim}: {reason}" for claim, reason in graph["source_claim_issues"].items())
    elif stage == "reader":
        try:
            review_needed = {}
            posts = {row["id"] for row in reader_posts(feed, review_needed=review_needed)}
            details["posts"] = len(posts)
            details["dependent_posts_needing_review"] = review_needed
            errors.extend(f"Approved post {revision} needs review: {reason}"
                          for revision, reason in review_needed.items())
            errors.extend(f"Expected approved post is unavailable: {revision}" for revision in expected_posts
                          if revision not in posts)
        except (ValueError, OSError) as exc:
            errors.append(str(exc))
    else:
        raise ValueError("Unknown readiness stage")
    return {"stage": stage, "ready": not errors, "errors": errors, **details}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    bibliography = commands.add_parser("bibliography-candidates")
    bibliography.add_argument("--book-manifest", required=True, type=Path)
    bibliography.add_argument("--chapter-manifest", action="append", required=True, type=Path)
    bibliography.add_argument("--bibliography", required=True, type=Path)
    bibliography.add_argument("--out", required=True, type=Path)
    check = commands.add_parser("check")
    check.add_argument("--book-manifest", required=True, type=Path)
    check.add_argument("--ledger", required=True, type=Path)
    check.add_argument("--chapter", required=True, type=int)
    check.add_argument("--config", required=True, type=Path)
    projection = commands.add_parser("check-projection", help="Check source, graph or reader readiness independently")
    projection.add_argument("--config", required=True, type=Path)
    projection.add_argument("--stage", choices=["source", "graph", "reader"], required=True)
    projection.add_argument("--expect-post", action="append", default=[])
    args = parser.parse_args()
    try:
        if args.command == "bibliography-candidates":
            result = bibliography_candidates(args.book_manifest, args.chapter_manifest, args.bibliography)
            with args.out.open("x", encoding="utf-8") as output:
                json.dump(result, output, ensure_ascii=False, indent=2)
        elif args.command == "check":
            result = chapter_readiness(args.book_manifest, args.ledger, args.chapter, args.config)
        else:
            result = projection_readiness(args.config, args.stage, args.expect_post)
    except (ValueError, OSError, KeyError, IndexError, sqlite3.Error) as exc:
        parser.exit(1, f"{exc}\n")
    print(json.dumps(result, ensure_ascii=False, indent=2))
    if args.command in {"check", "check-projection"} and not result["ready"]:
        parser.exit(1)


if __name__ == "__main__":
    main()
