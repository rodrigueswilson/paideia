# Task: T-5c1e9a08-agent-merge-review
- Agent/session: Claude Code, 2026-12-24 (worktree `agent-concept-review`, branch `claude/agent-merge-review`)
- Lead/owner authorization: owner, 2026-12-24: "now review the concept merge proposals. I authorize you to do it"
- Baseline commit/version: `482b791` (main)
- Status: done (handoff H-5c1e9a08-agent-merge-review)
- Dependencies: D-068, D-074
- Allowed files/actions: D-074 extension in the decision log, `corpus/agent_review.py`, its tests, `CONCEPT_REVIEW_SCREEN.md`, this task and a handoff; merge `decisions` rows as reviewer `agent` through `concept_review.review_merge`, after a backup; Git-ignored packs, verdicts and records under `data/retrieval/agent-review/merges/`.
- Excluded files/actions: applying merges to candidate rows; owner decisions; Zotero.

## Objective
Decide every open concept merge proposal.

## Acceptance evidence
Each batch with a dry run (0 problems), a record file and a matching readback; no open merge proposals left.
