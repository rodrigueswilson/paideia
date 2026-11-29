# Task: T-fafdf33b-c2dd-442f-bcac-3763a60ecb74
- Agent/session: Claude Code / 2026-11-29 Docling upgrade trial (branch `claude/docling-upgrade-trial`)
- Lead/owner authorization: Owner, 2026-11-29: "I approve the trial; start it", for `docs/08_development/DOCLING_UPGRADE_TRIAL_PLAN_2026-11-29.md` (Proposed). This covers plan section 7, items 1 (run the trial under O3), 2 (separate venv and public model weights) and 4 (trial-only `corpus` changes on a trial branch). Item 3, the choice of real sources, is still open: no real PDF is read until the owner names the sources. Item 5 (`pip-audit`) is optional and not taken without a separate yes. The approval covers the trial, not adoption.
- Baseline commit/version: `002439f` on `claude/pipeline-phase1-corpus-2205da`.
- Status: in_progress (synthetic stage complete; waiting for owner source selection)
- Dependencies: Docling 2.82.0 (pinned, project venv); candidate Docling 2.150.1 in a separate venv outside every repository.
- Allowed files/actions: trial venv; candidate model weights from Hugging Face into the local model cache; `corpus/` trial-only changes (version override, offline harness, extraction comparison) with tests; synthetic conversions; trial records and report under `docs/08_development` and `collaboration`.
- Excluded files/actions: no change to `requirements*.txt`, `source_ingest`, `book_chapters`, `anki_evidence`, `concept_graph`, `paideia_pilot`, the project venv or any existing store; no real PDF, `data/`, Zotero or Anki access before the owner names sources; no decision log or requirements edits; no adoption.

## Objective
Run the trial in the plan on synthetic material now, and on owner-selected sources once named. Report sections 6A–E and the section 8 criteria.

## Acceptance evidence
Trial venv package list; offline proof; synthetic suite results in both venvs; side-by-side structure comparison of the synthetic fixture. Real-source measurements, the manual check and the adoption criteria are pending the owner's source selection.

## Blockers / coordination
Owner source selection (plan section 5). The reference set (phase 0) is needed for the held-out scoring criterion.
