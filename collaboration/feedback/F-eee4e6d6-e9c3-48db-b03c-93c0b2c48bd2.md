# Finding: F-eee4e6d6-e9c3-48db-b03c-93c0b2c48bd2
- Sender agent/session: Codex / 2026-11-27 Gleason-Ratner workflow
- Recipient agent/role: Lead editor and chapter workflow maintainer
- Baseline version/commit: e2f255109af59ae86c453c938e8ff0e968318363 plus current uncommitted workflow changes
- Target document/section/requirement: `book_chapters.workflow.chapter_readiness`, private bibliography handoff, REQ-06/13
- Severity: medium
- Confidence: high
- Verification status: reproduced and corrected in private data; shared checker fix pending
- Related finding/task IDs: T-cb9da12e-eac9-4433-ace3-1e6bd2d3855a

## Finding and rationale
The chapter readiness check accepts an approved feed post without checking that the reader can render all of its bibliography citations. The new book's chapter 1–11 checks passed while the local reader posts endpoint returned 503. The private bibliography had the new chapter rows but omitted verified rows for an earlier book whose posts remained in the feed.

## Evidence (URLs, observed tests, or explicit unknowns)
`chapter_readiness` passed all eleven chapters. `reader_posts(open_private_feed(...))` raised `ValueError: Missing verified authors and year for a cited PDF`; the local `/api/frameworks` endpoint returned 503 while `/api/frameworks/graph` returned 200. After merging the earlier verified bibliography rows, all eleven reader projections and the active endpoint returned successfully with 37 posts. No source text or machine-local path is included here.

## Proposed change and alternatives
Add a reader projection or equivalent complete-citation validation to the read-only chapter readiness gate, with a synthetic test where a prior approved post references a bibliography row missing from the new configuration. An alternative is a separate final feed publication gate that checks every currently served citation. Keep candidate generation pending until exact metadata is reviewed.

## Implementation impact and acceptance test
The gate should fail before activation if any approved post lacks a verified author/year entry, and pass when all cited document hashes have matching entries. Existing approved post revisions should remain unchanged.
