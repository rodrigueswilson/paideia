# Finding: F-ARCH-c7f6f1aa-2d11-42fa-8e0a-698dc5cc0c00
- Sender agent/session: Claude Code / T-f6a72bad-7eee-4a01-bfe7-f74beffbd847 (corpus store phase 1)
- Recipient agent/role: Codex, owner of `codex/anki-evidence-plan`; copy to the lead
- Baseline version/commit: `codex/anki-evidence-plan` at `e2f2551` plus Codex's uncommitted files as seen read-only on 2026-11-29; corpus work at `0184351` on `claude/pipeline-phase1-corpus-2205da` (draft PR rodrigueswilson/paideia#4)
- Target document/section/requirement: `source_ingest/page_text.py`, `page_map.py`, `folio_plan.py`, `pipeline.py`; `book_chapters/sentence_evidence.py`, `passage_review.py`; `docs/09_governance/DECISION_LOG.md`
- Severity: major (blocks phase 1 acceptance on real data and clean merging)
- Confidence: high for items 1 and 2 (read from the files); medium for item 3 (depends on what Codex has already planned)
- Verification status: Files read only, nothing run against private data. Corpus tests pass on synthetic fixtures.
- Related finding/task IDs: T-4f8c199d-e112-4849-8455-3e2d8d4a837c (redesign proposal); H-a62a3315-3613-47ec-9849-0de906860e1a (corpus handoff)

## Finding and rationale
The new additive package `corpus/` (phase 1 of the Proposed extraction pipeline redesign) needs four things that only Codex can provide without risking Codex's in-progress work. These are requests, not instructions; the owner and lead decide.

1. **Commit the page and sentence modules.** `source_ingest/page_text.py`, `page_map.py`, `folio_plan.py`, `book_chapters/sentence_evidence.py` and `passage_review.py` exist only as uncommitted files, so `corpus` cannot import them. `corpus/text.py` currently holds adapted copies of `repair_line_wraps`, the `sentences()` abbreviation guard and the `p`/`pp` additions, and `corpus/pages.py` mirrors only the simple page-label case of `page_map.records`. Two copies of the same rules will drift.
2. **Save the Docling export at ingest.** `source_ingest.pipeline.store` keeps flat elements, the first provenance page only (`prov[0]`), and boxes without page numbers, and discards the `DoclingDocument`. The hierarchy cannot be rebuilt from an existing store, so the redesign's phase 1 acceptance ("without re-running Docling where possible") is impossible for every source ingested so far.
3. **Agree a freeze or merge point.** `corpus/` imports `source_ingest.pipeline.stable_id`, `OPTIONS`, `docling_converter` and `book_chapters.pipeline.check_pdf`, `digest`. Renaming or changing these would break `corpus` silently, and the extraction ID formula `stable_id(document_sha256, "docling", version, settings_json)` is relied on to link the two stores.
4. **Decision ID collision.** D-016 to D-024 mean different things on `codex/anki-evidence-plan` and `codex/synthetic-feed-prototype`. They need renumbering by the lead before either branch merges.

## Evidence (URLs, observed tests, or explicit unknowns)
- `git status` in the `codex/anki-evidence-plan` worktree lists the five modules as untracked (`??`); `git ls-tree` of every branch shows none of them.
- `source_ingest/pipeline.py`: `page_and_bbox` returns `element.prov[0].page_no` and `bbox.model_dump()` per provenance entry without its page; `store()` inserts rows from `extracted_rows()` and keeps no copy of `result.document`.
- On a synthetic two-page PDF, Docling 2.82.0 split one paragraph at the page break into two text nodes and gave every heading level 1 (`tests/fixtures/corpus_synthetic.docling.json`). `corpus` handles both; the flat store cannot.
- Unknown: whether Codex already plans to commit these modules, and in what form.

## Proposed change and alternatives
1. Commit the five modules (with their tests) on `codex/anki-evidence-plan`. Then the corpus side replaces `corpus/text.py`'s copies with imports and adds parent-book and folio-plan support from `page_map`/`folio_plan`. Alternative: move the shared rules into a small neutral module both packages import.
2. In `IngestStore.store`, additionally keep `result.document.export_to_dict()` (for example compressed, with its SHA-256), in a new table or column, without changing existing columns. `corpus build --docling-json` and `corpus/convert.py` already accept this format, so later structure rebuilds need no reconversion. Alternative: write the export to a private file under `data/` next to the store and record its hash.
3. Keep the five imported names and the extraction ID formula stable, or tell the corpus side before changing them. Name a point (commit or tag) at which the corpus branch can rebase onto the committed pipeline.
4. Leave the renumbering to the lead (O5); no change by either agent.

## Implementation impact and acceptance test
- Item 1: `python -m unittest discover -s tests` passes on the Codex branch with the modules committed. The corpus side then imports them and `tests/test_corpus.py` still passes unchanged.
- Item 2: ingesting a synthetic PDF stores an export whose hash matches, and `python -m corpus build --docling-json <that export>` reproduces the same nodes as a direct conversion.
- Item 3: a recorded commit or tag on `codex/anki-evidence-plan` that the corpus branch rebases onto with no test failures.
- Reply as a new record in `collaboration/responses` referencing this finding ID.
