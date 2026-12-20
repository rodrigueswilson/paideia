# Handoff: H-5c2e81d4-concept-review-screen
- Agent/session: Claude Code, 2026-12-20 (worktree `priceless-leavitt-4cd469`)
- Recipient: owner; the next retrieval/graph session
- Base: `main` at `4138693`, branch `claude/concept-review-screen`
- Status: built and tested on a copy of the store. No decision has been written to the real store.

## Work completed
- **Owner request:** "build the concept review screen". Asked about placement, the owner chose a separate small server over D-030's existing app. This is recorded as **D-068**, which amends D-030's placement for concept review.
- `corpus/concept_review.py` holds the review rules. It is the only writer of concept `decisions` rows, and each row is bound to the exact revision shown.
  - Concepts can be accepted, rejected with a reason code, or deferred; quotes accepted or rejected; merges merged (naming the kept concept), rejected or deferred.
  - A stale revision is refused. Accepting a concept needs an accepted quote.
  - Review state is derived from the latest decision on the current revision. Candidate rows are never changed.
  - When the local pipeline and the agent found the same quote, it is shown once, and one choice records a decision for each copy.
- `corpus/concept_review_server.py` is the loopback server, with no scripts.
  - Security: exact Host, exact Origin on POST, a per-process CSRF token, a strict CSP, a body limit and quiet logs. The Referrer-Policy is `same-origin`, because `no-referrer` made browsers post `Origin: null`; that was found in the browser test.
  - It backs up the store once a day before writing.
  - It adds "Open in Zotero at this page" links through read-only local API calls. All 44 sources got a link. Every Zotero PDF was relabelled after ingest (D-066), so links come from the page-count fallback, and the page says so.
- `docs/08_development/CONCEPT_REVIEW_SCREEN.md` is the usage guide. D-068 is in the decision log.

## Checks actually performed and results
- `tests/test_corpus_concept_review.py` has 10 tests on a synthetic store, covering:
  - the queue order and the merged display of duplicate quotes;
  - accept needing a quote, with nothing written on refusal;
  - stale revisions, and a changed concept reopening;
  - reject reasons, a definition from another concept, the merge scope and the kept concept;
  - the server's Host, Origin and token checks, CSP and Referrer-Policy;
  - a form accept with its redirect.
- **Full suite:** 307 tests, OK (7 skipped).
- **Browser run against a scratch copy of the store:**
  - the list showed 1,168 open concepts and 177 merges;
  - accepting "cognates" wrote one definition decision and one concept decision, with the time taken, and moved on to "interlanguage";
  - merging BP into Brazilian Portuguese wrote a merge decision and moved on to the next pair;
  - `concepts.status` stayed `candidate`.
- The real store was opened read-only only. No Zotero writes.

## Unresolved issues
- **Merges are not applied.** Accepted merges are only recorded. Applying them, by moving definitions and aliases to the kept concept as new revisions, needs its own step.
- **Graph shows candidates.** The concept graph page still shows every concept as `candidate`.
- **Zotero page fallback.** Every link comes from the page-count fallback. A Zotero copy whose pages were changed, not only relabelled, would still match on page count. The D-066 relabel kept the pages, but the link is a convenience, not a check.
- **No audit sampling** (proposal A2, item 6) and no reviewer-agreement measure.
- **D-034 is still open** for the agent results.
