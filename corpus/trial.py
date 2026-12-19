"""Docling upgrade trial: build both arms, compare them, and prepare the manual check.

``run`` repeats the measurements of ``DOCLING_UPGRADE_TRIAL_REPORT_2026-11-29.md``
for any candidate version (runbook: ``DOCLING_UPGRADE_RUNBOOK.md``). It calls
each arm's own Python with ``python -m corpus`` so the two Docling versions
never share a process, then analyses the stores in this process.

Two kinds of output are kept apart:

- ``report.json`` holds aggregate counts, labels, hashes, versions and timings
  only. It carries no source text and is safe to summarize in shared documents.
- ``private/`` holds the differing sentences and the manual-check sample. It
  contains source text, so the output folder must be under the Git-ignored
  ``data/`` directory.

Nothing here converts or changes an existing store: each arm writes new stores
inside the output folder, and a finished trial is never overwritten.
"""

from __future__ import annotations

from collections import Counter
import difflib
import json
from pathlib import Path
import random
import re
import subprocess
import sys

from . import compare as comparison
from . import scorer
from .store import connect, hash_value, now

SCHEMA = "paideia.corpus.upgrade-trial/1"
SOURCES_SCHEMA = "paideia.corpus.trial-sources/1"
DECISIONS = ("candidate", "pinned", "both", "neither")
QUOTE_PAIRS = str.maketrans({"“": '"', "”": '"', "‘": "'", "’": "'"})


# ---------------------------------------------------------------- sources
def load_sources(path) -> list[dict]:
    """Read the private source list; every path in it is resolved relative to the list's folder."""
    path = Path(path)
    data = json.loads(path.read_text(encoding="utf-8"))
    if data.get("schema") != SOURCES_SCHEMA:
        raise ValueError(f"The source list must declare schema {SOURCES_SCHEMA}")
    sources, labels = data.get("sources") or [], set()
    for source in sources:
        label = source.get("label", "")
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,32}", label) or label in labels:
            raise ValueError(f"Each source needs a unique short label (letters, digits, - or _): {label!r}")
        labels.add(label)
        if not source.get("pdf"):
            raise ValueError(f"Source {label} needs a pdf")
    if not sources:
        raise ValueError("The source list is empty")

    def resolve(value):
        return str((path.parent / value).resolve()) if value else value

    for source in sources:
        for key in ("pdf", "docling_json", "source_manifest", "book_manifest", "quotes"):
            if source.get(key):
                source[key] = resolve(source[key])
        source["folio_plans"] = [resolve(plan) for plan in source.get("folio_plans") or []]
    return sources


def build_arguments(source: dict, db: Path, trial_version: str | None) -> list[str]:
    args = ["build", "--db", str(db), "--pdf", source["pdf"]]
    for key, flag in (("docling_json", "--docling-json"), ("source_manifest", "--source-manifest"),
                      ("book_manifest", "--book-manifest"), ("zotero_library_id", "--zotero-library-id"),
                      ("zotero_item_key", "--zotero-item-key"), ("original_pdf_start", "--original-pdf-start"),
                      ("printed_page_start", "--printed-page-start")):
        if source.get(key) not in (None, ""):
            args += [flag, str(source[key])]
    for plan in source.get("folio_plans") or []:
        args += ["--folio-plan", plan]
    if not source.get("folio_plans"):
        args.append("--without-folios")  # trial stores compare extractions; they are not cited from
    if source.get("whole_book"):
        args.append("--whole-book")
    if trial_version:
        args += ["--docling-trial-version", trial_version]
    return args


# ---------------------------------------------------------------- analysis
def typographic_key(text: str) -> str:
    return scorer.typographic(text)[0]


def _sentences(db, extraction_id):
    return db.execute("SELECT sentence_id, text, pages_json FROM sentences WHERE extraction_id=? ORDER BY ordinal",
                      (extraction_id,)).fetchall()


def page_agreement(db_a, db_b, extraction_a, extraction_b) -> dict:
    """Compare pages of sentences that match one-to-one after typographic folding."""
    def index(db, extraction_id):
        found = {}
        for row in _sentences(db, extraction_id):
            found.setdefault(typographic_key(row["text"]), []).append(tuple(json.loads(row["pages_json"])))
        return found

    a, b = index(db_a, extraction_a), index(db_b, extraction_b)
    counts = Counter()
    for key, pages_a in a.items():
        pages_b = b.get(key)
        if not pages_b or len(pages_a) != 1 or len(pages_b) != 1:
            continue
        first, second = set(pages_a[0]), set(pages_b[0])
        counts["matched"] += 1
        counts["same" if first == second else "wider_in_b" if first < second
               else "narrower_in_b" if second < first else "different"] += 1
    return {key: counts[key] for key in ("matched", "same", "wider_in_b", "narrower_in_b", "different")}


