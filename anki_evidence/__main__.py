"""Commands for a local evidence review store."""

import argparse
from contextlib import closing
import json
from pathlib import Path

from .workbench import ReviewStore


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", required=True, type=Path)
    command = parser.add_subparsers(dest="command", required=True)
    inventory = command.add_parser("inventory")
    inventory.add_argument("snapshot", type=Path)
    inventory.add_argument("deck", help="Deck path using :: between levels")
    search = command.add_parser("search")
    search.add_argument("source_db", type=Path)
    search.add_argument("claim_id")
    search.add_argument("terms", nargs="+")
    search.add_argument("--item")
    claim = command.add_parser("claim")
    claim.add_argument("note_id", type=int)
    claim.add_argument("statement")
    claim.add_argument("--kind", default="paraphrase")
    decomposed = command.add_parser("decomposed")
    decomposed.add_argument("note_id", type=int)
    review = command.add_parser("review")
    review.add_argument("source_db", type=Path)
    review.add_argument("claim_id")
    review.add_argument("candidate_id")
    review.add_argument("pdf", type=Path)
    review.add_argument("checked_page", type=int, help="Original PDF page you checked")
    review.add_argument("stance", choices=["supports", "qualifies", "contradicts", "irrelevant"])
    review.add_argument("rationale")
    review.add_argument("reviewer")
    decide = command.add_parser("decide")
    decide.add_argument("source_db", type=Path)
    decide.add_argument("claim_id")
    decide.add_argument("status", choices=["supported", "qualified", "contradicted", "insufficient"])
    decide.add_argument("rationale")
    decide.add_argument("reviewer")
    decide.add_argument("--proposed-edit", default="")
    draft = command.add_parser("draft")
    draft.add_argument("source_db", type=Path)
    draft.add_argument("output", type=Path)
    draft.add_argument("title")
    draft.add_argument("objective")
    draft.add_argument("claim_ids", nargs="+")
    report = command.add_parser("report")
    report.add_argument("source_db", type=Path)
    report.add_argument("output", type=Path)
    command.add_parser("summary")
    args = parser.parse_args()
    store = ReviewStore(args.db)
    if args.command == "inventory":
        result = store.inventory(args.snapshot, args.deck.replace("::", "\x1f"))
    elif args.command == "search":
        result = store.search(args.source_db, args.claim_id, args.terms, item_key=args.item)
    elif args.command == "claim":
        result = {"claim_id": store.add_claim(args.note_id, args.statement, args.kind)}
    elif args.command == "decomposed":
        store.mark_decomposed(args.note_id)
        result = store.summary()
    elif args.command == "review":
        result = {"review_id": store.review(args.source_db, args.claim_id, args.candidate_id,
                   args.pdf, args.stance, args.rationale, args.reviewer, checked_page=args.checked_page)}
    elif args.command == "decide":
        result = {"disposition_id": store.decide(args.source_db, args.claim_id, args.status,
                   args.rationale, args.reviewer, args.proposed_edit)}
    elif args.command == "draft":
        args.output.write_text(store.draft(args.source_db, args.title, args.objective, args.claim_ids),
                               encoding="utf-8")
        result = {"draft": str(args.output)}
    elif args.command == "report":
        lines = ["# Frameworks evidence review", "", "Private working report. PDF pages are local PDF coordinates."]
        with closing(store.connect()) as db:
            for index, (note, question, fingerprint) in enumerate(db.execute(
                "SELECT note_id,question,fingerprint FROM cards ORDER BY note_id"
            ), 1):
                lines.extend(["", f"## {index}. {question}", f"Anki note ID · {note}"])
                for claim, statement, kind, status in db.execute(
                    "SELECT claim_id,statement,kind,status FROM claims WHERE note_id=? AND card_fingerprint=? ORDER BY rowid",
                    (note, fingerprint),
                ):
                    evidence = store.current_evidence(args.source_db, db, claim)
                    status = store.effective_status(args.source_db, db, claim, status)
                    lines.append(f"- **{status}** · {statement} ({kind}, claim ID `{claim}`)")
                    for stance, key, page, *_ in evidence:
                        lines.append(f"  - {stance} · Zotero {key}, local PDF p. {page}")
                    decision = db.execute(
                        "SELECT rationale,proposed_edit FROM dispositions WHERE claim_id=? ORDER BY rowid DESC LIMIT 1",
                        (claim,),
                    ).fetchone()
                    if decision and status not in {"stale", "contested"}:
                        lines.append(f"  - {decision[0]}")
                        if decision[1]:
                            lines.append(f"  - Proposed wording · {decision[1]}")
        args.output.write_text("\n".join(lines) + "\n", encoding="utf-8")
        result = store.summary()
    else:
        result = store.summary()
    print(json.dumps(result, ensure_ascii=True, indent=2))


if __name__ == "__main__":
    main()
