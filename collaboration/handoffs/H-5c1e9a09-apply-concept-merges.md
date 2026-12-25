# Handoff: H-5c1e9a09-apply-concept-merges
- Agent/session: Claude Code, 2026-12-24 (worktree `agent-concept-review`, branch `claude/apply-concept-merges`)
- Recipient: owner
- Task IDs: T-5c1e9a09-apply-concept-merges
- Base and resulting revision: `2023920` (main) → this branch
- Status: **done**, merged (PR 48); highlights synced 2026-12-25.

## Work completed
- D-075: merges are resolved from the decisions on every read; the candidate rows are not rewritten, because they are rebuilt with each extraction run and the decisions are bound to their revisions (D-042).
- `corpus/concept_merging.py`: `resolve` (groups, kept concept, problems), `reviewed` (accepted concepts after merging, with other labels and the accepted quotes of all members), CLI `report` and `export`.
- Review screen: "Merged into …" on a merged concept, in the list and on its page; the kept concept lists what was merged into it.
- Highlights: comments name the kept concept.

## Results on the real store (read-only)
- 99 groups (83 pairs, 16 chains of 3 to 5); 120 concepts merged into another; 0 problems.
- Where reviewers named different keeps in a chain, the rule decided: e.g. "crosslinguistic influence" (more quotes, after a 2–2 tie) over "cross-linguistic influence"; "modals" over "modal auxiliaries".
- Export `data/retrieval/reviewed/reviewed-concepts-20261224.json`: 720 accepted concepts, 884 accepted quotes.
- Highlight plan `highlights-20261224-174354.json`, dry run: update 36 comments, nothing added or removed; not applied that day.
- Highlight sync, 2026-12-25, at the owner's request: a new plan, `highlights-20261225-151401.json`, had the same highlights as the one above. `sync --apply` updated 36 comments (no other field); readback 843 of 843 present, none different; a second dry run found nothing left to change. Record: `sync-20261225-151408.json`.
- Screen check on a second server (port 8771, read-only, stopped afterwards): CLI shows "Merged into crosslinguistic influence"; the kept page lists CLI and cross-linguistic influence.

## Checks actually performed
- `tests.test_corpus_concept_merging` (7), with the concept review and highlight suites: 45 OK, 1 skipped.
- Full suite `unittest discover -s tests`: OK (41 skipped).

## Next recommended actions
1. Done: the PR is merged. The review server was not running on 2026-12-25; its next start from the main checkout shows merged concepts.
2. Done 2026-12-25: the highlight sync (36 comment updates).
3. Later: show review state and merges in the concept graph.
