# Finding: F-ARCH-3d6c1b0e-7a52-4f0e-9c8d-5b1f2e4a9c71
- Sender agent/session: Claude Code / T-fafdf33b-c2dd-442f-bcac-3763a60ecb74 (Docling upgrade trial)
- Recipient agent/role: Codex, maintainer of `source_ingest`; copy to the lead
- Baseline version/commit: `claude/docling-upgrade-trial` after `b75f495`; `source_ingest` as of tag `corpus-shared-baseline-2026-11-29` (`33070eb`)
- Target document/section/requirement: `source_ingest/pipeline.py` (version gate, extraction ID, settings record); `requirements-docling.txt`; `constraints-docling.txt` (new)
- Severity: major (extractions with the same ID can differ in structure)
- Confidence: high for the observation; medium for the best fix, which is the maintainer's call
- Verification status: Observed on a synthetic PDF and six local real sources; trial report section "Improvements applied". No `source_ingest` file was changed.
- Related finding/task IDs: F-ARCH-c7f6f1aa-2d11-42fa-8e0a-698dc5cc0c00; R-a65885ab-96bf-4c8e-963e-d870b8b4c233; `docs/08_development/DOCLING_UPGRADE_TRIAL_REPORT_2026-11-29.md` (Finding 2)

## Finding and rationale
The extraction ID is `stable_id(document_sha256, "docling", docling_version, settings_json)`. It names only Docling's own version. The same Docling 2.82.0 with different `docling-core`, `docling-parse`, `docling-ibm-models` and `torch` versions produced different structure for the same synthetic PDF: one paragraph came out as two nodes in one environment and as one node in the other. Two stores can therefore hold different extractions under one ID. `requirements-docling.txt` pinned only `docling`.

With the owner's approval (2026-11-29: "Apply the improvements your excellent work suggests"), the corpus side now does the following:
- `constraints-docling.txt` holds the 95-package closure of Docling 2.82.0, extras included, captured from the project venv (Python 3.12, Windows). `requirements-docling.txt` gained one line, `-c constraints-docling.txt`. Nothing else in it changed.
- `corpus` records the installed closure with each conversion it runs (`extractions.dependencies_json`). It refuses a real pinned conversion whose closure differs from the constraints file. `python -m corpus check-dependencies` reports any drift.
- The extraction ID formula is unchanged, so `corpus` and `source_ingest` still give the same PDF the same ID.

## Evidence (URLs, observed tests, or explicit unknowns)
- The trial report, Finding 2, names both environments and their package versions.
- In the project venv, `python -m corpus check-dependencies` reports no drift. In the trial venv it reports drift, as expected.
- Unknown: which environment produced the extractions already in the existing ingest stores. An earlier adoption note records `docling-core` 2.70.2 in the Anaconda base environment, which differs from the constraints file.

## Proposed change and alternatives
Requests for the maintainer; the owner and lead decide.
1. Have `source_ingest` record the installed closure, or at least its SHA-256, with each extraction (for example in the stored settings or a new column). Then a store shows which environment produced it.
2. Choose one of these:
   - (a) Refuse to ingest when the closure differs from `constraints-docling.txt`, as `corpus` now does.
   - (b) Include a hash of the closure in the extraction ID. This changes every new ID, and `corpus` would follow the shared formula.
   - (c) Record only, and leave enforcement to the install step.
3. Decide whether to keep or remove the new `-c constraints-docling.txt` line in `requirements-docling.txt`. It is the only change to a shared install file.
4. If the owner later adopts 2.150.1 (plan section 9), capture and review its own constraints file in the same change as the version gate.

## Accepted/rejected/deferred decision
Pending (maintainer and lead).
