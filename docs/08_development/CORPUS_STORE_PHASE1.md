# Corpus store, phase 1 (structure and baseline)

Status: implemented on a feature branch as additive code, tested on synthetic fixtures only. It implements phase 1 of the **Proposed** extraction pipeline redesign (`EXTRACTION_PIPELINE_REDESIGN_PROPOSAL_2026-11-29.md`, on branch `claude/worktrees-codex-access-315f16`). The redesign is not an approved decision, and this phase does not change any existing module, store or workflow. Task: T-f6a72bad-7eee-4a01-bfe7-f74beffbd847. The branch is based on `corpus-shared-baseline-2026-11-29` (`codex/anki-evidence-plan` at `33070eb`).

The package `corpus/` keeps one SQLite file per corpus. It stores Docling's document hierarchy, sentences with exact offsets, a keyword index and a record of every stage run. It calls no model, and it adds no dependency: it uses the pinned Docling (2.154.0 since 2026-11-29; 2.82.0 before), pypdf 7.1.1 and SQLite's built-in FTS5.

## Schema

| Table | Content |
|---|---|
| `documents` | PDF SHA-256 (the ID), byte size, page count, optional Zotero library ID and item key |
| `extractions` | Docling run, imported Docling JSON, or export copied from a `source_ingest` store: engine, `origin` (`converted` / `imported_json` / `ingest_export`), settings, Docling version, SHA-256 of the uncompressed export, the export itself (zlib-compressed) so structure can be rebuilt without converting again, and, for conversions run here, the installed versions of Docling's whole dependency closure (`dependencies_json`). Converted and copied extractions have the same ID that `source_ingest` gives the same PDF. |
| `pages` | Rows from `source_ingest.page_map`: physical page, whole-book page, printed label and its source (`parent_pdf_label`, `attachment_pdf_label`, `manifest_offset`, `unavailable`), parent document, reviewed folio and folio review ID, page size, pypdf text and its hash |
| `nodes` | One row per Docling item from `iterate_items(with_groups=True)`: `parent_id`, `ordinal` (reading order), `depth`, `kind`, `label`, `content_layer`, `is_furniture` (page headers and footers), `heading_level`, `heading_path`, verbatim `text`, `page_first`, `page_last`, every provenance page (`pages_json`) and every box with its page and character span (`boxes_json`). Items the reading-order walk does not reach are kept with `in_reading_order = 0`. |
| `sentences` | Normalized sentence text, start node and `char_start`, end node and `char_end` (offsets into the verbatim `nodes.text`), every node covered, pages, `page_basis` (`charspan`, `charspan_repaired`, `node_range`, `none`), `crosses_page`, `crosses_node` |
| `sentence_map`, `sentence_map_members` | Schema 3. Where each sentence of an earlier extraction of a PDF went in a newer one (`corpus.crosswalk`): groups in reading order with a relation (`identical`, `typographic`, `split`, `merged`, `regrouped`, `edited`, `removed`, `added`), whether pages agree, a review flag and the `map` run that wrote them. The earlier extraction may live in another store. |
| `sentence_fts` | FTS5 index over sentence text (`porter unicode61 remove_diacritics 2`) |
| `runs` | Stage, subject, input hash, method hash, model ID (always empty in phase 1), parameters, status, timings, output hash, summary, error |

IDs are content-addressed with `source_ingest.pipeline.stable_id`. A sentence's stored text is the normalized form of exactly its source slice, and every build re-derives each sentence from its offsets before it finishes.

## Stages and the runner

`pages → convert (or import) → structure → sentences → index`. Each stage runs in its own transaction and is recorded in `runs`. The runner skips a stage when the latest completed run for the same subject has the same input hash and method hash, and the rows it wrote are still in the store. The method hash covers the stage name, its version, its parameters and the source code of its module, so a code change invalidates earlier runs. A stage whose new method produces identical rows does not force later stages to run. Paths are never recorded in `runs`.

