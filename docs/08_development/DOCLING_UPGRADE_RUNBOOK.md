# Docling upgrade runbook

Status: procedure, 2026-11-29. Built from the first upgrade trial (`DOCLING_UPGRADE_TRIAL_PLAN_2026-11-29.md`, `DOCLING_UPGRADE_TRIAL_REPORT_2026-11-29.md`). Following it is a trial, not an adoption. Adoption is a separate change that needs owner approval (plan section 9).

The runbook tests one candidate Docling version against the pinned one on a fixed set of real sources. It is reproducible, it reads sources locally only, and it never writes an existing store. Expect about half a day: most of it is waiting for conversions and the manual check.

## 0. Before starting

- **Owner approval** for the trial, naming the candidate version. Each trial needs its own approval.
- **Candidate choice:** the newest release that has been public for at least 14 days, unless the owner names another. Read its release notes for changes to layout, reading order, headings, character spans or `docling-core`.
- **Sources:** reuse the private source list from the last trial, so results compare across trials. Add a source when it covers a case the list lacks: scanned pages, tables, two columns, footnotes, a reviewed folio plan, existing reviewed claims.
- **Where things go:**
  - all trial output under a Git-ignored `data/docling-trial/` folder;
  - the candidate venv outside every repository;
  - nothing from either in a commit except the aggregate report text you write in step 6.

## 1. Candidate environment (needs network once, for packages and public model weights)

```powershell
<base-python> -m venv <trial-venv>
<trial-venv>\Scripts\python -m pip install docling==<candidate> pypdf==<pinned pypdf>
<trial-venv>\Scripts\docling-tools models download layout tableformer
```

Record which model folders and Hugging Face cache entries are new; they are deleted in step 7. Conversions afterwards run offline. `corpus` blocks network access during conversion and fails the run on any attempt.

## 2. Source list (private)

The source list follows the `paideia.corpus.trial-sources/1` schema. Keep it under `data/docling-trial/`. Relative paths are resolved from the list's own folder.

```json
{"schema": "paideia.corpus.trial-sources/1",
 "sources": [
  {"label": "S1", "pdf": "<local pdf>", "zotero_library_id": 0, "zotero_item_key": "<key>",
   "source_manifest": "<approved source_ingest manifest>",
   "book_manifest": "<optional parent book manifest>", "folio_plans": ["<optional reviewed folio plan>"],
   "quotes": "<optional existing claim quotes, paideia.corpus.candidates/1>"}
 ]}
```

`quotes` measures whether claims reviewed on the pinned version still locate on the candidate. A source can also give `original_pdf_start`, `printed_page_start` or `whole_book` instead of a manifest, exactly as `corpus build` takes them.

## 3. Run the trial

```powershell
python -m corpus upgrade-trial --sources data/docling-trial/sources.json --out data/docling-trial/run-<candidate> --candidate-python <trial-venv>\Scripts\python.exe --candidate-version <candidate>
```

Run it from the project venv, which has the pinned Docling. It does the following:
1. Checks both environments' dependencies, and writes `candidate-constraints.txt`: the candidate's resolved dependency set, for review.
2. Builds a pinned store and a candidate store for every source, each in its own Python.
3. Times two guarded conversions per source and arm (`--runs`), unless `--skip-timing` is given.
4. Compares the arms:
   - structure counts;
   - sentence agreement, and the kinds of text difference;
   - page agreement of matching sentences;
   - quote location.
5. Draws a reproducible sample of differing sentences (`--sample`, default 20, at least one per source) for the manual check.

Outputs in the run folder:
- `report.json`: aggregate only (labels, document hashes, counts, versions, timings). Safe to summarize.
- `private/`: differing sentences, and `manual-check.json` with the sample. **Contains source text; never commit or share.**
- `pinned/`, `candidate/`: the trial stores.
- `logs/`: each command's output.

A finished run folder is never overwritten; use a new `--out` for a rerun.

## 4. Manual check (judgment; do not automate)

For each row of `private/manual-check.json`:
1. Open the original PDF at the row's pages.
2. Decide which arm's sentence matches the page: `candidate`, `pinned`, `both` or `neither`.
3. Write the decision and a short note in the row.

