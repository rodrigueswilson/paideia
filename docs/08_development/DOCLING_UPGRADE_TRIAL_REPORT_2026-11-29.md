# Docling upgrade trial: interim report (synthetic stage)

Status: **interim**, 2026-11-29. Plan: `DOCLING_UPGRADE_TRIAL_PLAN_2026-11-29.md` (Proposed; trial approved by the owner on 2026-11-29). Task: T-fafdf33b-c2dd-442f-bcac-3763a60ecb74. Branch: `claude/docling-upgrade-trial`.

Only the synthetic stage has run. No real PDF, `data/`, Zotero or Anki material was read, because the owner has not yet chosen the trial sources (plan section 5). Nothing here is a recommendation to adopt; the section 8 criteria need the real sources.

Arms: **pinned** Docling 2.82.0 in the project venv, and **candidate** Docling 2.150.1 in a separate venv outside every repository. Both use `source_ingest.pipeline.OPTIONS` unchanged. Input: the synthetic two-page PDF in `tests/fixtures/corpus_synthetic.py` (SHA-256 `6894f86a…bc870`).

## Setup performed

- Candidate venv created from the same base Python (3.12.3); installed `docling==2.150.1` and `pypdf==7.1.1`.
- Model weights downloaded with `docling-tools models download layout tableformer`: public files from Hugging Face into a new local Docling model cache (three model folders), plus one new Hugging Face cache entry (`docling-layout-heron-onnx`). No source material was sent anywhere.
- Trial-only `corpus` changes (plan section 4.3 and 6):
  - `--docling-trial-version`, accepted only when it equals the installed version, and recorded in the run parameters;
  - an offline guard that blocks host-name resolution and IP connections during model loading and conversion, and fails the run on any attempt;
  - `compare-extractions` (counts only; differing sentences go to a private file) and `time-conversion` (repeated guarded runs, nothing stored).
  - New tests in `tests/test_corpus_trial.py`.
- The guard now applies to every `corpus` conversion, including pinned ones.

## Results

### Offline proof
Both arms converted with **0 network attempts** under the guard, including model loading.

### Synthetic test suite
- Project venv (pinned): 71 tests OK, 5 skipped.
- Candidate venv: 70 OK, 5 skipped, 1 error. The error is `source_ingest`'s version gate refusing 2.150.1 in `test_import_from_ingest_store_matches_direct_build`. This was expected (plan section 5), and the gate was not changed.

### 6A Structure (synthetic PDF)

| Measure | 2.82.0 | 2.150.1 |
|---|---|---|
| Nodes (header/footer/heading/text) | 10 (2/2/3/3) | 10 (2/2/3/3) |
| Furniture / outside reading order | 4 / 0 | 4 / 0 |
| Headings and depths | 3 (1 at depth 1, 2 at depth 2) | same |
| Paragraph merged across the page break | yes, one node | yes, one node |
| Sentences | 8 | 8 |
| Sentence text agreement | 8/8 identical both ways | |
| Sentences attributed to two pages | **1** | **4** |
| Sentence pages from character spans | 4 of 8 | **0 of 8** |

**Finding 1: page attribution regression in page-crossing paragraphs.** 2.150.1 now removes the line-wrap hyphen itself when it merges a paragraph across a page break ("learn- ing" becomes "learning"). Its per-page character spans still count the two removed characters, so they no longer match the node text: the page-2 span ends at 375 in a 373-character text. `corpus` refuses spans that do not match the text and falls back to the node's page range. As a result, the three sentences that lie wholly on page 1 of that paragraph are attributed to pages 1–2. With 2.82.0 their pages are exact. For citations this matters: a claim would cite one page too many. A corpus-side mitigation could be tested, for example by locating each provenance segment in the page's own text, but it is not implemented.

**Finding 2: pinning `docling` alone does not reproduce extraction.** The frozen fixture export was produced by the same Docling 2.82.0 in another local environment (`docling-core` 2.70.2, `docling-parse` 5.6.2, `docling-ibm-models` 3.13.0, `torch` 2.5.1). There, the same paragraph came out as **two** nodes split at the page break. In the project venv (`docling-core` 2.108.0, `docling-parse` 5.11.0, `docling-ibm-models` 3.15.0, `torch` 2.15.0) it is **one** node. `requirements-docling.txt` pins only `docling`, so a fresh install today already produces different structure than an older one, with the same extraction ID, because the ID covers only the Docling version and settings. Recommendation for the owner and lead: pin the full resolved set (a constraints or lock file) for extraction, and consider adding the versions of `docling-core`, `docling-parse` and `docling-ibm-models` to the recorded settings. This affects `source_ingest` as well, so it is a coordination item, not a trial change.

### 6B Cost (synthetic PDF, 2 pages, 3 guarded runs, one converter)

| | 2.82.0 | 2.150.1 |
|---|---|---|
| First run (includes model loading) | 1.3 s | 4.0 s |
| Later runs, median per page | 0.42 s | 0.45 s |
| Peak memory of the process | 1.07 GB | 1.13 GB |

Two pages are too few to judge speed; the real sources decide criterion 6.

### 6C Locators and scoring
Not run: needs the owner's sources, existing claim runs and the reference set.

### 6D Manual check against original pages
Not run: needs the owner's sources.

### 6E Dependency review (partial)
- **New packages:** `docling-slim`, `httpx`, `httpcore`, `httpx2`, `httpcore2`, `h11`, `anyio`, `websockets`, `truststore`, `hf-xet`, `langcodes`, `mail-parser`, `python-oxmsg`, `olefile`. Removed: `jsonlines`. Several of the new packages are network clients (`httpx`, `httpx2`, `websockets`, `hf-xet`). The offline guard shows they are not used during conversion with these settings.
- **Major-version changes:** `docling-ibm-models` 3.15 → 4.0.5, `docling-parse` 5.11 → 7.28, `huggingface-hub` 0.36 → 2.5, `transformers` 4.57 → 5.24, `pillow` 12.3 → 13.0. Minor: `tokenizers`, `typer`.
- **Licenses (from installed metadata and license files):** Docling packages are MIT; `transformers`, `huggingface-hub`, `hf-xet` and `mail-parser` are Apache-2.0; `httpx`, `httpcore`, `websockets` and `olefile` are BSD; `torch` is Apache-2.0 plus permissive components. Model cards: the layout models are Apache-2.0, and the table-structure models (`docling-models`) are CDLA-Permissive-2.0. No copyleft license was found. The upstream license texts were not compared with these metadata fields line by line.
- **Vulnerability scan:** not run; `pip-audit` needs the separate approval in plan section 7, item 5.
- **Maintenance:** about 70 releases in 8 months (2.82.0 on 2026-03-25 to 2.154.0 on 2026-11-26), which is active but fast-moving. Upstream issues were not reviewed.

## What is needed to continue

1. The owner names 5–8 sources (plan section 5). For each: the PDF or Zotero item, and, where they exist, its source manifest, book manifest and folio plan.
2. The reference set, for the held-out scoring criterion.
3. Optional: approval to install `pip-audit` in the candidate venv.

## Cleanup when the trial ends

Delete the candidate venv (its location is in the private session notes, outside the repository), the trial stores, the local Docling model cache (`.cache/docling/models` in the user profile; it did not exist before the trial's download), and the Hugging Face cache entry `models--docling-project--docling-layout-heron-onnx`, which the download added. The other Hugging Face cache entries predate the trial and are used by the pinned version, so they stay.