def _punctuation_spacing(text: str) -> str:
    text = re.sub(r"\s+([,.;:)\]?!])", r"\1", text)
    text = re.sub(r"([(\[])\s+", r"\1", text)
    text = re.sub(r"(\d)\s+\(", r"\1(", text)
    return re.sub(r"\s+", " ", text).strip()


def _quotes(text: str) -> str:
    return re.sub(r"[\"'‘’“”]", '"', text)


def difference_categories(only_a: list[str], only_b: list[str]) -> dict:
    """Classify sentences found only in arm A by what separates them from arm B."""
    spacing_b = {_punctuation_spacing(text) for text in only_b}
    quotes_b = {_quotes(text) for text in only_b}
    both_b = {_punctuation_spacing(_quotes(text)) for text in only_b}
    folded_b = {typographic_key(text) for text in only_b}
    counts = Counter()
    for text in only_a:
        if _punctuation_spacing(text) in spacing_b:
            counts["punctuation_spacing"] += 1
        elif _quotes(text) in quotes_b:
            counts["quote_marks"] += 1
        elif _punctuation_spacing(_quotes(text)) in both_b:
            counts["spacing_and_quotes"] += 1
        elif typographic_key(text) in folded_b:
            counts["other_whitespace"] += 1
        else:
            counts["other"] += 1
    return {key: counts[key] for key in ("punctuation_spacing", "quote_marks", "spacing_and_quotes",
                                         "other_whitespace", "other")}


def _layer(text: str) -> str:
    return re.sub(r"\s+", " ", text.translate(QUOTE_PAIRS)).strip()


def _in_layer(sentence: str | None, layer: str) -> dict:
    if not sentence:
        return {"as_written": False, "ignoring_spaces": False}
    return {"as_written": _layer(sentence) in _layer(layer),
            "ignoring_spaces": re.sub(r"\s+", "", sentence.translate(QUOTE_PAIRS))
            in re.sub(r"\s+", "", layer.translate(QUOTE_PAIRS))}


def difference_pairs(db_a, db_b, extraction_a, extraction_b, only_a: list[str], only_b: list[str]) -> list[dict]:
    """Pair each sentence found only in A with its closest counterpart in B, with pages and text-layer checks."""
    pages_of = {}
    for db, extraction_id, arm in ((db_a, extraction_a, "a"), (db_b, extraction_b, "b")):
        for row in _sentences(db, extraction_id):
            pages_of.setdefault((arm, row["text"]), json.loads(row["pages_json"]))
    document = db_a.execute("SELECT document_id FROM extractions WHERE extraction_id=?", (extraction_a,)).fetchone()[0]
    layer = {row[0]: row[1] for row in db_a.execute(
        "SELECT local_page, pdf_text FROM pages WHERE document_id=?", (document,))}
    pairs = []
    for text in only_a:
        match = difflib.get_close_matches(text, only_b, n=1, cutoff=0.6)
        counterpart = match[0] if match else None
        pages = sorted(set(pages_of.get(("a", text), [])) | set(pages_of.get(("b", counterpart), [])))
        page_text = " ".join(layer.get(page, "") for page in pages)
        pairs.append({"pages": pages, "pinned": text, "candidate": counterpart,
                      "pinned_in_text_layer": _in_layer(text, page_text),
                      "candidate_in_text_layer": _in_layer(counterpart, page_text)})
    return pairs


def manual_sample(pairs_by_source: dict[str, list[dict]], size: int, seed: int) -> list[dict]:
    """Pick ``size`` pairs: one from every source with differences, the rest at random, reproducibly."""
    generator = random.Random(seed)
    pools = {label: generator.sample(pairs, len(pairs)) for label, pairs in sorted(pairs_by_source.items()) if pairs}
    chosen = [(label, pool.pop()) for label, pool in pools.items()][:size]
    rest = [(label, pair) for label, pool in pools.items() for pair in pool]
    generator.shuffle(rest)
    chosen += rest[:max(0, size - len(chosen))]
    return [{"id": f"M{number:02d}", "source": label, **pair, "decision": None, "note": ""}
            for number, (label, pair) in enumerate(chosen, 1)]


def tally(path) -> dict:
    """Count reviewer decisions in a filled-in manual-check file."""
    rows = json.loads(Path(path).read_text(encoding="utf-8"))["sample"]
    unknown = [row["id"] for row in rows if row.get("decision") not in (None, *DECISIONS)]
    if unknown:
        raise ValueError(f"Decisions must be one of {', '.join(DECISIONS)}: {', '.join(unknown)}")
    counts = Counter(row.get("decision") or "undecided" for row in rows)
    return {"sample": len(rows), **{key: counts[key] for key in (*DECISIONS, "undecided")}}


