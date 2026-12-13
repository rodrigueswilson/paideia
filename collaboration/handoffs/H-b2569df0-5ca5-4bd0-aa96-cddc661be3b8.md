# Handoff: H-b2569df0-5ca5-4bd0-aa96-cddc661be3b8
- Agent/session: Codex / source-ingest dependency provenance, 2026-11-29
- Recipient: Lead and Docling trial branch
- Task IDs: T-912bb984-58b2-4b1c-978c-d97778e33ab4
- Base and resulting revision: `33070eb` to the commit containing this handoff.
- Status: completed

## Work completed
Added source-ingest dependency closure recording for new extractions, with canonical JSON and SHA-256 in an additive table. Copied the corpus traversal because corpus is absent on this branch. Kept the 2.82.0 gate and extraction ID formula.

## Files changed
`source_ingest/dependencies.py`, `source_ingest/pipeline.py`, `tests/test_source_ingest.py`, the two original feedback records, this task, reply and handoff.

## Checks actually performed and results
Full unittest suite: 58 tests, five skipped, passed. Read-only closure comparison with corpus: identical 95 packages. Project venv versus constraints: zero drift. Read-only inspection of available store schemas: no legacy environment or dependency field. No existing store was modified.

## Unresolved issues / feedback IDs
F-ARCH-3d6c1b0e-7a52-4f0e-9c8d-5b1f2e4a9c71 and F-ARCH-d1e4d6df-d3ed-4c5c-82a7-853e038c3a9b: legacy environment unknown; enforcement deferred; decision IDs await lead.

## Next recommended actions
Run a controlled real ingest from the constrained project venv, then consider drift refusal as a separate change.
