# Task: T-19c6032c-66c3-4cba-bbd5-d8aaeaf0071d
- Agent/session: Claude Code (Opus 5.5) / session of 2026-12-19 ("interference papers")
- Lead/owner authorization: Owner, 2026-12-19: "Maybe we should use the same pipeline, that cares care of the pages, for all papers", then "Build it, then ingest" (ingest the twelve interference sources that are in Zotero but not in the source store).
- Baseline commit/version: `408e5b8` on `claude/interference-papers-cbbbc9`
- Status: completed
- Dependencies: D-020/D-036 local Zotero writes; handoff H-13f0bfc0 (folio step not yet in the import tools); LP2 handoff 2026-12-13-l1-interference-evidence.
- Allowed files/actions: `source_ingest/folio_plan.py`, `source_ingest/paper_import.py`, `source_ingest/attach_pdf.py`, `source_ingest/pipeline.py`, their tests, `docs/08_development/DOCLING_SOURCE_INGEST_PILOT.md`, `docs/08_development/PROJECT_STATUS.md`, collaboration records. Local Zotero: attach labelled copies to the twelve items and move each replaced unlabelled PDF to the trash after an annotation check. Source store `real_sources.sqlite`: add the twelve after a timestamped backup.
- Excluded files/actions: Committing PDFs, manifests or databases; changing other Zotero records; relabelling the 42 papers imported on 2026-12-13 (a later task, needs owner go-ahead).

## Objective
Make printed-page labelling a standard step of paper import, PDF attachment and ingest, with an automatic review that accepts only a consistent margin-confirmed offset and leaves every other page for review. Then label, replace and ingest the twelve sources.

## Acceptance evidence
- Synthetic tests for the automatic review, labelled attachment and the ingest gate; full suite passes.
- Folio plan per PDF with every page `verified` or `unprinted`; flagged pages reviewed and recorded.
- Zotero readback: labelled attachment MD5 and labels, old PDF `deleted`.
- Store backup, integrity check, foreign-key check, old-rows check; 81 → 93 sources.

## Blockers / coordination
Zotero's authorization dialog may need answering at the desktop.
