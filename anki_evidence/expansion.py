"""Find source passages and attach checked evidence to rehearsed Anki additions."""

import argparse
from contextlib import closing
import json
from pathlib import Path

from .edit_workflow import load, state, verify
from .workbench import file_sha256, read_only


def discover(source_db, terms, items=(), limit=30):
    """Return literal passage matches with extraction and original page coordinates."""
    keywords = {term.strip().casefold() for term in terms if term.strip()}
    if not keywords or limit < 1:
        raise ValueError("Provide search terms and a positive limit")
    items = set(items)
    matches = []
    with closing(read_only(source_db)) as db:
        rows = db.execute("""
            SELECT s.zotero_item_key,s.title,d.document_id,x.extraction_id,e.element_id,e.local_page,e.content
            FROM sources s JOIN source_documents d USING(source_id) JOIN extractions x USING(document_id)
            JOIN elements e USING(extraction_id)
            WHERE x.status='complete' AND e.kind='text' AND e.local_page>0
        """)
        for item, title, document, extraction, element, page, content in rows:
            if items and item not in items:
                continue
            text = " ".join((content or "").split())
            folded = text.casefold()
            hits = sorted(term for term in keywords if term in folded)
            if hits:
                matches.append(dict(item=item, title=title, document=document, extraction=extraction,
                                    element=element, page=page, matches=hits, text=text))
    matches.sort(key=lambda row: (-len(row["matches"]), row["title"], row["page"], row["element"]))
    return matches[:limit]


def stage_reviewed_additions(run, queue, reviewed, reviewer):
    """Use original-page attestations for an additions-only rehearsal in an isolated review store."""
    record = load(run / "rehearsal.json")
    before, copy = run / "before.anki2", run / "rehearsal.anki2"
    if (file_sha256(before) != record["snapshot_sha256"] or file_sha256(copy) != record["rehearsal_copy_sha256"]
            or any(edit["action"] != "add" for edit in record["plan"]["edits"])):
        raise ValueError("Expected an intact additions-only rehearsal")
    revisions = verify(state(before), state(copy), record["plan"])
    exact = [text for revision in revisions for text in revision["revised_claims"]]
    if len(set(exact)) != len(exact) or set(exact) != reviewed.keys():
        raise ValueError("Each rehearsed claim needs one exact page review")
    for text, review in reviewed.items():
        if not review["rationale"].strip() or not review["evidence"]:
            raise ValueError(f"Missing original-page review for {text}")
    store = queue.store
    ids = store.enqueue_revisions(record["plan"]["deck_name"], revisions)
    claim_ids = dict(zip(exact, ids, strict=True))
    for text, cid in claim_ids.items():
        review = reviewed[text]
        for ref in review["evidence"]:
            candidates = store.search(queue.source_db, cid, [ref["term"]], 100, item_key=ref["item"])
            matches = [hit for hit in candidates if (hit["document_id"], hit["extraction_id"],
                       hit["element_id"], hit["local_page"]) == (ref["document"], ref["extraction"],
                       ref["element"], ref["page"])]
            if len(matches) != 1:
                raise ValueError("The reviewed extraction locator could not be resolved")
            candidate = matches[0]["candidate_id"]
            pdf, page, *_ = queue.original(cid, candidate)
            store.review(queue.source_db, cid, candidate, pdf, "supports", ref["note"], reviewer, checked_page=page)
        store.decide(queue.source_db, cid, "supported", review["rationale"], reviewer)
    return revisions, claim_ids


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-db", type=Path, required=True)
    parser.add_argument("--term", action="append", required=True)
    parser.add_argument("--item", action="append", default=[])
    parser.add_argument("--limit", type=int, default=30)
    args = parser.parse_args()
    print(json.dumps(discover(args.source_db, args.term, args.item, args.limit), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
