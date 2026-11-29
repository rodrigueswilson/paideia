# Docling upgrade trial: report

Status: **complete; Docling 2.154.0 adopted** in `corpus`, `source_ingest` and the shared project venv, 2026-11-29. Plan: `DOCLING_UPGRADE_TRIAL_PLAN_2026-11-29.md` (Proposed; trial approved by the owner on 2026-11-29). Task: T-fafdf33b-c2dd-442f-bcac-3763a60ecb74. Branch: `claude/docling-upgrade-trial`.

Both stages have run: the synthetic stage, and a real-source stage on six sources that the agent chose under the owner's instruction (2026-11-29: "Please do the test yourself, choose the ones it seem to you more representative"). Real sources were read locally only. Their stores, per-sentence differences and page images stay in the Git-ignored `data/docling-trial/` folder and the session scratchpad. This report keeps aggregate counts, labels and document hashes only, with no source text or titles. Held-out scoring (criterion 5) was run later the same day, once the reference set existed. The recommendation is in "Improvements applied, and the criteria after them" below; it is not an adoption decision.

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

## Synthetic-stage results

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

### 6E Dependency review (partial)
- **New packages:** `docling-slim`, `httpx`, `httpcore`, `httpx2`, `httpcore2`, `h11`, `anyio`, `websockets`, `truststore`, `hf-xet`, `langcodes`, `mail-parser`, `python-oxmsg`, `olefile`. Removed: `jsonlines`. Several of the new packages are network clients (`httpx`, `httpx2`, `websockets`, `hf-xet`). The offline guard shows they are not used during conversion with these settings.
- **Major-version changes:** `docling-ibm-models` 3.15 → 4.0.5, `docling-parse` 5.11 → 7.28, `huggingface-hub` 0.36 → 2.5, `transformers` 4.57 → 5.24, `pillow` 12.3 → 13.0. Minor: `tokenizers`, `typer`.
- **Licenses (from installed metadata and license files):** Docling packages are MIT; `transformers`, `huggingface-hub`, `hf-xet` and `mail-parser` are Apache-2.0; `httpx`, `httpcore`, `websockets` and `olefile` are BSD; `torch` is Apache-2.0 plus permissive components. Model cards: the layout models are Apache-2.0, and the table-structure models (`docling-models`) are CDLA-Permissive-2.0. No copyleft license was found. The upstream license texts were not compared with these metadata fields line by line.
- **Vulnerability scan:** not run; `pip-audit` needs the separate approval in plan section 7, item 5.
- **Maintenance:** about 70 releases in 8 months (2.82.0 on 2026-03-25 to 2.154.0 on 2026-11-26), which is active but fast-moving. Upstream issues were not reviewed.

## Real-source stage

### Sources (chosen to cover plan section 5)

| Label | Kind | Pages | SHA-256 | Covers |
|---|---|---|---|---|
| S1 | Textbook chapter (bookSection) | 38 | `b64f904b…5064e` | Book manifest, reviewed folio plan (37 of 38 pages), existing reviewed claims and 24 held-out claim candidates |
| S2 | Textbook chapter, same book | 30 | `ad5a7655…9b8bf` | Book manifest, reviewed folio plan, figures with captions, margin labels, one numbered heading |
| S3 | Journal article | 19 | `6025831b…69e2a` | Author–year citations, long reference list |
| S4 | Practitioner journal article | 12 | `8d53ced7…2390b` | Two-column magazine layout, sidebars, figures, a table, running footers |
| S5 | Edited-book chapter | 18 | `d21efc2d…9aee4` | Printed folios from the manifest offset, footnotes, many paragraphs that cross pages |
| S6 | Journal article | 9 | `37cf4126…3c8e6` | Notes, a key-value block, figures, short reference list |

