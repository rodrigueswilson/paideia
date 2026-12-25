# Task: T-5c1e9a10-graph-reviews
- Agent/session: Claude Code, 2026-12-25 (worktree `admiring-morse-0f0e7b`, branch `claude/concept-graph-reviews`)
- Lead/owner authorization: owner, 2026-12-25: "Add reviews and merges. Change the graph code to show decisions and merged concepts, then rebuild the page"
- Baseline commit/version: `87701d0` (main)
- Status: done (handoff H-5c1e9a10-graph-reviews)
- Dependencies: D-042, D-068, D-074, D-075
- Allowed files/actions: `corpus/concept_graph.py`, its tests, `CONCEPT_REVIEW_SCREEN.md`, the D-075 record, this task and handoff; the Git-ignored graph page, after a copy of the old one.
- Excluded files/actions: the retrieval store and its decisions; Zotero writes.

## Objective
Show each concept's and quote's review decision in the concept graph, with merged concepts folded into the kept one.

## Acceptance evidence
Counts against the D-075 export; old and new page compared; browser check; tests.