def quote_check(db_a, db_b, extraction_a, extraction_b, candidates_path) -> dict:
    """Align existing claim quotes in both arms; compare the pages they resolve to."""
    candidates = scorer.load_candidates(candidates_path)["candidates"]
    result = {"quotes": len(candidates)}
    pages = {}
    for arm, db, extraction_id in (("pinned", db_a, extraction_a), ("candidate", db_b, extraction_b)):
        index = scorer.SentenceIndex.from_store(db, extraction_id)
        modes, located = Counter(), []
        for candidate in candidates:
            found, details = scorer.align_spans(index, candidate.get("spans"))
            modes.update(detail["mode"] for detail in details)
            found_pages = set()
            for sentence_id in found:
                found_pages |= set(json.loads(db.execute("SELECT pages_json FROM sentences WHERE sentence_id=?",
                                                         (sentence_id,)).fetchone()[0]))
            located.append(sorted(found_pages) if found and all(detail["sentences"] for detail in details) else None)
        pages[arm] = located
        result[arm] = {"aligned": sum(item is not None for item in located), "modes": dict(sorted(modes.items())),
                       "single_page": sum(item is not None and len(item) == 1 for item in located)}
    result["same_pages"] = sum(first is not None and first == second
                               for first, second in zip(pages["pinned"], pages["candidate"]))
    return result


# ---------------------------------------------------------------- orchestration
def _corpus(python: str, args: list[str], log_stem: Path) -> dict:
    completed = subprocess.run([python, "-m", "corpus", *args], capture_output=True, text=True,
                               encoding="utf-8", errors="replace", cwd=Path(__file__).resolve().parents[1])
    log_stem.with_suffix(".out").write_text(completed.stdout, encoding="utf-8")
    log_stem.with_suffix(".err").write_text(completed.stderr, encoding="utf-8")
    try:
        output = json.loads(completed.stdout) if completed.stdout.strip() else None
    except json.JSONDecodeError:
        output = None
    return {"exit": completed.returncode, "output": output}


def _metrics_subset(metrics: dict) -> dict:
    keep = ("docling_version", "pages", "nodes", "nodes_by_label", "furniture", "outside_reading_order",
            "multi_page_nodes", "headings", "heading_depths", "heading_level_basis", "sentences",
            "sentences_crossing_page", "sentences_rejoined_across_nodes", "page_basis",
            "conversion_seconds_median", "peak_memory_bytes", "network_attempts")
    return {key: metrics.get(key) for key in keep}


