# Finding: F-53bfbdb6-b5ea-468c-a826-2af62fafacf7
- Sender agent/session: Codex / 2026-11-27 Gleason-Ratner workflow
- Recipient agent/role: Lead editor and Anki evidence handoff maintainer
- Baseline version/commit: e2f255109af59ae86c453c938e8ff0e968318363 plus current uncommitted workflow changes
- Target document/section/requirement: `paideia_pilot.expansion_handoff`, D-022/REQ-05
- Severity: high for the later live handoff
- Confidence: high from code inspection; no live application attempted
- Verification status: design incompatibility identified, implementation remedy pending
- Related finding/task IDs: T-cb9da12e-eac9-4433-ace3-1e6bd2d3855a

## Finding and rationale
The current expansion handoff requires the configured proposal-note set to equal one preview batch and its reviewed material to supply distinct definition and example statements for every concept. The active private graph has the prior unapproved 25 proposals plus eleven new chapter proposals. Each new chapter card carries one reviewed factual claim; source or illustrative examples are profile content rather than separate Anki claim statements. Directly running the current handoff for the new eleven-card batch would fail its proposal-set and material checks. The prior 25-card handoff likewise needs its original scoped configuration, since the active graph now has 36 proposals.

## Evidence (URLs, observed tests, or explicit unknowns)
Code inspection found the exact proposal-set equality in `rebind`, two-statement construction in `reviewed_material`, and a final assertion that no proposals remain. The new combined batch rehearsed eleven edits, while active graph readback shows 36 proposals. No live Anki mutation or handoff trial was performed.

## Proposed change and alternatives
Before any live application, develop and test a scoped handoff that replaces only the approved proposal IDs and preserves other proposals, accepts one-claim concepts with separately labeled examples, and verifies unchanged scheduling and approved post text. Alternatively, apply the prior 25 using its preserved pre-book configuration after exact approval, then rebuild the new eleven proposals and their evidence on the resulting live baseline before seeking separate live application.

## Implementation impact and acceptance test
Synthetic tests should cover sequential approval of the prior and new batches, preservation of unrelated proposals, exact card/claim/post bindings, and stale collection rejection. Keep both D-022 approvals separate and require fresh current-collection rehearsal for each.