Each arm built its own store per source (`corpus build` with the source's approved `source_ingest` manifest and, for S1 and S2, the book manifest and folio plan). Both arms used the same page stage, so page labels are identical. No existing store was opened for writing.

### Offline proof (criterion 1)
All 12 builds and all 24 timing conversions: **0 network attempts**.

### 6A Structure

| | Nodes | Furniture | Headings | Sentences | Crossing a page | Text agreement (pinned found in candidate / reverse) |
|---|---|---|---|---|---|---|
| S1 | 496 → 494 | 73 → 73 | 28 → 27 | 1410 → 1410 | 17 → 17 | 0.80 / 0.80 |
| S2 | 383 → 375 | 59 → 50 | 46 → 46 | 964 → 963 | 11 → **15** | 0.85 / 0.85 |
| S3 | 303 → 303 | 20 → 19 | 29 → 29 | 866 → 848 | 12 → 12 | 0.74 / 0.75 |
| S4 | 165 → 153 | 23 → 17 | 19 → 19 | 410 → 406 | 8 → 7 | 0.88 / 0.89 |
| S5 | 159 → 157 | 38 → 37 | 15 → 16 | 394 → 392 | 15 → **41** | 0.98 / 0.99 |
| S6 | 137 → 135 | 19 → 18 | 13 → 12 | 388 → 388 | 3 → 3 | 0.71 / 0.71 |

No node was outside reading order in either arm. Every heading has depth 1 in both arms. Docling gave the level for all of them except one numbered heading in S2, the same in both arms.

**Why text agreement is low.** It is low because of small, systematic text changes, not missing content. Of the 831 pinned sentences with no exact match:
- 434 differ only in the spacing before punctuation;
- 213 differ only in quotation marks;
- 6 differ in both;
- 178 differ in other ways (104 of them in S3).

The causes:
- **Punctuation spacing.** 2.82.0 inserts a space where a bold or italic run ends before punctuation: "term ,", "Journal , 12 (3)" (illustrative). 2.150.1 does not.
- **Quotation marks.** Where the PDF has curly double quotes, 2.82.0 writes a single straight quote; 2.150.1 writes a straight double quote. The PDF text layer of S1 has U+201C there.
- **Other differences.** These are mostly kerning splits that 2.150.1 repairs ("Y et" becomes "Yet", "A .B." becomes "A.B.", "pre -" becomes "pre-"), sentence boundaries at node edges, and the furniture changes described below.

**Furniture.** The lower furniture counts are merges, not losses. 2.150.1 combines a running header's title and its page number into one furniture node (S2), and stops putting article page numbers in the body text (S4: four folios that 2.82.0 kept as body text are now page footers).

**Headings.** Changes in both directions:
- S1: the chapter number, title and subtitle become one heading instead of two.
- S6: the author's name is no longer a heading.
- S5: double spaces inside headings are normalized. A two-line heading is split into two headings, which is a regression.

### 6B Cost (126 pages in all; one conversion per build plus two timed conversions)

| | 2.82.0 | 2.150.1 | Ratio |
|---|---|---|---|
| Build conversions, total (includes model loading) | 115.6 s | 127.3 s | 1.10 |
| Second timed run, total | 84.7 s | 86.6 s | 1.02 |
| Seconds per page after the first run, median of the six sources | 0.66 | 0.70 | 1.06 |
| Peak process memory, largest source | 2.58 GB | 2.60 GB | 1.01 |

Per-source ratios range from 0.75 (S6) to 1.19 (S5).

### 6C Locators of existing claims (criterion 3)
The 24 held-out claim candidates for S1 store verbatim quotes taken from the pinned pipeline's text.
- **Exact alignment:** all 24 in the pinned arm; **11 of 24** in the candidate arm. Each of the 13 failures has the same cause: the stored quote carries 2.82.0's single-quote rendering of double quotation marks, which the candidate text no longer has.
- **After folding quotation marks and punctuation spacing:** all 24 resolve in both arms, to the **same printed pages in all 24 cases**, and every located page set includes the page the claim was reviewed on.

Across all six sources, 4,247 sentences match one-to-one between the arms after the same folding.
- 4,217 have identical page sets.
- **30 have a wider set in the candidate arm**: 26 in S5 and 4 in S2.
- None is narrower.

These are Finding 1 on real material: page-crossing paragraphs whose character spans no longer match, so sentences that lie on one page are attributed to two. In the 6 of these 30 sampled, the PDF text layer settled the page in 4. In all 4, the pinned single page is correct.

Held-out span alignment and support scoring (criterion 5) were not run: the phase 0 reference set is not ready.

### 6D Manual check (criterion 4)
Method: 20 differing sentences sampled with a fixed seed across all six sources. Most were drawn from the "other" category, the rest from spacing and quote differences. Each arm's sentence was compared with the PDF text layer of its page. The cases the text layer could not settle (5) were checked against rendered page images.

| Outcome | Count |
|---|---|
| Candidate correct, pinned wrong | 19 |
| Pinned correct, candidate wrong | 0 |
| Both wrong (a reference-list entry split at an initial, differently in each arm) | 1 |

The 19 candidate-correct cases are:
- spurious spaces before punctuation or inside words (7);
- quotation marks (6);
- a reference title that 2.82.0 truncated at a line end;
- a three-line margin label kept as one unit;
- a reference entry with a kerning split that also moved a sentence boundary;
- a sentence that 2.82.0 split before its last line;
- an article page number that 2.82.0 kept as body text;
- an ellipsis spacing case, where the print shows the space that the PDF text layer drops.

Outside the sample, two structural regressions are known:
- the page-attribution widening in 6C (30 sentences);
- the split two-line heading in S5.

### Section 8 criteria

| Criterion | Result |
|---|---|
| 1 Offline proof | **Met**: 0 attempts in 36 conversions. |
| 2 License and dependency review | **Met for licenses** (no copyleft found). The vulnerability scan was not run (needs approval). New network-client dependencies are noted in 6E. |
| 3 Locators do not drop | **Not met as stored.** Exact quote alignment drops from 24 to 11 of 24, all for one listed reason (quote-mark rendering). With quote and spacing folding in the aligner, 24 of 24 resolve to the same pages. |
| 4 Manual check | **Text: met clearly** (19–0). **Page-crossing paragraphs: not met**: 30 of 4,247 matched sentences (0.7%; 6.7% in S5) get a wider page range. |
| 5 Held-out scoring | **Not run**: no reference set yet. |
| 6 Speed | **Met**: 1.02–1.10× overall. |

The table above is the result before any change. The owner then asked for the three recommended improvements to be applied (2026-11-29: "Apply the improvements your excellent work suggests"). The next section reports them and the criteria after them.

## Improvements applied, and the criteria after them

1. **Page attribution of page-crossing paragraphs** (`corpus/sentences.py`, stage version 2). When a node's character spans overrun its text, the sentence stage shifts the page boundaries to undo the removed characters. It does so only when exactly one page assignment fits and each segment begins and ends with letters found in its page's own PDF text (`page_basis = charspan_repaired`). Otherwise it keeps the whole node range. Store schema version 2 allows the new basis, and version 1 stores are upgraded in place.
2. **Full dependency pins** (`constraints-docling.txt`, applied by `requirements-docling.txt`). The file holds the 95-package closure of the pinned Docling, extras included, captured from the project environment. `corpus` records the installed closure with each conversion (`extractions.dependencies_json`) and refuses a real pinned conversion whose closure differs. `python -m corpus check-dependencies` reports any drift. The extraction ID formula is unchanged, because it is shared with `source_ingest`. Whether `source_ingest` should enforce or record the same pins is a coordination item for its maintainer (feedback record F-ARCH-3d6c1b0e-7a52-4f0e-9c8d-5b1f2e4a9c71).
3. **Quote alignment across extractions** (`corpus/scorer.py`, version 2). After the exact and case-insensitive modes, a quote of at least 20 non-space characters is matched with quotation marks folded and whitespace ignored (`typographic`). The ambiguity check still applies.

Re-measured on copies of the trial stores (`restructure` from the stored exports; no new conversion):

| Measure | Before | After |
|---|---|---|
| Matched sentences with identical pages in both arms | 4,217 of 4,247 | **4,247 of 4,247** |
| Sentences crossing a page, candidate S2 / S5 (pinned: 11 / 15) | 15 / 41 | **11 / 15** |
| Spans repaired in the candidate arm (S2, S4, S5) | — | 5, 11, 31 sentences |
| Spans repaired in the pinned arm | — | 0 (unchanged output) |
| Synthetic fixture, candidate: sentences on two pages (pinned: 1) | 4 | **1** |
| S1 held-out quotes aligned, pinned / candidate | 24 / 11 | **24 / 24** (13 by `typographic`) |
| Same printed pages for those quotes in both arms | 11 of 11 aligned | **24 of 24** |

Tests: 84 in the project venv, OK (5 skipped); with `PAIDEIA_DOCLING_CONVERT=1`, the 3 Docling tests pass, including a real conversion under the dependency check. In the candidate venv: 84, with the same single expected error from `source_ingest`'s version gate.

| Criterion | After the improvements |
|---|---|
| 1 Offline proof | Met. |
| 2 License and dependency review | Met for licenses; the vulnerability scan still needs approval. |
| 3 Locators do not drop | **Met**: 24 of 24 resolve to the same pages. |
| 4 Manual check | **Met**: text 19–0 for the candidate. Page-crossing attribution is now identical to the pinned version on all matched sentences. The S5 heading split remains (one heading). |
| 5 Held-out scoring | **Met** (run later the same day; see "Held-out scoring and the phase 1 baseline"): both arms align the same 15 of 15 held-out anchors, all on their expected pages. |
| 6 Speed | Met. |

**Recommendation (for the owner and lead; not adopted).** With these changes, 2.150.1 meets every criterion that could be measured, and its text is clearly better. Before adoption:
- run held-out scoring (criterion 5) once the reference set exists;
- capture and review the candidate's own constraints file;
- coordinate the `source_ingest` version gate and pins with its maintainer.

Adoption itself is the separate change in plan section 9 and needs owner approval.

## Repeatable procedure

The steps of this trial are now one command, `python -m corpus upgrade-trial`, and a runbook, `DOCLING_UPGRADE_RUNBOOK.md`. The command:
- builds both arms;
- times them;
- writes the candidate's constraints file (`check-dependencies --write`);
- compares structure, sentence text, pages and claim quotes;
- draws the manual-check sample.

Its report is aggregate only. The manual check and the decision stay with a reviewer and the owner. Run against 2.150.1 on the same six sources, the command reproduced this report's after-improvement results:
- 0 network attempts;
- the same 831 pinned sentences without an exact match, in the same spacing and quote categories;
- identical pages for all 4,246 sentences it matched one-to-one;
- 24 of 24 claim quotes aligned in both arms, on the same pages.

Timing in that run favoured the candidate (last timed runs 61.7 s against 83.3 s, ratio 0.74), against 1.02 in the trial. Single runs on one machine therefore vary by about a quarter, and the speed criterion should be read with that margin. Of the 20 sampled differences, the PDF text layer alone settled 6 (3 for each arm), so the manual check remains necessary.

## Decisions (agent, under owner delegation)

The owner delegated these decisions on 2026-11-29: "Make the recommended decisions for me (be wise)". The agent made them as follows. The owner can reverse any of them.

1. **Do not adopt 2.150.1. Keep 2.82.0 pinned.** 2.150.1 met every criterion that could be measured, but adopting changes every new extraction ID and means re-linking claims. That should happen once, for the best available version, with held-out scoring done. 2.150.1 is also no longer the newest release.
2. **Next trial on or after 2026-12-10**, following `DOCLING_UPGRADE_RUNBOOK.md`:
   - candidate: the newest release that has then been public for 14 days (2.154.0 or later);
   - sources: the same six;
   - `pip-audit` is approved for that candidate's venv (it sends only package names and versions to the vulnerability database, no source material).

   Adoption is decided after that trial and held-out scoring. If the reference set is still missing then, adopt only with the owner's explicit yes.
3. **Dependency pins stay:** `constraints-docling.txt` and the `-c` line in `requirements-docling.txt`. For `source_ingest`, the agent's recommendation to its maintainer:
   - record the installed closure (its SHA-256 and the full list) with every extraction, starting now;
   - refuse drift only once ingest runs from an environment that matches the constraints;
   - keep the extraction ID formula unchanged. Option (b) of F-ARCH-3d6c1b0e is rejected, because it would change every ID and break the link between the two stores. The closure belongs in the recorded provenance.

   The maintainer implements and may object.
4. **Publish the trial branch** as a draft pull request stacked on the phase 1 pull request, for review by the `source_ingest` maintainer and the lead. Merge only after their review.
5. **Reference set next.** The phase 0 reference set (25 frozen editorial targets and the 10-target held-back set) is the next work item, because it blocks criterion 5 and the phase 1 baseline.
6. **Keep the trial artifacts** (candidate venv, model caches, stores) until the next trial, so it can compare against 2.150.1 as well. Clean up after that decision.
7. **Decision log and requirements:** these decisions need entries after the lead renumbers the colliding decision IDs. Until then, this section is their record.

### Second delegation (2026-11-29)

The owner delegated the remaining decisions: "Make the recommended decisions for me and proceed. You are authorized to run the necessary commands". The agent decided:

8. **Working corpus.** The 11 chapters with reviewed claims were built with 2.154.0 from the shared venv into a private working store under `data/`, as normal pinned builds with the dependency check enforced. Results:
   - 14,039 sentences;
   - every extraction records its closure;
   - reference-set results identical to the trial's 2.154.0 build: 15 of 15 held-out anchors, all on their pages, and the same held-out pairs.

   That build used the default package set, and the two differ in 5 sentences. The map from 2.82.0 places 14,049 of 14,196 sentences and flags 243 groups for review. No existing ingest store was rewritten.
9. **Drift refusal in `source_ingest`: enable now** for real conversions, because its precondition is met. Requested from its maintainer (F-ARCH-8a468ded-fe35-4100-a192-7586c33ad78f).
10. **`transformers`: stay on 4.57.6** until a frozen `book_chapters` benchmark passes under 5.x (same record).
11. **Cleanup:**
    - deleted: the 2.150.1 venv, the default 2.154.0 venv, the adopted 2.154.0 venv (the shared venv matches it) and Codex's ignored `transformers` 5 overlay;
    - kept: the model caches (used by 2.154.0), the `pip-audit` venv and the trial run folders (for the next trial).
12. **Not decided:**
    - model-based claim drafting, which is a scope change;
    - full-paragraph reference annotations, which need a reviewer;
    - decision-log renumbering, which is the lead's.

## Held-out scoring and the phase 1 baseline

Decision 5 was carried out the same day. This section keeps aggregate counts and hashes only.

**Reference set.** The frozen phase 0 targets were converted into a private reference set (schema `paideia.corpus.reference/1`; SHA-256 `67d25f727320bb4007bdc550363e0012b0b2c42747c3464240c80e0082b511bd`). It is stored under the Git-ignored `data/reference/`:
- 25 tuning items from the passage-attribution evaluation, with 50 verbatim anchors;
- 10 held-out items from the reserve evaluation, with 15 anchors.

Each anchor's expected book PDF page was kept for a page check.

**Stores.** All 11 chapters of the S1 book were built into one store per arm: about 420 pages and 14,196 sentences (pinned) or 14,039 (candidate). There was no build failure and no network attempt. The pinned build's dependency closure hash equals the one `source_ingest` now records (commit `c161a06` on the `source_ingest` branch).

**Anchors (criterion 5).**

| Measure | Pinned 2.82.0 | Candidate 2.150.1 |
|---|---|---|
| Held-out anchors aligned | 15 of 15 | 15 of 15 |
| Tuning anchors aligned | 47 of 50 | 48 of 50 |
| Aligned anchors on their expected book PDF page | all | all |
| Items with every anchor aligned (tuning / held-out) | 24 / 10 | 24 / 10 |

34 of 35 items give the same outcome in both arms. Criterion 5 is met: the candidate loses nothing on held-out items.

**Phase 0 methods as the baseline.** The two reserve-evaluation runs (`baseline` and `evidence-first`, 10 drafted claims each) were scored on the held-out split. Each candidate's span is the full passage its drafter selected. The runs are recorded as `score` runs in both stores.

| Measure (pinned arm) | Reserve `baseline` | Reserve `evidence-first` |
|---|---|---|
| Passages aligned to sentences | 4 of 10 (candidate arm: 5) | 5 of 10 |
| Matched to a reference item | 1 | 0 |
| Support / attribution of matches | 1 of 1 / 1 of 1 | — |

These numbers measure the scoring setup more than the phase 0 methods:
- **Passages that do not align (11 of 20).** The passages were cut by another pipeline. 3 contain a section heading, which sentences exclude. 5 contain PDF text that Docling placed in no text node. 3 are split differently into sentences.
- **Aligned passages that do not match.**
  - 4 `evidence-first` passages contain every anchor of their reference item. Their claims are worded differently from the reference claim, with similarity 0.19–0.26, below the pairing threshold of 0.3 then in use. The tuning split later set it to 0.05 (see below).
  - 4 passages (3 and 1) contain none of the anchors: the drafter chose another passage.

The pairing threshold was not changed, because tuning it on held-out items would contaminate them. Phase 1 candidates will quote corpus sentences directly, so the alignment losses do not carry over. The threshold should be reviewed on the tuning split, which has no candidate runs yet.

## Follow-up trial and adoption: 2.154.0

The owner then set aside the 14-day rule of decision 2 (2026-11-29: "If the two versions are not very different, I would risk having the most recent, ignoring the 14-day rule") and approved adoption on that condition ("Go ahead and adopt it when the trial passes"). Decisions 1 and 2 are superseded by this section.

**Candidate:** 2.154.0, the newest release (published 2026-11-26). Three environments were tried with `upgrade-trial` on the same six sources:

| Environment | Network | Matched sentences, same pages | Claim quotes, same pages | Packages |
|---|---|---|---|---|
| Standard install | 0 | 4,238 of 4,238 | 24 of 24 | 108 |
| Project's `transformers` stack held (4.57.6, `huggingface-hub` 0.36.2, `tokenizers` 0.22.2, `pillow` 12.3.0) | 0 | 4,240 of 4,240 | 24 of 24 | 104 |
| **Adopted:** as above, with `pillow` 13.0.0 | 0 | **4,239 of 4,239** | **24 of 24** | 104 |

**Text compared with 2.150.1.** The sentence map compared the two builds directly. About 4,400 sentences are identical, and 10 groups differ:
- 6 reference-list sentences are better in 2.154.0: the page-range dash is kept, where 2.150.1 dropped it ("125143");
- in one source, 2 paragraphs that cross a page were cut at the new page's running head (the other 2 groups are their pieces).

The sentence stage (version 3) now rejoins such pieces. Rerun from the stored exports, that source matches 2.150.1 exactly, pages included, and no 2.82.0 or 2.150.1 output changes.

**Held-out scoring.** The 11-chapter build with 2.154.0 gives the same results as 2.150.1:
- 15 of 15 held-out anchors aligned and 48 of 50 tuning anchors, all on their expected pages;
- 34 of 35 items with the same outcome as 2.82.0.

Mapping 2.82.0 to 2.154.0 (`map-sentences`) places 14,047 of 14,196 sentences and flags 247 groups for review. All 62 aligned anchors follow the map to the sentences they find directly.

**Why the adopted environment differs from the standard install.** The standard install moves `transformers` from 4.57.6 to 5.24.1 and `huggingface-hub` from 0.36 to 2.5. Both are shared with `book_chapters`, which loads local language models through `transformers`. Docling 2.154.0 accepts the project's current versions, so they were held.
- Against the standard install, that environment changes box coordinates by less than a thousandth of a point. In one reference list it splits two references that every other build merges.
- The audit (`pip-audit`, which sends package names and versions only) then found known advisories in two held packages that are already installed in the project environment today:
  - `pillow` 12.3.0: 42 advisories, all fixed in 13.0.0;
  - `transformers` 4.57.6: 9 advisories, fixed only in 5.x.
- `pillow` was moved to 13.0.0, which Docling accepts and `book_chapters` does not import. With it, one reference-list entry is split partway, and one ISSN line on a title page is labelled text instead of page header. No body text changed.
- `transformers` stays at 4.57.6 until the `book_chapters` maintainer has checked those modules under 5.x. The adopted closure's only other advisory is in the environment's own `pip`, which is not part of the closure.

**Adoption (this branch):**
- `constraints-docling.txt`: the adopted 104-package closure, with a review note;
- `requirements-docling.txt`: `docling==2.154.0`;
- `corpus` reads the pinned version from the constraints file, which is now the only place it is written, and a test checks that the requirements file names the same version;
- in the adopted environment, `check-dependencies` reports no drift and the real-conversion tests pass.

Existing extractions keep their 2.82.0 IDs. New extractions get new IDs, and `map-sentences` links them.

**Completed by the `source_ingest` maintainer** (reply R-741fab6e-d193-4f60-a65c-3736fa1914cf; commits `3fd1a80`, `f4f42f7` on `codex/anki-evidence-plan`):
- The gate reads the `docling==` pin from `requirements-docling.txt`. The constraints and requirements files on both branches are byte-identical.
- The shared project venv was upgraded when nothing was using it. The sender checked it read-only: Docling 2.154.0, 104 packages, no drift, `pip check` clean.
- A trial merge of the two branches has no conflicts. In the upgraded venv it passes 103 tests (4 skipped), including real conversions through both `corpus` and `source_ingest`.
- `book_chapters` under `transformers` 5.24.1 gave byte-identical outputs on synthetic prompts. That is a compatibility smoke check, not output parity, so `transformers` stays at 4.57.6 until a frozen representative benchmark exists.
- Drift refusal in `source_ingest` stays deferred. Its precondition (ingest from the constrained venv) is now met, and enabling it is the lead's decision.

The original requests were:
1. The `source_ingest` version gate, which still accepts only 2.82.0. It is that maintainer's change.
2. One upgrade of the shared project environment (`pip install -r requirements-docling.txt`), after that gate change, so that ingest is not broken mid-work.
3. The `book_chapters` check under `transformers` 5.x.

## Tuning split and the pairing threshold

The phase 0 `final` run drafted a claim for each of the 25 tuning targets. Its passages were rebuilt from the run's own input file, matched by the SHA-256 the run recorded. Candidates and analysis are private, under `data/reference/`.

**Spans.** The passages were cut from the PDF's raw text layer, with line-break hyphens, running heads and wraps. Only 4 of 25 locate verbatim in the corpus sentences, so they were re-anchored by containment: a sentence on the passage's page or a neighbouring page counts as covered when the passage contains all of it. Quotation marks, case and whitespace are folded, and line-break hyphens are dropped; this is analysis only and is not a scorer mode. Each passage then covers a median of 6 sentences. 17 of 25 overlap their own target's anchors, and 16 contain all of them.

**Threshold.** Each candidate's correct reference item is known, so pairings can be checked on the 24 tuning items whose anchors all align (2.154.0 store):

| `min_claim_similarity` | Pairs | Right | Wrong |
|---|---|---|---|
| 0.30 (scorer version 2) | 4 | 4 | 0 |
| 0.20 | 10 | 10 | 0 |
| 0.10 | 14 | 14 | 0 |
| **0.05** (scorer version 3) | **16** | **16** | **0** |
| 0.00 | 16 | 16 | 0 |

Correct pairs have claim similarities of 0.095–0.40. The drafted claims paraphrase their targets, so shared content words are weak evidence, and the shared-sentence requirement is what rules out wrong pairs. The default is now 0.05. It still drops a claim with almost no shared content words, and similarity still ranks competing pairs.

At 0.05, the phase 0 `final` run on the tuning split has:
- support 15 of 16;
- attribution 5 of 16;
- strict qualifier preservation 5 of 16.

**Held-out, re-scored with the new threshold** (an evaluation; the threshold was set on the tuning split). The held-out results had been seen before, so this is not a blind test.
- `evidence-first`: 4 pairs, up from 0. All 4 are correct, supported and correctly attributed, and 1 of 4 keeps every qualifier.
- `baseline`: unchanged at 1 correct pair.

Passages that do not align verbatim still count as unmatched.

## What is needed to continue

1. The three items in "Follow-up trial and adoption: 2.154.0". The next scheduled trial (decision 2) is superseded.
2. The lead's decision-log entries (decision 7). The `source_ingest` maintainer has replied to F-ARCH-3d6c1b0e (reply R-2d6d4edb-b040-4c11-81dc-34d6548e9ca9), with draft entries.
3. The sentence map (`map-sentences`, approved by the owner on 2026-11-29) is built; apply it to each store when its sources are re-extracted with 2.154.0.
4. Done: the tuning-split review set the pairing threshold to 0.05 ("Tuning split and the pairing threshold"). Phase 1 candidates should quote corpus sentences, because passages cut from the raw PDF text align only by containment.

## Cleanup when the trial ends

Done on 2026-11-29 (decision 11): the trial venvs and Codex's `transformers` 5 overlay are deleted. **Keep the model caches:**
- the local Docling model cache (`.cache/docling/models` in the user profile);
- the Hugging Face entry `models--docling-project--docling-layout-heron-onnx`.

The trial added them, but the adopted 2.154.0 uses them. The `pip-audit` venv and the run folders under `data/docling-trial/` are kept for the next trial. Delete them, and the page images in the session scratchpad, when that trial no longer needs them.
