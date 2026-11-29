# Task: T-fafdf33b-c2dd-442f-bcac-3763a60ecb74
- Agent/session: Claude Code / 2026-11-29 Docling upgrade trial (branch `claude/docling-upgrade-trial`)
- Lead/owner authorization: Owner, 2026-11-29: "I approve the trial; start it", for `docs/08_development/DOCLING_UPGRADE_TRIAL_PLAN_2026-11-29.md` (Proposed). This covers plan section 7, items 1 (run the trial under O3), 2 (separate venv and public model weights) and 4 (trial-only `corpus` changes on a trial branch). Item 3: the owner delegated the choice of real sources to the agent (2026-11-29: "Please do the test yourself, choose the ones it seem to you more representative"); six sources were chosen to cover plan section 5 and read locally only. Item 5 (`pip-audit`) is optional and not taken without a separate yes. The approval covers the trial, not adoption. Owner, 2026-11-29: "Apply the improvements your excellent work suggests" authorizes the report's three improvements: span repair in `corpus`, full dependency pins (`constraints-docling.txt`, plus one `-c` line in `requirements-docling.txt`) with recording and enforcement in `corpus`, and typographic quote alignment.
- Baseline commit/version: `002439f` on `claude/pipeline-phase1-corpus-2205da`.
- Status: in_progress (synthetic and real-source stages complete; improvements applied and re-measured; held-out scoring waits for the phase 0 reference set; adoption awaits owner approval and `source_ingest` coordination)
- Dependencies: Docling 2.82.0 (pinned, project venv); candidate Docling 2.150.1 in a separate venv outside every repository.
- Allowed files/actions: trial venv; candidate model weights from Hugging Face into the local model cache; `corpus/` trial-only changes (version override, offline harness, extraction comparison) with tests; synthetic conversions; trial records and report under `docs/08_development` and `collaboration`.
- Excluded files/actions: no change to `requirements.txt`, `source_ingest`, `book_chapters`, `anki_evidence`, `concept_graph`, `paideia_pilot`, the project venv or any existing store; no writes to Zotero, Anki or any existing store (real-source PDFs, manifests and claim files read only; trial stores only under the Git-ignored `data/docling-trial/`); no decision log or requirements edits; no adoption.

## Objective
Run the trial in the plan on synthetic material now, and on owner-selected sources once named. Report sections 6A–E and the section 8 criteria.

## Acceptance evidence
Trial venv package list; offline proof; synthetic suite results in both venvs; side-by-side structure comparison of the synthetic fixture. Real-source stage on six sources: structure, cost, locator and manual-check results and the section 8 assessment in `docs/08_development/DOCLING_UPGRADE_TRIAL_REPORT_2026-11-29.md` (aggregate only; per-sentence differences kept in private files outside Git). Improvements re-measured on copies of the trial stores: 4,247 of 4,247 matched sentences with identical pages; 24 of 24 held-out quotes aligned in both arms on the same pages. 84 tests OK in the project venv.

## Blockers / coordination
The reference set (phase 0) is needed for the held-out scoring criterion. Adoption needs held-out scoring, owner approval (plan section 9) and the `source_ingest` maintainer's answer to F-ARCH-3d6c1b0e-7a52-4f0e-9c8d-5b1f2e4a9c71.
