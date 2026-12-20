"""Command line: ``python -m corpus {build,import-ingest,restructure,query,align,score,runs,summary,compare-extractions,time-conversion,check-dependencies,upgrade-trial,upgrade-trial-tally,map-sentences,follow-sentence,candidates,support,export-candidates,paragraphs,agent-requests,agent-answers,retrieval-build,retrieval-search,passage}``."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

from source_ingest.page_map import check_private_path

from . import build as builder
from . import crosswalk, scorer, search
from .runner import history
from .store import connect, now, summary


def _print(value):
    sys.stdout.write(json.dumps(value, ensure_ascii=False, indent=2) + "\n")


PREFILTER_CHOICES = ("off", "1")


def parser() -> argparse.ArgumentParser:
    root = argparse.ArgumentParser(prog="python -m corpus", description="Corpus store: phase 1 structure and scorer; phase 2 candidates")
    sub = root.add_subparsers(dest="command", required=True)

    run = sub.add_parser("build", help="Build or refresh the store for one PDF")
    run.add_argument("--db", type=Path, required=True)
    run.add_argument("--pdf", type=Path, required=True)
    run.add_argument("--docling-json", type=Path,
                     help="Import a saved Docling export_to_dict() JSON instead of converting")
    run.add_argument("--original-pdf-start", type=int, help="Whole-book page of this PDF's first page")
    run.add_argument("--printed-page-start", type=int, help="Printed folio of this PDF's first page")
    run.add_argument("--whole-book", action="store_true", help="The PDF is the whole book")
    run.add_argument("--zotero-library-id", type=int)
    run.add_argument("--zotero-item-key")
    run.add_argument("--source-manifest", type=Path,
                     help="Approved source_ingest manifest; page mapping follows the record for --zotero-item-key")
    run.add_argument("--book-manifest", type=Path, help="Approved parent book manifest (with --source-manifest)")
    run.add_argument("--folio-plan", type=Path, action="append", default=[],
                     help="Reviewed folio plan (with --source-manifest); repeatable")
    run.add_argument("--without-folios", action="store_true",
                     help="Build without a reviewed printed folio plan (D-066)")
    run.add_argument("--folio-dir", type=Path,
                     help="Where a missing folio plan is made and auto-reviewed "
                          "(default: folios beside the source manifest, else beside the store)")
    run.add_argument("--force", action="store_true", help="Re-run every stage even when unchanged")
    run.add_argument("--docling-trial-version",
                     help="Upgrade trial only: accept this installed Docling version instead of the pinned one")

    ingest = sub.add_parser("import-ingest",
                            help="Build from a source_ingest store's page map and saved Docling export (no PDF, no Docling)")
    ingest.add_argument("--db", type=Path, required=True)
    ingest.add_argument("--source-db", type=Path, required=True)
    ingest.add_argument("--zotero-library-id", type=int, required=True)
    ingest.add_argument("--zotero-item-key", required=True)
    ingest.add_argument("--extraction", help="Extraction ID when the document has several saved exports")
    ingest.add_argument("--attachment-key",
                        help="Zotero attachment key, when the item has several ingested documents that differ")
    ingest.add_argument("--without-folios", action="store_true",
                        help="Import pages that have no reviewed printed folio (D-066)")
    ingest.add_argument("--force", action="store_true")

    redo = sub.add_parser("restructure", help="Re-run structure, sentences and index for stored extractions")
    redo.add_argument("--db", type=Path, required=True)
    redo.add_argument("--extraction", help="One extraction ID (default: all)")
    redo.add_argument("--force", action="store_true")

    query = sub.add_parser("query", help="Ranked keyword search over sentences (FTS5, BM25)")
    query.add_argument("--db", type=Path, required=True)
    query.add_argument("text")
    query.add_argument("--limit", type=int, default=10)
    query.add_argument("--any", action="store_true", help="Match any term instead of all terms")
    query.add_argument("--prefix", action="store_true", help="Treat each term as a prefix")
    query.add_argument("--extraction")

    align = sub.add_parser("align", help="Check that candidate or legacy claim quotes resolve to sentences")
    align.add_argument("--db", type=Path, required=True)
    align.add_argument("--candidates", type=Path, required=True)
    align.add_argument("--extraction")

    score = sub.add_parser("score", help="Score candidate claims against a reference set")
    score.add_argument("--reference", type=Path, required=True)
    score.add_argument("--candidates", type=Path, required=True)
    score.add_argument("--db", type=Path, help="Corpus store holding the sentences (unless inline)")
    score.add_argument("--extraction")
    score.add_argument("--split", help="Score only reference items of this split, e.g. held_out")
    score.add_argument("--kind", help="Score only reference items of this kind, e.g. paragraph_claim")
    score.add_argument("--min-claim-similarity", type=float, default=scorer.DEFAULT_PARAMS["min_claim_similarity"])
    score.add_argument("--record", action="store_true", help="Record the result as a run in --db")
    score.add_argument("--metrics-only", action="store_true")

    runs = sub.add_parser("runs", help="List recorded stage runs")
    runs.add_argument("--db", type=Path, required=True)
    runs.add_argument("--subject")

    cmp = sub.add_parser("compare-extractions", help="Upgrade trial: structure metrics for two extractions of one PDF")
    cmp.add_argument("--db-a", type=Path, required=True)
    cmp.add_argument("--db-b", type=Path, required=True)
    cmp.add_argument("--extraction-a")
    cmp.add_argument("--extraction-b")
    cmp.add_argument("--details", type=Path, help="Private file for sentences found in one extraction only")

    timing = sub.add_parser("time-conversion", help="Upgrade trial: time repeated guarded conversions; stores nothing")
    timing.add_argument("--pdf", type=Path, required=True)
    timing.add_argument("--runs", type=int, default=3)
    timing.add_argument("--docling-trial-version")

    deps = sub.add_parser("check-dependencies",
                          help="Compare installed Docling dependencies with constraints-docling.txt")
    deps.add_argument("--constraints", type=Path, help="Constraints file (default: the repository's)")
    deps.add_argument("--write", type=Path,
                      help="Also write the installed closure as a new constraints file (never overwrites)")

    trial = sub.add_parser("upgrade-trial", help="Run a Docling upgrade trial (see DOCLING_UPGRADE_RUNBOOK.md)")
    trial.add_argument("--sources", type=Path, required=True, help="Private source list (trial-sources schema)")
    trial.add_argument("--out", type=Path, required=True, help="New output folder under the Git-ignored data/")
    trial.add_argument("--candidate-python", required=True, help="Python of the candidate venv")
    trial.add_argument("--candidate-version", required=True, help="Docling version installed in that venv")
    trial.add_argument("--pinned-python", help="Python with the pinned Docling (default: this one)")
    trial.add_argument("--runs", type=int, default=2, help="Timed conversions per source and arm")
    trial.add_argument("--sample", type=int, default=20, help="Differences sampled for the manual check")
    trial.add_argument("--seed", type=int, default=20261129)
    trial.add_argument("--skip-timing", action="store_true")

    marks = sub.add_parser("upgrade-trial-tally", help="Count the decisions in a filled-in manual-check file")
    marks.add_argument("--manual-check", type=Path, required=True)

    mapping = sub.add_parser("map-sentences", help="Map sentences of an earlier extraction to a newer one")
    mapping.add_argument("--db", type=Path, required=True, help="Store holding the newer extraction; the map is written here")
    mapping.add_argument("--from-db", type=Path, help="Store holding the earlier extraction (read only; default --db)")
    mapping.add_argument("--from-extraction", help="Earlier extraction (default: pair by document)")
    mapping.add_argument("--to-extraction", help="Newer extraction (default: pair by document)")
    mapping.add_argument("--force", action="store_true")

    follow = sub.add_parser("follow-sentence", help="Where a sentence of an earlier extraction went")
    follow.add_argument("--db", type=Path, required=True)
    follow.add_argument("--sentence-id", required=True)
    follow.add_argument("--to-extraction", required=True)

    draft = sub.add_parser("candidates", help="Phase 2: span-first claim candidates through a local model")
    draft.add_argument("--db", type=Path, required=True)
    draft.add_argument("--extraction", help="Extraction ID (or give --nodes as {extraction: [node IDs]})")
    drafter = draft.add_mutually_exclusive_group(required=True)
    drafter.add_argument("--model", help="Local Ollama model name, e.g. qwen3:14b")
    drafter.add_argument("--agent", help="Agent model ID whose answers were imported, e.g. claude-code:claude-opus-5-5")
    draft.add_argument("--ollama-host", default="http://127.0.0.1:11434", help="Loopback only")
    draft.add_argument("--nodes", type=Path,
                       help="JSON list of paragraph node IDs, or {extraction ID: [node IDs]} (default: every paragraph)")
    draft.add_argument("--think", choices=("off", "on", "default"), default="off")
    draft.add_argument("--num-ctx", type=int, default=8192)
    draft.add_argument("--prefilter", choices=PREFILTER_CHOICES, default="off",
                       help="Skip reference entries, instructions and other non-claim units first (proposal W1)")
    draft.add_argument("--force", action="store_true")

    check = sub.add_parser("support", help="Phase 2: independent support scores for a candidates run")
    check.add_argument("--db", type=Path, required=True)
    check.add_argument("--candidates-run", required=True, action="append", help="Repeatable")
    check.add_argument("--checker", default="minicheck", choices=("minicheck",))
    check.add_argument("--device", help="cpu or cuda (default: cuda when available)")
    check.add_argument("--force", action="store_true")

    out = sub.add_parser("export-candidates",
                         help="Write a candidates run in the paideia.corpus.candidates/1 schema, in queue order")
    out.add_argument("--db", type=Path, required=True)
    out.add_argument("--candidates-run", required=True, action="append", help="Repeatable; runs are concatenated")
    out.add_argument("--support-run", action="append", default=[],
                     help="Repeatable; required for a candidates run that several checkers scored")
    out.add_argument("--out", type=Path, required=True)

    asks = sub.add_parser("agent-requests", help="Phase 2 (D-035): export the next unanswered request per paragraph")
    asks.add_argument("--db", type=Path, required=True)
    asks.add_argument("--agent", required=True, help="Agent model ID, e.g. claude-code:claude-opus-5-5")
    asks.add_argument("--extraction")
    asks.add_argument("--nodes", type=Path, help="As for candidates")
    asks.add_argument("--prefilter", choices=PREFILTER_CHOICES, default="off", help="As for candidates")
    asks.add_argument("--out", type=Path, required=True, help="New file under the Git-ignored data/")

    answers = sub.add_parser("agent-answers", help="Phase 2 (D-035): import schema-checked agent answers")
    answers.add_argument("--db", type=Path, required=True)
    answers.add_argument("--requests", type=Path, required=True)
    answers.add_argument("--answers", type=Path, required=True)

    units = sub.add_parser("paragraphs", help="Count, or list the IDs of, the paragraph units of an extraction")
    units.add_argument("--db", type=Path, required=True)
    units.add_argument("--extraction", required=True)
    units.add_argument("--ids", action="store_true")
    units.add_argument("--prefilter", choices=PREFILTER_CHOICES, default="off",
                       help="Also count (or, with --ids, list) the units the pre-filter would skip, by reason")

    rbuild = sub.add_parser("retrieval-build", help="D-061: import manifest sources from an ingest store, then zones and search units")
    rbuild.add_argument("--db", type=Path, required=True)
    rbuild.add_argument("--source-db", type=Path, required=True)
    rbuild.add_argument("--manifest", type=Path, action="append", required=True)
    rbuild.add_argument("--batch", required=True, help="Name recorded with each source, usable as a search filter")
    rbuild.add_argument("--glyph-remap", type=Path, help="Reviewed symbol-font remap file (corpus.ipa_remap)")
    rbuild.add_argument("--force", action="store_true")
    rsearch = sub.add_parser("retrieval-search", help="D-061: BM25 over chunks and table rows, with filters")
    rsearch.add_argument("text")
    rsearch.add_argument("--db", type=Path, required=True)
    rsearch.add_argument("--limit", type=int, default=10)
    rsearch.add_argument("--per-source", type=int, default=0, help="At most this many results from one source (default 0: no cap; Q-INT showed a cap of 3 lowers nDCG)")
    rsearch.add_argument("--zone", action="append", help="Zones to search (default: front, body, appendix)")
    rsearch.add_argument("--kind", action="append", choices=["chunk", "table_row"])
    rsearch.add_argument("--batch")
    rsearch.add_argument("--year-from", type=int)
    rsearch.add_argument("--year-to", type=int)
    rsearch.add_argument("--lang", choices=["en", "pt", "mixed", "und"])
    rpass = sub.add_parser("passage", help="D-061: a search unit's verbatim text, locators and page labels")
    rpass.add_argument("unit_id")
    rpass.add_argument("--db", type=Path, required=True)
    info = sub.add_parser("summary", help="Row counts per table")
    info.add_argument("--db", type=Path, required=True)
    return root


def _existing(path: Path) -> Path:
    if not path.is_file():
        raise SystemExit("No corpus store at the given --db path")
    return path


def _with_sentences(db) -> dict[str, list[str]]:
    found = {}
    for document_id, extraction_id in db.execute(
            """SELECT DISTINCT e.document_id, e.extraction_id FROM extractions e
               JOIN sentences s USING(extraction_id) ORDER BY e.document_id, e.extraction_id"""):
        found.setdefault(document_id, []).append(extraction_id)
    return found


def _map_sentences(db, args) -> list[dict]:
    import sqlite3

    source = sqlite3.connect(f"file:{_existing(args.from_db).resolve().as_posix()}?mode=ro", uri=True)         if args.from_db else None
    try:
        if args.from_extraction or args.to_extraction:
            if not (args.from_extraction and args.to_extraction):
                raise SystemExit("Give both --from-extraction and --to-extraction, or neither")
            pairs = [(args.from_extraction, args.to_extraction)]
        else:
            if source is None:
                raise SystemExit("Pairing by document needs --from-db; within one store, name both extractions")
            old, new = _with_sentences(source), _with_sentences(db)
            shared = sorted(set(old) & set(new))
            if any(len(old[d]) != 1 or len(new[d]) != 1 for d in shared):
                raise SystemExit("A document has several extractions; name both extractions")
            pairs = [(old[d][0], new[d][0]) for d in shared]
        results = []
        for from_id, to_id in pairs:
            result = crosswalk.build_map(db, from_id, to_id, from_db=source, force=args.force)
            results.append({key: result[key] for key in ("from_extraction_id", "to_extraction_id", "status", "run_id")}
                           | result["summary"])
        return results
    finally:
        if source is not None:
            source.close()


def _jobs(args) -> list[tuple[str, list | None]]:
    nodes = json.loads(args.nodes.read_text(encoding="utf-8")) if args.nodes else None
    if isinstance(nodes, dict):
        return list(nodes.items())
    if args.extraction:
        return [(args.extraction, nodes)]
    raise SystemExit("Give --extraction, or --nodes as {extraction ID: [node IDs]}")


def main(argv=None):
    args = parser().parse_args(argv)
    if args.command == "build":
        if not args.without_folios:
            check_private_path(args.folio_dir or builder.auto_folio_dir(args.db, args.source_manifest))
        _print(builder.build(args.db, args.pdf, docling_json=args.docling_json,
                             original_pdf_start=args.original_pdf_start, printed_page_start=args.printed_page_start,
                             is_whole_book=args.whole_book, zotero_library_id=args.zotero_library_id,
                             zotero_item_key=args.zotero_item_key, source_manifest=args.source_manifest,
                             book_manifest=args.book_manifest, folio_plans=args.folio_plan, force=args.force,
                             docling_trial_version=args.docling_trial_version,
                             without_folios=args.without_folios, folio_dir=args.folio_dir))
        return
    if args.command == "check-dependencies":
        from . import convert
        installed = convert.dependency_versions()
        if args.write:
            try:
                convert.write_constraints(args.write, installed, captured=now()[:10])
            except FileExistsError:
                raise SystemExit("The --write file already exists; choose a new path")
        drift = convert.dependency_drift(installed, convert.pinned_dependencies(args.constraints or convert.CONSTRAINTS))
        _print({"installed": len(installed), "docling": installed.get("docling"), "matches": not drift,
                "drift": {name: {"installed": found, "pinned": pinned} for name, (found, pinned) in drift.items()},
                **({"written": str(args.write)} if args.write else {})})
        if drift and not args.write:
            raise SystemExit(1)
        return
    if args.command == "upgrade-trial":
        from . import trial as upgrade
        report = upgrade.run(args.sources, args.out, candidate_python=args.candidate_python,
                             candidate_version=args.candidate_version, pinned_python=args.pinned_python,
                             runs=args.runs, sample=args.sample, seed=args.seed, skip_timing=args.skip_timing,
                             log=lambda line: print(line, file=sys.stderr))
        _print({"report": str(args.out / "report.json"), "totals": report["totals"],
                "manual_check": report["manual_check"]})
        return
    if args.command == "upgrade-trial-tally":
        from . import trial as upgrade
        _print(upgrade.tally(args.manual_check))
        return
    if args.command == "time-conversion":
        from .convert import time_conversions
        _print(time_conversions(args.pdf, runs=args.runs, trial_version=args.docling_trial_version))
        return
    if args.command == "compare-extractions":
        from .compare import compare
        first, second = connect(_existing(args.db_a)), connect(_existing(args.db_b))
        try:
            _print(compare(first, second, extraction_a=args.extraction_a, extraction_b=args.extraction_b,
                           details=args.details))
        finally:
            first.close()
            second.close()
        return
    if args.command == "import-ingest":
        if not args.source_db.is_file():
            raise SystemExit("No ingest store at the given --source-db path")
        _print(builder.build_from_ingest(args.db, args.source_db, zotero_library_id=args.zotero_library_id,
                                         zotero_item_key=args.zotero_item_key, extraction_id=args.extraction,
                                         force=args.force, without_folios=args.without_folios,
                                         attachment_key=args.attachment_key))
        return
    if args.command == "retrieval-build":
        from . import retrieval
        if not args.source_db.is_file():
            raise SystemExit("No ingest store at the given --source-db path")
        _print(retrieval.build(args.db, args.source_db, args.manifest, batch=args.batch,
                               remap_path=args.glyph_remap, force=args.force))
        return
    if args.command in ("retrieval-search", "passage"):
        from . import retrieval
        import sqlite3
        db = sqlite3.connect(f"file:{_existing(args.db).resolve().as_posix()}?mode=ro", uri=True)
        db.row_factory = sqlite3.Row
        try:
            if args.command == "passage":
                _print(retrieval.passage(db, args.unit_id))
            else:
                ranked = retrieval.bm25(db, args.text, zones=tuple(args.zone or retrieval.DEFAULT_ZONES),
                                        kinds=tuple(args.kind or ("chunk", "table_row")), batch=args.batch,
                                        year_from=args.year_from, year_to=args.year_to, lang=args.lang)
                hits = retrieval.diversify(ranked, args.limit, args.per_source)
                _print([{**hit, "text": db.execute("SELECT text FROM units WHERE unit_id=?",
                                                   (hit["unit_id"],)).fetchone()[0][:300]} for hit in hits])
        finally:
            db.close()
        return
    if args.command == "score":
        db = connect(_existing(args.db)) if args.db else None
        try:
            result = scorer.run_score(args.reference, args.candidates, db=db, extraction_id=args.extraction,
                                      split=args.split, record=args.record, kind=args.kind,
                                      params={"min_claim_similarity": args.min_claim_similarity})
        finally:
            if db is not None:
                db.close()
        if args.metrics_only:
            result = {key: result[key] for key in ("reference_sha256", "candidates_sha256", "sentences_sha256",
                                                   "split", "kind", "metrics", "run") if key in result}
        _print(result)
        return
    db = connect(_existing(args.db))
    try:
        if args.command == "restructure":
            ids = [args.extraction] if args.extraction else [
                row[0] for row in db.execute("SELECT extraction_id FROM extractions ORDER BY created_at")]
            _print([{"extraction_id": extraction_id,
                     "stages": [{key: result[key] for key in ("stage", "status", "run_id")} | result["summary"]
                                for result in builder.structure_stages(db, extraction_id, force=args.force)]}
                    for extraction_id in ids])
        elif args.command == "query":
            _print(search.search(db, args.text, limit=args.limit, mode="any" if args.any else "all",
                                 prefix=args.prefix, extraction_id=args.extraction))
        elif args.command == "align":
            index = scorer.SentenceIndex.from_store(db, args.extraction)
            candidates = scorer.load_candidates(args.candidates)["candidates"]
            report = []
            for candidate in candidates:
                found, details = scorer.align_spans(index, candidate.get("spans"))
                report.append({"id": candidate.get("id"), "sentences": found,
                               "aligned": bool(details) and all(detail["sentences"] for detail in details),
                               "modes": [detail["mode"] for detail in details]})
            _print({"candidates": len(report), "aligned": sum(row["aligned"] for row in report), "rows": report})
        elif args.command == "runs":
            _print([{key: row[key] for key in ("run_id", "stage", "subject", "status", "input_hash", "method_hash",
                                               "started_at", "duration_ms", "output_hash", "summary_json")}
                    for row in history(db, args.subject)])
        elif args.command == "map-sentences":
            _print(_map_sentences(db, args))
        elif args.command == "follow-sentence":
            _print(crosswalk.follow(db, args.sentence_id, args.to_extraction))
        elif args.command == "summary":
            _print(summary(db))
        elif args.command in ("agent-requests", "agent-answers"):
            from . import agent
            if args.command == "agent-answers":
                _print(agent.import_answers(db, args.requests, args.answers))
                return
            model = agent.AgentModel(args.agent)
            batches = [agent.pending_requests(db, model, extraction_id, node_ids, {"prefilter": args.prefilter})
                       for extraction_id, node_ids in _jobs(args)]
            try:
                written = agent.write_requests(args.out, model, batches)
            except FileExistsError:
                raise SystemExit("The --out file already exists; choose a new path")
            _print({"paragraphs": sum(b["paragraphs"] for b in batches),
                    "complete": sum(b["complete"] for b in batches),
                    "skipped": sum(b["skipped"] for b in batches), **written})
        elif args.command == "candidates":
            from . import candidates
            params = {"prefilter": args.prefilter}
            if args.agent:
                from . import agent
                model = agent.AgentModel(args.agent)
                waiting = sum(len(agent.pending_requests(db, model, extraction_id, node_ids, params)["requests"])
                              for extraction_id, node_ids in _jobs(args))
                if waiting:
                    raise SystemExit(f"{waiting} agent request(s) are unanswered; run agent-requests first")
            else:
                from .models import OllamaModel
                think = {"off": False, "on": True, "default": None}[args.think]
                model = OllamaModel(args.model, host=args.ollama_host, think=think, options={"num_ctx": args.num_ctx})
            jobs = _jobs(args)
            out = []
            for extraction_id, node_ids in jobs:
                result = candidates.run(db, model, extraction_id, node_ids, params, force=args.force)
                out.append({key: result[key] for key in ("stage", "status", "run_id")}
                           | {"extraction_id": extraction_id, "model_id": model.model_id} | result["summary"])
                print(f"{extraction_id[:12]} {result['status']} {result['summary'].get('aligned')}", file=sys.stderr)
            _print(out)
        elif args.command == "support":
            from . import support
            checker = support.MiniCheck(device=args.device)
            out = []
            for run_id in args.candidates_run:
                result = support.run(db, checker, run_id, force=args.force)
                out.append({key: result[key] for key in ("stage", "status", "run_id")}
                           | {"candidates_run": run_id, "model_id": checker.model_id} | result["summary"])
            _print(out)
        elif args.command == "export-candidates":
            from . import candidates
            if args.out.exists():
                raise SystemExit("The --out file already exists; choose a new path")
            try:
                data = candidates.export_many(db, args.candidates_run, args.support_run)
            except (LookupError, ValueError) as error:
                raise SystemExit(str(error))
            args.out.parent.mkdir(parents=True, exist_ok=True)
            args.out.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
            _print({"written": len(data["candidates"]), "model_id": data["model_id"]})
        elif args.command == "paragraphs":
            from . import candidates
            found = candidates.paragraph_units(db, args.extraction)
            if args.prefilter == "off":
                _print([unit["node_id"] for unit in found] if args.ids else
                       {"paragraphs": len(found), "sentences": sum(len(unit["sentences"]) for unit in found)})
                return
            from . import prefilter
            reasons = prefilter.classify(found)
            if args.ids:
                _print([{"node_id": unit["node_id"], "skip_reason": reasons.get(unit["node_id"])} for unit in found])
                return
            counts: dict[str, int] = {}
            for reason in reasons.values():
                counts[reason] = counts.get(reason, 0) + 1
            _print({"paragraphs": len(found), "sentences": sum(len(unit["sentences"]) for unit in found),
                    "skipped": len(reasons), "skip_reasons": dict(sorted(counts.items()))})
    finally:
        db.close()