def run(sources_path, out_dir, *, candidate_python: str, candidate_version: str,
        pinned_python: str | None = None, runs: int = 2, sample: int = 20, seed: int = 20261129,
        skip_timing: bool = False, log=print) -> dict:
    """Run every step of the trial that needs no judgment; return the aggregate report."""
    out = Path(out_dir)
    if (out / "report.json").exists():
        raise FileExistsError("This output folder already holds a finished trial; choose a new one")
    pinned_python = pinned_python or sys.executable
    sources = load_sources(sources_path)
    for folder in ("pinned", "candidate", "logs", "private"):
        (out / folder).mkdir(parents=True, exist_ok=True)
    arms = {"pinned": (pinned_python, None), "candidate": (candidate_python, candidate_version)}

    dependencies = {}
    for arm, (python, _) in arms.items():
        args = ["check-dependencies"]
        if arm == "candidate":
            constraints = out / "candidate-constraints.txt"
            if not constraints.exists():
                args += ["--write", str(constraints)]
        checked = _corpus(python, args, out / "logs" / f"{arm}-dependencies")
        if checked["output"] is None:
            raise RuntimeError(f"check-dependencies failed for the {arm} arm; see logs")
        dependencies[arm] = {"docling": checked["output"]["docling"], "installed": checked["output"]["installed"],
                             "drift_from_repository_constraints": len(checked["output"]["drift"])}
    if dependencies["candidate"]["docling"] != candidate_version:
        raise ValueError(f"The candidate Python has Docling {dependencies['candidate']['docling']}, "
                         f"not {candidate_version}")
    if (out / "candidate-constraints.txt").exists():
        dependencies["candidate"]["constraints_sha256"] = hash_value(
            (out / "candidate-constraints.txt").read_text(encoding="utf-8"))

    results, pairs_by_source = [], {}
    for source in sources:
        label = source["label"]
        entry = {"label": label}
        for arm, (python, version) in arms.items():
            log(f"{now()} {label} {arm}: build")
            built = _corpus(python, build_arguments(source, out / arm / f"{label}.sqlite", version),
                            out / "logs" / f"{arm}-{label}-build")
            if built["exit"] != 0:
                raise RuntimeError(f"Build failed for {label} ({arm}); see logs/{arm}-{label}-build.err")
            if not skip_timing and source.get("pdf") and not source.get("docling_json"):
                log(f"{now()} {label} {arm}: timing")
                args = ["time-conversion", "--pdf", source["pdf"], "--runs", str(runs)]
                if version:
                    args += ["--docling-trial-version", version]
                timed = _corpus(python, args, out / "logs" / f"{arm}-{label}-time")
                if timed["exit"] != 0 or timed["output"] is None:
                    raise RuntimeError(f"Timing failed for {label} ({arm}); see logs")
                entry.setdefault("timing", {})[arm] = {key: timed["output"].get(key) for key in (
                    "seconds", "seconds_per_page_after_first", "peak_memory_bytes", "network_attempts")}
        db_a, db_b = connect(out / "pinned" / f"{label}.sqlite"), connect(out / "candidate" / f"{label}.sqlite")
        try:
            extraction_a, extraction_b = comparison.only_extraction(db_a), comparison.only_extraction(db_b)
            details = out / "private" / f"{label}-differences.json"
            report = comparison.compare(db_a, db_b, extraction_a=extraction_a, extraction_b=extraction_b,
                                        details=None if details.exists() else details)
            differing = json.loads(details.read_text(encoding="utf-8"))
            entry.update({
                "document_sha256": report["document_id"],
                "pinned": _metrics_subset(report["a"]), "candidate": _metrics_subset(report["b"]),
                "sentence_agreement": report["sentence_agreement"],
                "difference_categories": difference_categories(differing["only_in_a"], differing["only_in_b"]),
                "page_agreement": page_agreement(db_a, db_b, extraction_a, extraction_b),
            })
            pairs_by_source[label] = difference_pairs(db_a, db_b, extraction_a, extraction_b,
                                                      differing["only_in_a"], differing["only_in_b"])
            if source.get("quotes"):
                entry["quotes"] = quote_check(db_a, db_b, extraction_a, extraction_b, source["quotes"])
        finally:
            db_a.close()
            db_b.close()
        results.append(entry)

    chosen = manual_sample(pairs_by_source, sample, seed)
    manual_path = out / "private" / "manual-check.json"
    with manual_path.open("x", encoding="utf-8") as stream:
        json.dump({"instructions": "Compare each pair with the original page. Set decision to one of "
                                   + ", ".join(DECISIONS) + " (which arm is correct), and add a note.",
                   "seed": seed, "sample": chosen}, stream, ensure_ascii=False, indent=1)

    report = {"schema": SCHEMA, "created_at": now(), "pinned_docling": dependencies["pinned"]["docling"],
              "candidate_docling": candidate_version, "dependencies": dependencies, "sources": results,
              "totals": _totals(results),
              "manual_check": {"file": "private/manual-check.json", "sample": len(chosen), "seed": seed,
                               "text_layer_supports": _text_layer_counts(chosen)}}
    with (out / "report.json").open("x", encoding="utf-8") as stream:
        stream.write(json.dumps(report, indent=1, sort_keys=True))
    return report


def _text_layer_counts(chosen: list[dict]) -> dict:
    counts = Counter()
    for row in chosen:
        pinned, candidate = row["pinned_in_text_layer"]["as_written"], row["candidate_in_text_layer"]["as_written"]
        counts["candidate_only" if candidate and not pinned else "pinned_only" if pinned and not candidate
               else "both" if pinned else "neither"] += 1
    return {key: counts[key] for key in ("candidate_only", "pinned_only", "both", "neither")}


def _totals(results: list[dict]) -> dict:
    def total(path):
        value = 0
        for entry in results:
            node = entry
            for key in path:
                node = (node or {}).get(key)
            value += node or 0
        return value

    totals = {
        "pages": total(("pinned", "pages")),
        "sentences": {"pinned": total(("pinned", "sentences")), "candidate": total(("candidate", "sentences"))},
        "only_in_pinned": total(("sentence_agreement", "only_in_a")),
        "difference_categories": {key: total(("difference_categories", key)) for key in (
            "punctuation_spacing", "quote_marks", "spacing_and_quotes", "other_whitespace", "other")},
        "page_agreement": {key: total(("page_agreement", key)) for key in (
            "matched", "same", "wider_in_b", "narrower_in_b", "different")},
        "network_attempts": {arm: total((arm, "network_attempts")) for arm in ("pinned", "candidate")},
    }
    timed = [entry["timing"] for entry in results if "timing" in entry]
    if timed:
        last = {arm: round(sum(timing[arm]["seconds"][-1] for timing in timed), 3) for arm in ("pinned", "candidate")}
        totals["last_timed_run_seconds"] = last
        totals["time_ratio"] = round(last["candidate"] / last["pinned"], 3) if last["pinned"] else None
    return totals


__all__ = ["run", "tally", "load_sources", "page_agreement", "difference_categories", "manual_sample",
           "quote_check"]
