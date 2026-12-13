# Docling upgrade trial plan

Status: **Proposed**, 2026-11-29. Not an approved decision. Running the trial needs the owner approvals listed in section 7, under open decision O3 (dependencies) of the extraction pipeline redesign. Adopting a new version is a separate decision after the trial.

## 1. Why

Paideia pins Docling 2.82.0 (released 2026-03-25). PyPI lists 72 later releases, up to 2.154.0 (2026-11-26). The pipeline's yield depends on Docling's layout output: headings, reading order, furniture detection and paragraph splits at page breaks all come from it. A newer version may improve these, but it may also change them in ways that break locators. The project's reuse policy requires a review of the exact version, its license, dependencies, security and maintenance before adoption. The new phase 1 corpus store and scorer make it possible to measure the difference rather than guess.

## 2. What is already known

Checked on 2026-11-29 from PyPI metadata only. No upstream changelog, license file or code was read, and nothing was installed.

| | Pinned 2.82.0 | Candidate 2.150.1 | Latest 2.154.0 |
|---|---|---|---|
| Released | 2026-03-25 | 2026-11-14 | 2026-11-26 |
| License (PyPI metadata) | MIT | MIT | MIT |
| Python | ≥3.10, <4 | ≥3.10, <4 | ≥3.10, <4 |
| Packaging | one package | meta-package over `docling-slim[standard]` (split began at 2.83.0) | same |
| `docling-ibm-models` (layout models) | ≥3.12 (venv has 3.15.0) | ≥4.0.2, <5 | ≥4.0.2, <5 |
| `docling-parse` (PDF text) | ≥5.3.2 (venv has 5.11.0) | ≥7.22.2, <8 | ≥7.28.0, <8 |
| `docling-core` | ≥2.70 | ≥2.106 | ≥2.108 |

Consequences:

- The layout model package moves from major version 3 to 4, and the PDF parser from 5 to 7. Layout output and character offsets should be expected to change, and new model weights will be needed.
- The `docling-slim` extras include remote-model and service-client options (`models-remote`, `service-client`, `tritonclient`, `httpx`, `websockets`). The local-only setting `enable_remote_services=False` must be shown to still hold.
- Every extraction ID contains the Docling version, so every re-extracted source gets a new extraction ID, and new node and sentence IDs. Old extractions are kept, not overwritten.

**Candidate choice:** 2.150.1, the newest release at least 14 days old when the trial starts. This plan proposes that rule so a release has had two weeks for regressions to be reported and patched; it is not an existing project rule. If the trial starts later, take the newest release that is at least 14 days old on the start date, and update this table.

## 3. Scope

In scope: PDF conversion with the existing settings (`source_ingest.pipeline.OPTIONS`: no OCR, table structure on, no picture models, no remote services, no external plugins), on owner-selected sources, compared with 2.82.0.

Out of scope: OCR, picture description or classification, VLM pipelines, other input formats, remote or served models, and any change to the production stores or to `requirements-docling.txt` during the trial.

## 4. Setup (isolated; nothing existing changes)

1. **Separate environment.** Create a trial venv next to the project venv, for example `.venv-docling-trial`, and install the candidate with the other pins. The project venv stays on 2.82.0, so the normal suite and all production commands are unaffected. The trial venv takes several GB of disk, because it repeats the PyTorch stack.
2. **Model weights.** Download the layout and table models the candidate needs, once, with Docling's own model download tool. This fetches public model files from Hugging Face. It sends no source material. After that, conversions run with the existing offline settings (`HF_HUB_OFFLINE=1`).
3. **Version gate.** `source_ingest` and `corpus/convert.py` refuse every version other than 2.82.0. Add a trial-only override to `corpus/convert.py`: an explicit `--docling-trial-version X` flag that is accepted only if X equals the installed version, recorded in `runs` and in the extraction settings. `source_ingest` stays unchanged during the trial.
4. **Trial stores.** One new corpus store per arm, under `data/docling-trial/`: `pinned.sqlite` (2.82.0) and `candidate.sqlite` (2.150.1). Both are built from the same PDFs with the same manifests, book manifests and folio plans. No existing store is written.
5. **Offline proof.** Run each candidate conversion in a harness that disables outbound network connections in the process (for example by patching `socket.socket.connect` to raise) and that fails the run if anything tries to connect. Record the result.

## 5. Sources and reference data

