# Handoff: H-5c1e9a10-graph-reviews
- Agent/session: Claude Code, 2026-12-25 (worktree `admiring-morse-0f0e7b`, branch `claude/concept-graph-reviews`)
- Recipient: owner
- Task IDs: T-5c1e9a10-graph-reviews
- Base and resulting revision: `87701d0` (main) → this branch
- Status: **done**, pending merge of the PR.

## Work completed
- `corpus/concept_graph.py` reads concepts and quotes through `concept_review` and merges through `concept_merging`, so the graph and the review screen use the same statuses.
- A merged concept is no longer a node: the kept concept lists its label and shows its quotes, marked with the concept they came from. Its links move to the kept concept.
- When one quote contains another in the same source, an accepted quote is shown before one that is not, so a status always belongs to the quote shown.
- A rejected merge removes its "same" link. Rejected concepts are not used as heads of "narrower by label" links.
- Page: filters for open or deferred (on) and rejected (off); colour shows status, replacing the agent-only colour; search also finds merged labels. "Full definitions only" is now off by default, because it hid 313 of the 720 accepted concepts.

## Results on the real store (read-only)
- 1,113 concepts: 720 accepted (as in the D-075 export), 117 deferred, 3 open, 273 rejected; 101 merged labels listed; 44 sources.
- The 3 open ones are kept concepts without a quote of their own, so nobody has decided them.
- Against the page of 2026-12-20: 11 quotes fewer, each contained in or containing a quote still shown.
- Zotero links: 941 quotes open at their highlight, 384 at their page.
- Page rebuilt: `data/retrieval/concepts/concept_graph.html`; the old one is `concept_graph.pre-reviews-20261225.html`.

## Checks actually performed
- Browser: the page draws; 838 concepts by default, 720 with accepted only, 1,113 with rejected shown; panel, search and source list checked. Zotero links were not clicked.
- Full suite, run as four parallel parts: 397 tests, OK (41 skipped).

## Next recommended actions
1. Merge the PR.
2. Rebuild the page after each review session (command in `CONCEPT_REVIEW_SCREEN.md`).
