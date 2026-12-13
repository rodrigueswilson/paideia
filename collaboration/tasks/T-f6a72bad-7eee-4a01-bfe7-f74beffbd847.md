# Task: T-f6a72bad-7eee-4a01-bfe7-f74beffbd847
- Agent/session: Claude Code / 2026-11-29 corpus store phase 1 (worktree `pipeline-phase1-corpus`)
- Lead/owner authorization: Owner instruction of 2026-11-29: "When ready, open a new session to start implementing the proposals." Applies to the proposed redesign in `docs/08_development/EXTRACTION_PIPELINE_REDESIGN_PROPOSAL_2026-11-29.md` (branch `claude/worktrees-codex-access-315f16`, task T-4f8c199d-e112-4849-8455-3e2d8d4a837c). Phase 1 was chosen because it needs none of the open owner decisions O1–O5. The proposal itself remains Proposed; this task does not promote it to an approved decision.
- Baseline commit/version: `e2f2551` (same tip as `codex/anki-evidence-plan`, without Codex's uncommitted files).
- Status: completed
- Dependencies: existing pinned Docling 2.82.0 and pypdf 7.1.1; Python's built-in SQLite FTS5. No new dependency.
- Allowed files/actions: new package `corpus/`; new tests `tests/test_corpus*.py` and synthetic fixtures under `tests/fixtures/`; new doc `docs/08_development/CORPUS_STORE_PHASE1.md`; this task record and one handoff. Read-only reading of the existing modules, including Codex's uncommitted files in its worktree, to reuse their rules.
- Excluded files/actions: no edits to `source_ingest`, `book_chapters`, `anki_evidence`, `concept_graph` or `paideia_pilot` (Codex has uncommitted work there); no edits to `DECISION_LOG.md` or `REQUIREMENTS_REGISTRY.md` (decision IDs D-016 to D-024 collide between branches); no reading or writing of `data/`, Zotero, Anki or real PDFs; no model calls; no new dependencies; no push or PR.

## Objective
Implement phase 1 ("Structure and baseline") of the redesign as additive code: one SQLite corpus store (`documents`, `extractions`, `pages`, `nodes`, `sentences`, `runs`), a structure stage that keeps Docling's hierarchy and every provenance page, a sentence stage with offsets that handles page breaks, FTS5/BM25 search, a small stage runner with input/method hashing, a model-free scorer, and a `python -m corpus` CLI.

## Acceptance evidence
Unit tests on synthetic fixtures pass; the existing suite still passes; the doc and handoff record the commands, limits and owner-run steps. The proposal's phase 1 acceptance tests on real data (existing locators resolve; baseline reproduced from stored runs) are owner-run steps and are not claimed here.

## Blockers / coordination
- Codex's uncommitted `source_ingest/page_text.py`, `source_ingest/page_map.py`, `book_chapters/sentence_evidence.py` and `book_chapters/passage_review.py` are not on any branch, so `corpus` cannot import them. Their rules are adapted into `corpus/text.py` with origin notes; reconcile once they are committed.
- Decision ID collision (D-016 to D-024) must be renumbered by the lead before any decision about this work is recorded.