- **Pages** calls `page_map.records` and `page_map.select_review` with the source's intake record. With `--source-manifest`, `--book-manifest` and `--folio-plan` it applies the same parent-book reconciliation and reviewed folio plans as `source_ingest`; otherwise it uses the offsets given on the command line. `import-ingest` copies the ingest store's `source_pages` rows instead.
- **Structure** keeps Docling's parent links and reading order. Heading depth comes from section numbering when present ("Chapter 3" → 1, "3.2" → 2, "3.2.1" → 3), otherwise from Docling, which reports level 1 for most PDF headings.
- **Sentences** uses the shared `source_ingest.page_text.repair_line_wraps`, adding only a pre-step for Docling's "word- word" joints, which excludes suspended hyphens such as "pre- and post-". The boundary and abbreviation rules are those of `book_chapters.sentence_evidence` and `passage_review`, applied to the raw text so that offsets are exact; a test checks that both splitters agree on the fixture text. Docling usually splits a paragraph at a page break into two nodes. When a paragraph ends without terminal punctuation and the next body node, on a later page, starts in lower case, the two are split as one text. A sentence across the joint records both nodes and both pages. Page headers, footers, pictures, captions and footnotes between the two parts do not break the chain. Inside one node, sentence pages come from Docling's per-page character spans. Docling 2.150.1 removes a line-wrap hyphen when it merges a paragraph across a page break but keeps counting the removed characters, so its spans overrun the text. The stage then shifts the page boundaries to undo the removal, but only when exactly one page assignment fits and each segment begins and ends with letters found in its page's own PDF text (`charspan_repaired`). Otherwise it uses the node's whole page range (`node_range`). Page text is therefore part of the sentence stage's input hash.
- **Index** rebuilds the FTS5 rows for one extraction.

## Commands

All paths below are placeholders; keep the store under the Git-ignored `data/` directory, because it contains source text.

```
python -m corpus import-ingest --db data/corpus.sqlite --source-db data/<ingest-store>.sqlite --zotero-library-id N --zotero-item-key KEY [--extraction ID] [--attachment-key KEY]
python -m corpus build --db data/corpus.sqlite --pdf <local-pdf> --source-manifest data/<manifest>.json --zotero-item-key KEY [--book-manifest data/<book-manifest>.json] [--folio-plan data/<plan>.json]
python -m corpus build --db data/corpus.sqlite --pdf <local-pdf> --folio-plan data/<plan>.json [--original-pdf-start N] [--printed-page-start N] [--whole-book]
python -m corpus build --db data/corpus.sqlite --pdf <local-pdf> --folio-plan data/<plan>.json --docling-json <saved export_to_dict() JSON>
python -m corpus restructure --db data/corpus.sqlite [--extraction ID] [--force]
python -m corpus query --db data/corpus.sqlite "delayed feedback" [--any] [--prefix] [--limit 10]
python -m corpus align --db data/corpus.sqlite --candidates <candidates or legacy claim-candidate JSON>
python -m corpus score --reference <reference.json> --candidates <candidates.json> [--db data/corpus.sqlite] [--split held_out] [--record] [--metrics-only]
python -m corpus runs --db data/corpus.sqlite
python -m corpus summary --db data/corpus.sqlite
python -m corpus check-dependencies [--write <new constraints file>]
python -m corpus upgrade-trial --sources data/docling-trial/sources.json --out data/docling-trial/run-<version> --candidate-python <venv python> --candidate-version <version>
python -m corpus upgrade-trial-tally --manual-check <run>/private/manual-check.json
python -m corpus map-sentences --db data/corpus.sqlite (--from-extraction OLD --to-extraction NEW | --from-db <earlier store>) [--force]
python -m corpus follow-sentence --db data/corpus.sqlite --sentence-id OLD_SENTENCE --to-extraction NEW
```