The `*_in_text_layer` fields say whether each sentence occurs in the PDF's own text layer. They help, but they are not the answer: the text layer can be wrong, for example where it drops a space the print shows. Check rows where neither arm matches, or where the layer and the print may differ, against the rendered page. Then:

```powershell
python -m corpus upgrade-trial-tally --manual-check data/docling-trial/run-<candidate>/private/manual-check.json
```

## 5. Judge against the criteria (plan section 8)

| Criterion | Where to read it |
|---|---|
| 1 Offline | `totals.network_attempts` must be 0 for both arms. |
| 2 Licenses and dependencies | Review `candidate-constraints.txt`: new packages, major-version changes, licenses. Run `pip-audit` in the candidate venv (approved for the next trial by the 2026-11-29 delegated decisions; it sends package names and versions only). |
| 3 Existing claims still locate | `sources[].quotes`: `candidate.aligned` must equal `pinned.aligned`, and `same_pages` must equal the aligned count. List every quote that no longer resolves, with the reason. |
| 4 Manual check | The tally. The candidate must be right at least as often as the pinned version. `totals.page_agreement.wider_in_b` must be 0, or every case must be explained. |
| 5 Held-out scoring | `python -m corpus score --split held_out` on both arms' stores, once the reference set exists. |
| 6 Speed | `totals.time_ratio` at most 1.5, unless the owner accepts more. |

Look also at:
- `sources[].difference_categories`: spacing and quote changes are usually benign; the `other` sentences are the ones to read;
- headings, furniture and nodes outside reading order in `sources[].pinned` / `candidate`.

## 6. Report

Write `docs/08_development/DOCLING_UPGRADE_TRIAL_REPORT_<date>.md` from `report.json` and the tally:
- sources by label, kind, page count and shortened SHA-256 only (no titles, paths or text);
- the criteria table;
- any new finding, with its mechanism;
- a recommendation.

Update the trial's task record. Keep the run folder until the decision is made.

## 7. Adopt, or clean up

**If the owner approves adoption,** make one coordinated change:
- `docling==<candidate>` in `requirements-docling.txt`;
- the reviewed `candidate-constraints.txt` as `constraints-docling.txt`;
- `PINNED_DOCLING` in `corpus/convert.py`;
- nothing in `source_ingest`: its gate reads the `docling==` line of `requirements-docling.txt` (since `3fd1a80`), and `corpus` reads the constraints file;
- updated test expectations, if any.

Then upgrade the shared venv once, when no ingest or model run is using it: `pip install -r requirements-docling.txt`, then `pip check` and `python -m corpus check-dependencies`, which must report no drift. Upgrading over an older Docling has left `docling-slim`'s module files missing; `pip install --force-reinstall --no-deps docling-slim==<candidate>` restores them. Then run one real conversion (`PAIDEIA_DOCLING_CONVERT=1` tests).

New extractions then get new IDs. Existing extractions stay valid and are kept beside the new ones; never delete them. After the new extraction of each PDF is built, map its sentences:

```powershell
python -m corpus map-sentences --db <store> --from-extraction <old> --to-extraction <new>
python -m corpus map-sentences --db <new store> --from-db <old store>   # one extraction per document in each
```

The map pairs sentences in reading order (`identical`, `typographic`, `split`, `merged`, `regrouped`). It marks `edited`, `removed`, `added` and any group whose pages differ as needing review. The earlier store is opened read only. `python -m corpus follow-sentence --db <store> --sentence-id <old> --to-extraction <new>` shows where an old sentence went. Review the flagged groups before records that hold sentence IDs are moved. Records that hold a quote can also be re-linked through it (`corpus align`).

**If the candidate is not adopted,** or once adoption is complete, delete:
- the candidate venv;
- the trial stores and `private/` files;
- the model folders and Hugging Face cache entries that step 1 added.

Keep `report.json` until the trial report is written.

## Known limits of the automated part

- Page attribution inside a page-crossing paragraph is confirmed against each page's PDF text layer. Scanned pages without one keep the node's whole page range.
- Sentence pairing for the sample uses text similarity. A sentence split differently in the two arms may pair with a neighbour or with nothing. Those are exactly the rows a person should read.
- Timing varies between runs on one machine (about a quarter in the first trial); read the speed criterion with that margin, or raise `--runs`.
- The dependency check compares the installed packages on this platform. Constraints captured on Windows may not match Linux or macOS exactly.
