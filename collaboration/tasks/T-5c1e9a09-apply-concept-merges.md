# Task: T-5c1e9a09-apply-concept-merges
- Agent/session: Claude Code, 2026-12-24 (worktree `agent-concept-review`, branch `claude/apply-concept-merges`)
- Lead/owner authorization: owner, 2026-12-24: "Apply the recorded merges to the concepts"
- Baseline commit/version: `2023920` (main)
- Status: done (handoff H-5c1e9a09-apply-concept-merges)
- Dependencies: D-042, D-068, D-069, D-074
- Allowed files/actions: `corpus/concept_merging.py` (new), the review screen and highlight label, tests, D-075, `CONCEPT_REVIEW_SCREEN.md`, this task and handoff; a Git-ignored export and highlight plan under `data/retrieval/`.
- Excluded files/actions: rewriting candidate rows; new decisions; Zotero writes (the sync waits for the owner, D-073); the concept graph.

## Objective
Make the recorded merges take effect: one concept per merge group wherever reviewed concepts are read.

## Acceptance evidence
Groups and problems reported on the real store; screen check; highlight dry run; tests.