Printed page labels (D-066): `build` uses a reviewed folio plan given with `--folio-plan` (with or without a source manifest) or through the parent book. Without one it makes the plan itself, auto-reviewed, in `folios/` beside the source manifest or else beside the store (`--folio-dir` to choose; it must be in `data/`), named by the Zotero item key or by the PDF name and hash. A plan that settles every page is used and reported as `folio_plan_made`; pending pages stop the build, listed for review in that file, which the next run reuses. `import-ingest` refuses a source whose ingest-store pages have no reviewed folio; ingest it with its `--folio-plan` first. `--without-folios` skips the check on purpose, for either command. The upgrade trial adds it for sources whose list entry has no `folio_plans`.

`import-ingest` opens the ingest store read-only and needs neither the PDF, Zotero nor Docling. An item may hold two documents, an original PDF and its labelled copy (D-066). When their page text and reviewed folios are identical, it imports the newest, which is the current attachment, and reports `document_choice`; when they differ it stops and asks for `--attachment-key` (or `--extraction`). It works for extractions ingested since `source_ingest` began saving exports (`docling_exports`, commit `33070eb`). It checks the export's hash and that the extraction ID follows the shared formula.

`build` converts with `source_ingest.pipeline.docling_converter` and its `OPTIONS` (no OCR, no remote services, no external plugins; Hugging Face offline). It refuses any Docling version other than the one in `constraints-docling.txt` (the only place the pin is written; 2.154.0), and it refuses to convert when any installed package in Docling's dependency closure (extras included) differs from `constraints-docling.txt`, because the extraction ID names only the Docling version and settings. `python -m corpus check-dependencies` lists any drift, and `--write` saves the installed set as a new constraints file (it never overwrites one). Upgrades follow `DOCLING_UPGRADE_RUNBOOK.md`; `upgrade-trial` runs its automated steps. `requirements-docling.txt` applies the constraints file. It was captured on Windows with Python 3.12 from the reviewed trial environment; another platform whose closure differs needs its own reviewed capture. With `--source-manifest`, the PDF must match the intake record's hash. An imported JSON is recorded as `imported_json` with no Docling version, because its settings cannot be verified.

`map-sentences` is for Docling upgrades (runbook step 7). It never changes or deletes the earlier extraction and opens `--from-db` read only. On the trial textbook (11 chapters), mapping 2.82.0 to 2.150.1 placed 14,047 of 14,196 sentences, flagged 240 groups for review, and sent every aligned reference anchor to the sentences the anchor finds directly in 2.150.1 (62 of 62).

Query text is never passed to FTS5 as syntax. Only word tokens are kept, each is quoted, and they are joined with AND (or OR with `--any`). Results are ordered by BM25 and include the heading path and pages.

## Scorer

Reference set (`schema: paideia.corpus.reference/1`): `items` with `id`, `split` (for example `tuning` or `held_out`), `claim`, support as `support` (sentence IDs) and/or `spans` (`[{"quote": ...}]` or `[{"sentence_id": ..., "quote": ...}]`), optional `qualifiers`, and `attribution` (`{"type": "own"}` or `{"type": "reported", "citations": [...]}`). Sentences come from the store (`--db`), or from an inline `sentences` map for self-contained tests.

Candidates (`schema: paideia.corpus.candidates/1`): `candidates` with `id`, `claim`, `spans` and `attribution` (citation strings). A plain JSON list of existing `book_chapters` claim-candidate records (`claim`, `sources[].quote`, `attribution`) is also accepted, so the current method can be scored as the baseline.

Metrics: span alignment (a quote must occur exactly once in the sentence text, or in the named sentence; case-insensitive as a fallback, then with quotation marks folded and whitespace ignored for quotes of at least 20 non-space characters (`typographic`), so quotes taken from one extraction still locate in another), coverage and precision (greedy one-to-one matching on shared sentences, ranked by content-word F1 plus sentence overlap, with F1 ≥ 0.05; chosen on the tuning split, scorer version 3), support by span containment, strict qualifier preservation, and attribution accuracy. The result includes SHA-256 hashes of the reference file, the candidate file and the sentence text. `--record` stores the metrics as a `score` run. Re-scoring identical inputs reports whether the stored metrics are reproduced. `corpus.scorer.qualifier_check(claim, span_text)` exposes the proposal's section 4.4 qualifier rule for phase 2.

