# Corpus store, phase 1 (structure and baseline)

Status: implemented on a feature branch as additive code, tested on synthetic fixtures only. It implements phase 1 of the **Proposed** extraction pipeline redesign (`EXTRACTION_PIPELINE_REDESIGN_PROPOSAL_2026-11-29.md`, on branch `claude/worktrees-codex-access-315f16`). The redesign is not an approved decision, and this phase does not change any existing module, store or workflow. Task: T-f6a72bad-7eee-4a01-bfe7-f74beffbd847.

The package `corpus/` keeps one SQLite file per corpus. It stores Docling's document hierarchy, sentences with exact offsets, a keyword index and a record of every stage run. It calls no model, and it adds no dependency: it uses the pinned Docling 2.82.0, pypdf 7.1.1 and SQLite's built-in FTS5.

## Schema

| Table | Content |
|---|---|
| `documents` | PDF SHA-256 (the ID), byte size, page count, optional Zotero library ID and item key |
| `extractions` | Docling run or imported Docling JSON: engine, `origin` (`converted` / `imported_json`), settings, Docling version, SHA-256 of the export, and the export itself (zlib-compressed) so structure can be rebuilt without converting again. A converted extraction has the same ID as `source_ingest` gives the same PDF. |
| `pages` | Physical page, whole-book page, printed label and its source (`attachment_pdf_label`, `manifest_offset`, `unavailable`), page size, pypdf text and its hash |
| `nodes` | One row per Docling item from `iterate_items(with_groups=True)`: `parent_id`, `ordinal` (reading order), `depth`, `kind`, `label`, `content_layer`, `is_furniture` (page headers and footers), `heading_level`, `heading_path`, verbatim `text`, `page_first`, `page_last`, every provenance page (`pages_json`) and every box with its page and character span (`boxes_json`). Items the reading-order walk does not reach are kept with `in_reading_order = 0`. |
| `sentences` | Normalized sentence text, start node and `char_start`, end node and `char_end` (offsets into the verbatim `nodes.text`), every node covered, pages, `page_basis` (`charspan`, `node_range`, `none`), `crosses_page`, `crosses_node` |
| `sentence_fts` | FTS5 index over sentence text (`porter unicode61 remove_diacritics 2`) |
| `runs` | Stage, subject, input hash, method hash, model ID (always empty in phase 1), parameters, status, timings, output hash, summary, error |

IDs are content-addressed with `source_ingest.pipeline.stable_id`. A sentence's stored text is the normalized form of exactly its source slice, and `build` re-derives every sentence from its offsets before it finishes.

## Stages and the runner

`pages → convert (or import) → structure → sentences → index`. Each stage runs in its own transaction and is recorded in `runs`. The runner skips a stage when the latest completed run for the same subject has the same input hash and method hash, and the rows it wrote are still in the store. The method hash covers the stage name, its version, its parameters and the source code of its module, so a code change invalidates earlier runs. A stage whose new method produces identical rows does not force later stages to run. Paths are never recorded in `runs`.

- **Structure** keeps Docling's parent links and reading order. Heading depth comes from section numbering when present ("Chapter 3" → 1, "3.2" → 2, "3.2.1" → 3), otherwise from Docling, which reports level 1 for most PDF headings.
- **Sentences** joins line-wrapped hyphens and keeps common abbreviations, using rules adapted from Codex's in-progress `page_text.repair_line_wraps`, `sentence_evidence.sentences` and `passage_review.evidence_sentences` (see `corpus/text.py`). Docling usually splits a paragraph at a page break into two nodes. When a paragraph ends without terminal punctuation and the next body node, on a later page, starts in lower case, the two are split as one text. A sentence across the joint records both nodes and both pages. Page headers, footers, pictures, captions and footnotes between the two parts do not break the chain.
- **Index** rebuilds the FTS5 rows for one extraction.

## Commands

All paths below are placeholders; keep the store under the Git-ignored `data/` directory, because it contains source text.

```
python -m corpus build --db data/corpus.sqlite --pdf <local-pdf> [--original-pdf-start N] [--printed-page-start N] [--whole-book] [--zotero-library-id N --zotero-item-key KEY]
python -m corpus build --db data/corpus.sqlite --pdf <local-pdf> --docling-json <saved export_to_dict() JSON>
python -m corpus restructure --db data/corpus.sqlite [--extraction ID] [--force]
python -m corpus query --db data/corpus.sqlite "delayed feedback" [--any] [--prefix] [--limit 10]
python -m corpus align --db data/corpus.sqlite --candidates <candidates or legacy claim-candidate JSON>
python -m corpus score --reference <reference.json> --candidates <candidates.json> [--db data/corpus.sqlite] [--split held_out] [--record] [--metrics-only]
python -m corpus runs --db data/corpus.sqlite
python -m corpus summary --db data/corpus.sqlite
```