- **Synthetic first:** run the existing synthetic suite (`tests/test_corpus*.py`, `tests/test_source_ingest.py`) in the trial venv. Tests that assert the version string are expected to fail on the gate and are listed, not edited.
- **Owner-selected real sources** (5 to 8, chosen by the owner, read locally only), covering:
  - a textbook chapter with paragraphs that continue across pages and numbered headings;
  - a book with printed folios and a reviewed folio plan;
  - a journal article with a reference list and author–year citations;
  - a two-column layout;
  - a chapter with tables, figures with captions, and footnotes;
  - at least one source with existing reviewed claims.
- **Reference set:** the phase 0 reference set (25 frozen editorial targets and the 10-target held-back set) if it is ready by then. Its supporting spans must be stored as quotes, not sentence IDs, so the same set scores both arms even though IDs differ.

## 6. Measurements

All computed from the two trial stores, or by the existing `corpus` commands. A small `corpus compare-extractions` command would report sections A and B side by side; it is part of the trial work, not of phase 1.

**A. Structure (per source, both arms)**
- Node counts by label; furniture nodes; nodes outside reading order.
- Headings found, and their depth distribution; share of headings whose depth comes from numbering vs. from Docling.
- Multi-page nodes; paragraphs split at page breaks and rejoined by the sentence stage.
- Sentences; sentences crossing a page; share with `page_basis = charspan`.
- Text agreement: share of pinned-arm sentences found verbatim (after normalization) in the candidate arm, and the reverse. List every sentence present in only one arm.

**B. Cost**
- Conversion wall time per page and peak memory, on the owner's machine, same settings, three runs per source.

**C. Locators and scoring**
- `python -m corpus align` of every existing claim-candidate run against each arm: alignment rate, and the claims that resolve in one arm only.
- `python -m corpus score --split held_out --record` with the existing method's candidates against each arm. With fixed candidates, differences show up in span alignment and support.

**D. Manual check against the original pages**
- For 20 sampled differences from A (headings, furniture, page-crossing paragraphs, tables, reading order), the reviewer opens the original PDF page and records which arm is correct, or neither. Differences are sampled at random, stratified by type, and the sample seed is recorded.

**E. Dependency review (REUSE_POLICY)**
- License text of `docling`, `docling-slim`, `docling-core`, `docling-ibm-models`, `docling-parse`, and the model weights' licenses on their model cards.
- Diff of the full installed package list (`pip freeze`) between the two venvs: new, removed and major-version changes, with a note for every new network-capable or native package.
- Known vulnerabilities for the new set (for example `pip-audit`, if the owner approves installing it in the trial venv).
- Maintenance: release cadence and open issues relevant to PDF layout, from the upstream repository.

## 7. Owner approvals needed before the trial

1. Run the trial under O3 as scoped here.
2. Install the candidate in a separate venv, and download its public model weights.
3. Choose the 5–8 sources, and allow them to be converted locally into `data/docling-trial/`.
4. Allow the small `corpus` changes in section 4.3 and section 6 on a trial branch.
5. Optionally, install `pip-audit` in the trial venv.

## 8. Adoption criteria

Recommend adoption only if all of these hold:

1. The offline proof passes for every candidate conversion.
2. The license and dependency review finds no blocker.
3. Locator alignment of existing claims (C) does not drop. Every claim that no longer resolves is listed with a reason.
4. In the manual check (D), the candidate is correct at least as often as the pinned version, and is not worse for page-crossing paragraphs or furniture.
5. Held-out span alignment and support (C) are not lower than with the pinned version.
6. Median conversion time per page is at most 1.5× the pinned version, unless the owner accepts more for better structure.

If the candidate is better on structure but criterion 3 fails, recommend keeping 2.82.0 for sources with reviewed claims and using the candidate for new sources only. This is a supported mix, because extractions are per version.

## 9. If adopted (a separate change after owner approval)

- One coordinated change: `requirements-docling.txt`, the version gate in `source_ingest.pipeline` (Codex's module, so Codex makes or approves that edit), and `corpus/convert.py`.
- Existing extractions and their claims keep their IDs and stay readable. Selected sources are re-extracted into new extractions. Claims move to the new extraction only after their locators resolve there, and each move is recorded.
- The lead records the decision in the decision log, after the D-016 to D-024 renumbering.

## 10. Rollback and cleanup

Nothing in production changes during the trial. Rollback is deleting the trial venv, the trial stores and the downloaded candidate model weights. The trial report keeps only aggregate metrics, source hashes and difference counts, with no source text, so it can be shared under the repository's privacy rules. Per-sentence differences stay in `data/docling-trial/`.

## 11. Output

A dated report, `docs/08_development/DOCLING_UPGRADE_TRIAL_REPORT_<date>.md`, with sections 6A–E, the criteria in section 8 marked pass or fail, a recommendation, and the hashes of the reference set and trial stores. Each scored run is also recorded in the `runs` table of its trial store.