## Limits

- Run on real data for the Docling upgrade trial and held-out scoring (see `DOCLING_UPGRADE_TRIAL_REPORT_2026-11-29.md`), in private stores under `data/`. The automated tests use a synthetic two-page PDF, its frozen Docling export, a `source_ingest` store built from them with a stand-in Zotero, and a synthetic reference set.
- Extractions ingested before `33070eb` have no saved export. Their hierarchy cannot be rebuilt from the flat elements, so those sources need `build` (one local Docling run each) or a fresh `source_ingest` ingest. The extraction ID is unchanged either way.
- The continuation rule joins across pages. It joins on the same page only when the earlier piece already runs onto that page and only page furniture (running heads, folios) lies between the two, which is how Docling 2.154.0 splits some page-crossing paragraphs (sentence stage version 3; parameter `join_across_running_heads`). Column breaks and other same-page splits are not merged. Sentence pages come from character spans only when Docling gives one node several provenance entries; otherwise the node's page range is used (`page_basis`). Span repair needs a PDF text layer, so scanned pages without one keep the node range.
- Tables and pictures are nodes without text (their captions are separate nodes). Table cells are not copied; `source_ingest` keeps them.
- Sentence splitting, stemming and the qualifier cue lexicon are English-only. Unnumbered headings depend on Docling's levels.
- The scorer measures support by span containment, not entailment. It compares attribution by first author and year only. Coverage is only meaningful against full-paragraph annotations.
- No vector search, citations, references, candidates, claims or decisions; those are later phases.
- Docling is pinned at 2.82.0 with its full dependency set. Newer releases may change layout output and therefore extraction IDs; see `DOCLING_UPGRADE_TRIAL_REPORT_2026-11-29.md` for the trial of 2.150.1.
- Store schema version 2 adds `charspan_repaired` and `extractions.dependencies_json`. Opening a version 1 store upgrades it in place and keeps its rows. Run `restructure` to recompute sentence pages with the repair.

## Owner-run steps for real data (not performed)

1. Bring selected sources into a private store:
   - Sources ingested since `33070eb`: `python -m corpus import-ingest --db data/corpus.sqlite --source-db data/<ingest-store>.sqlite --zotero-library-id N --zotero-item-key KEY`. This runs no Docling and reads no PDF.
   - Earlier sources: `python -m corpus build --db data/corpus.sqlite --pdf <attachment PDF> --source-manifest data/<manifest>.json --zotero-item-key KEY [--book-manifest ...] [--folio-plan ...]`. This runs Docling locally and reads only the named PDF.
2. Check that the existing claims' locators resolve: `python -m corpus align --db data/corpus.sqlite --candidates data/<existing claim-candidate run>.json`.
3. Build the reference set from the 25 frozen editorial targets and the 10-target held-back set, plus full-paragraph annotations, in the schema above. Keep it under `data/`, and record only its SHA-256 in shared documents. Done on 2026-11-29 for the frozen targets (35 items); the full-paragraph annotations are not yet made.
4. Score the current method as the baseline: `python -m corpus score --db data/corpus.sqlite --reference data/<reference>.json --candidates data/<existing run>.json --split held_out --record`. Run it again to confirm `reproduces_stored_metrics`. Done on 2026-11-29 for the two phase 0 reserve runs, in both trial arms; results in the trial report.

## Tests

`python -m unittest discover -s tests` runs `tests/test_corpus.py` and `tests/test_corpus_repair.py` (span repair, store upgrade, quote alignment, dependency pins), which need no Docling (structure is tested with a stand-in built from the frozen export), and `tests/test_corpus_docling.py`, which needs the pinned Docling from `requirements-docling.txt`. Set `PAIDEIA_DOCLING_CONVERT=1` to also convert the synthetic PDF with the locally cached Docling models.