Conversion uses `source_ingest.pipeline.docling_converter` with its `OPTIONS` (no OCR, no remote services, no external plugins; Hugging Face offline). It refuses any Docling version other than 2.82.0. An imported JSON is recorded as `imported_json` with no Docling version, because its settings cannot be verified.

Query text is never passed to FTS5 as syntax. Only word tokens are kept, each is quoted, and they are joined with AND (or OR with `--any`). Results are ordered by BM25 and include the heading path and pages.

## Scorer

Reference set (`schema: paideia.corpus.reference/1`): `items` with `id`, `split` (for example `tuning` or `held_out`), `claim`, support as `support` (sentence IDs) and/or `spans` (`[{"quote": ...}]` or `[{"sentence_id": ..., "quote": ...}]`), optional `qualifiers`, and `attribution` (`{"type": "own"}` or `{"type": "reported", "citations": [...]}`). Sentences come from the store (`--db`), or from an inline `sentences` map for self-contained tests.

Candidates (`schema: paideia.corpus.candidates/1`): `candidates` with `id`, `claim`, `spans` and `attribution` (citation strings). A plain JSON list of existing `book_chapters` claim-candidate records (`claim`, `sources[].quote`, `attribution`) is also accepted, so the current method can be scored as the baseline.

Metrics: span alignment (a quote must occur exactly once in the sentence text, or in the named sentence; case-insensitive as a fallback), coverage and precision (greedy one-to-one matching on shared sentences plus content-word F1 ≥ 0.3), support by span containment, strict qualifier preservation, and attribution accuracy. The result includes SHA-256 hashes of the reference file, the candidate file and the sentence text. `--record` stores the metrics as a `score` run. Re-scoring identical inputs reports whether the stored metrics are reproduced. `corpus.scorer.qualifier_check(claim, span_text)` exposes the proposal's section 4.4 qualifier rule for phase 2.

## Limits

- Not yet run on real data. The tests use a synthetic two-page PDF, its frozen Docling export, and a synthetic reference set.
- The existing `source_ingest` store cannot be backfilled without converting again. It keeps flat elements, the first provenance page only, and boxes without page numbers, and it does not save the Docling export. Phase 1's "without re-running Docling where possible" therefore applies only to PDFs whose Docling JSON was saved. `build` reuses the extraction ID, so a re-run links to the existing extraction.
- Page labels cover explicit `/PageLabels` and manifest offsets only. Parent-book reconciliation and reviewed folio plans stay in Codex's uncommitted `page_map` and `folio_plan`; import them once those modules are committed.
- The continuation rule only joins across pages. Column breaks and other same-page splits are not merged. Sentence pages come from character spans only when Docling gives one node several provenance entries; otherwise the node's page range is used (`page_basis`).
- Tables and pictures are nodes without text (their captions are separate nodes). Table cells are not copied; `source_ingest` keeps them.
- Sentence splitting, stemming and the qualifier cue lexicon are English-only. Unnumbered headings depend on Docling's levels.
- The scorer measures support by span containment, not entailment. It compares attribution by first author and year only. Coverage is only meaningful against full-paragraph annotations.
- No vector search, citations, references, candidates, claims or decisions; those are later phases.

## Owner-run steps for real data (not performed)

1. Rebuild selected sources into a private store: `python -m corpus build --db data/corpus.sqlite --pdf <attachment PDF> --original-pdf-start N --printed-page-start N --zotero-library-id N --zotero-item-key KEY`, once per approved source. This runs Docling locally and reads only the named PDF.
2. Check that the existing claims' locators resolve: `python -m corpus align --db data/corpus.sqlite --candidates data/<existing claim-candidate run>.json`.
3. Build the reference set from the 25 frozen editorial targets and the 10-target held-back set, plus full-paragraph annotations, in the schema above. Keep it under `data/`, and record only its SHA-256 in shared documents.
4. Score the current method as the baseline: `python -m corpus score --db data/corpus.sqlite --reference data/<reference>.json --candidates data/<existing run>.json --split held_out --record`. Run it again to confirm `reproduces_stored_metrics`.

## Tests

`python -m unittest discover -s tests` runs `tests/test_corpus.py` without Docling (structure is tested with a stand-in built from the frozen export). `tests/test_corpus_docling.py` needs docling-core. Set `PAIDEIA_DOCLING_CONVERT=1` to also convert the synthetic PDF with the locally cached Docling models.
