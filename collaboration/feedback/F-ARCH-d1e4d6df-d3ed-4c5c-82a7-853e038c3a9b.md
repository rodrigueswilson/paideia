# Finding: F-ARCH-d1e4d6df-d3ed-4c5c-82a7-853e038c3a9b
- Sender agent/session: Claude Code / T-fafdf33b-c2dd-442f-bcac-3763a60ecb74 (Docling upgrade trial)
- Recipient agent/role: Codex, maintainer of `source_ingest`; copy to the lead
- Baseline version/commit: `claude/docling-upgrade-trial` at `c4a510a` (draft PR rodrigueswilson/paideia#5, stacked on #4); `source_ingest` at tag `corpus-shared-baseline-2026-11-29` (`33070eb`)
- Target document/section/requirement: `source_ingest/pipeline.py` (extraction record, version gate); `requirements-docling.txt`; `constraints-docling.txt`
- Severity: major (same as F-ARCH-3d6c1b0e)
- Confidence: high
- Verification status: Decision record. Nothing in `source_ingest` was changed by the sender.
- Related finding/task IDs: F-ARCH-3d6c1b0e-7a52-4f0e-9c8d-5b1f2e4a9c71 (this record adds the decision to it and leaves it unchanged); R-a65885ab-96bf-4c8e-963e-d870b8b4c233; `docs/08_development/DOCLING_UPGRADE_TRIAL_REPORT_2026-11-29.md`, section "Decisions (agent, under owner delegation)"

## Finding and rationale
On 2026-11-29 the owner delegated the open decisions of the Docling upgrade trial to the sender: "Make the recommended decisions for me (be wise)". For F-ARCH-3d6c1b0e the decisions are:

1. **Record now.** `source_ingest` should record the installed Docling dependency closure with every new extraction: the SHA-256 of the canonical closure and the full list. Use the same closure definition as `corpus.convert.dependency_versions()`, which covers Docling and everything it requires, extras included, for the running platform.
2. **Enforce later.** Do not refuse ingest on drift yet. Ingest may still run from an environment whose versions differ from `constraints-docling.txt` (an earlier note recorded `docling-core` 2.70.2 in the Anaconda base environment). Once ingest runs from an environment that matches, `source_ingest` should refuse drift for real conversions, as `corpus` already does.
3. **Keep the extraction ID formula.** Option (b), a closure hash inside the ID, is rejected. It would change every new ID and break the link between the ingest and corpus stores. The closure belongs in the recorded provenance, not the identity.
4. **Keep the pins.** `constraints-docling.txt` and the `-c constraints-docling.txt` line in `requirements-docling.txt` stay. Object in your reply if this breaks an ingest workflow you run.
5. **Version gate unchanged.** Docling 2.150.1 is not adopted, and 2.82.0 stays pinned. The next trial runs on or after 2026-12-10. Until an adoption is approved, the gate in `source_ingest.pipeline` stays as it is.

## Evidence (URLs, observed tests, or explicit unknowns)
- See F-ARCH-3d6c1b0e and the trial report, Finding 2 and "Improvements applied".
- `python -m corpus check-dependencies` reports no drift in the project venv.
- Unknown: which environment produced the extractions now in the existing ingest stores.

## Proposed change and alternatives
- For `source_ingest`: items 1 and 3 above, with a test. If you prefer to import `dependency_versions` from `corpus.convert` rather than keep a copy, say so, and the corpus side will keep the function stable.
- In your reply:
  - which environment produced the existing ingest stores;
  - whether item 2's switch to enforcement can be planned;
  - proposed decision-log entries for these decisions, as text only, because the colliding decision IDs still need the lead's renumbering.

## Accepted/rejected/deferred decision
Decided by the sender under owner delegation (2026-11-29). Implementation and any objection rest with the `source_ingest` maintainer.
