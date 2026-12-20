"""Benchmark harness for D-061/D-062: run systems over a frozen query set, pool, score.

Usage (all files under Git-ignored ``data/``)::

    python -m corpus.retrieval_bench run   --db STORE --queries Q.json --out runs.json [--rerank]
    python -m corpus.retrieval_bench pool  --runs runs.json --db STORE --out packets/ [--depth 10]
    python -m corpus.retrieval_bench score --runs runs.json --qrels qrels.json --queries Q.json

``runs.json`` maps system -> query id -> ranked unit IDs (top 10 after diversification).
Judging packets hold the passages to grade; qrels are {query_id: {unit_id: grade}}.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sqlite3
import time

from . import retrieval, retrieval_eval


def _open(path):
    db = sqlite3.connect(f"file:{Path(path).resolve().as_posix()}?mode=ro", uri=True)
    db.row_factory = sqlite3.Row
    return db


def run_systems(db_path, queries, *, models=("qwen3-0.6b", "bge-m3"), rerank=False, per_source=3) -> dict:
    from . import embeddings as E

    db = _open(db_path)
    allowed = E.allowed_units(db)
    sources = E.source_of(db)
    runs, timing = {}, {}
    # Lexical baselines: all zones without diversification (as before R0), then zoned and diversified.
    for item in queries:
        raw = [r["unit_id"] for r in retrieval.bm25(db, item["query"], zones=None, limit=10)]
        runs.setdefault("bm25_raw", {})[item["id"]] = raw
    reranker = E.Reranker() if rerank else None
    for name in models:
        encoder = E.Encoder(name)
        index = E.DenseIndex(db, encoder.key)
        for item in queries:
            start = time.perf_counter()
            stages = E.hybrid(db, item["query"], encoder=encoder, index=index,
                              reranker=reranker if name == models[0] else None,
                              allowed=allowed, sources=sources, per_source=per_source)
            timing.setdefault(name, []).append(time.perf_counter() - start)
            runs.setdefault("bm25_zoned", {})[item["id"]] = stages["bm25"]
            runs.setdefault(f"dense_{name}", {})[item["id"]] = stages["dense"]
            runs.setdefault(f"hybrid_{name}", {})[item["id"]] = stages["hybrid"]
            if "rerank" in stages:
                runs.setdefault(f"rerank_{name}", {})[item["id"]] = stages["rerank"]
        del encoder
    db.close()
    return {"runs": runs, "seconds_per_query": {k: round(sum(v) / len(v), 3) for k, v in timing.items()}}


def pool(runs: dict, db_path, out_dir: Path, depth: int = 10, queries=None) -> dict:
    """Write one judging packet per query: the union of every system's top ``depth``, in random order."""
    import random

    db = _open(db_path)
    out_dir.mkdir(parents=True, exist_ok=True)
    text = {item["id"]: item for item in queries or []}
    counts = {}
    for qid in sorted({q for system in runs.values() for q in system}):
        units = sorted({u for system in runs.values() for u in system.get(qid, [])[:depth]})
        random.Random(qid).shuffle(units)
        passages = []
        for unit_id in units:
            row = db.execute("""SELECT u.kind, u.zone, u.heading_path, u.search_text, m.zotero_item_key
                                FROM units u JOIN extractions e USING(extraction_id)
                                LEFT JOIN source_meta m ON m.document_id = e.document_id
                                WHERE u.unit_id=?""", (unit_id,)).fetchone()
            passages.append({"unit_id": unit_id, "kind": row["kind"], "source": row["zotero_item_key"],
                             "heading_path": json.loads(row["heading_path"]), "text": row["search_text"]})
        packet = {"query_id": qid, **({k: text[qid][k] for k in ("query", "type")} if qid in text else {}),
                  "passages": passages}
        (out_dir / f"{qid}.json").write_text(json.dumps(packet, ensure_ascii=False, indent=1), encoding="utf-8")
        counts[qid] = len(units)
    db.close()
    return {"queries": len(counts), "passages": sum(counts.values())}


def score(runs: dict, qrels: dict, queries) -> dict:
    split = {item["id"]: item["split"] for item in queries}
    report = {}
    for part in ("tuning", "held_out"):
        judged = {q: g for q, g in qrels.items() if split.get(q) == part}
        per = {name: retrieval_eval.per_query(system, judged) for name, system in runs.items()}
        report[part] = {"summary": {name: retrieval_eval.summarize(scores) for name, scores in per.items()}}
        if "bm25_zoned" in per:
            report[part]["vs_bm25_zoned"] = {name: retrieval_eval.paired_bootstrap(per["bm25_zoned"], scores)
                                             for name, scores in per.items() if name != "bm25_zoned"}
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    run = sub.add_parser("run")
    run.add_argument("--db", type=Path, required=True)
    run.add_argument("--queries", type=Path, required=True)
    run.add_argument("--out", type=Path, required=True)
    run.add_argument("--rerank", action="store_true")
    pooled = sub.add_parser("pool")
    pooled.add_argument("--runs", type=Path, required=True)
    pooled.add_argument("--db", type=Path, required=True)
    pooled.add_argument("--queries", type=Path)
    pooled.add_argument("--out", type=Path, required=True)
    pooled.add_argument("--depth", type=int, default=10)
    scored = sub.add_parser("score")
    scored.add_argument("--runs", type=Path, required=True)
    scored.add_argument("--qrels", type=Path, required=True)
    scored.add_argument("--queries", type=Path, required=True)
    args = parser.parse_args(argv)
    load = lambda path: json.loads(path.read_text(encoding="utf-8"))
    if args.command == "run":
        result = run_systems(args.db, load(args.queries)["items"], rerank=args.rerank)
        args.out.write_text(json.dumps(result, indent=1), encoding="utf-8")
        print(json.dumps({"systems": sorted(result["runs"]), "seconds_per_query": result["seconds_per_query"]}))
    elif args.command == "pool":
        queries = load(args.queries)["items"] if args.queries else None
        print(json.dumps(pool(load(args.runs)["runs"], args.db, args.out, args.depth, queries)))
    else:
        print(json.dumps(score(load(args.runs)["runs"], load(args.qrels), load(args.queries)["items"]), indent=1))


if __name__ == "__main__":
    main()
