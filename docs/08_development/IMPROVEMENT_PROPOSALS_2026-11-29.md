# Improvement proposals: extraction workflow, code and app

Status: **Proposed**, 2026-11-29. Nothing here is a decision. Task T-5517a8ae-d1d6-4cb1-ac74-7bd14c890af0, branch `claude/improvement-review-7f26bd`, baseline `c584898` (tip of the D-035 comparison branch, draft PR #8 on draft PR #7). This is a review: no product code was changed, no model was run, and no private `data/` file was opened. Every number comes from a committed report or from code reading, except the triage simulation in W5, which the lead session measured and relayed. It is not yet in a committed report.

Implementation note (later the same day, task T-ccc8b40c-a1b8-42fe-9a66-166706796fe2): at the owner's request, C1, C2, W1 and W3 were implemented and measured on the stored runs. See `RULES_PREFILTER_CONTEXT_2026-11-29.md`. The pre-filter is off by default, and adoption is still the lead's decision. The proposal text below is unchanged.

Each proposal gives the problem and its evidence, the change, its cost and risk, the requirement or decision it touches, and whether it needs the owner. "Lead" means the extraction redesign lead under D-032. "Within scope" means the lead can do it under an existing decision and the adoption rule (proposal section 6: adopt only on a held-out improvement without a meaningful drop in support or qualifier preservation). "Owner" means it needs a new owner decision.

## 1. The main finding

Extraction has stopped being the bottleneck, and review has taken its place. Before phase 2, one 402-page book gave 11 claims (redesign proposal, section 1). Now one 397-paragraph chapter gives about 1,000 aligned agent claims or 870 `qwen3:14b` claims. At the comparison report's own estimate of 0.70 reviewer minutes per accepted agent claim, that chapter needs about **12 hours** of review. The whole trial textbook (3,857 paragraph units, about 9.7 such chapters) would need about **115 hours**. The approval chain (claim review, D-023 editorial review, D-022 Anki batches) assumes every claim is reviewed one at a time. That cannot keep up with any drafter.

So the highest-value changes do three things:

- cut what reaches review: pre-filter (W1) and triage (W5);
- make each review faster and safer: context traceability (W3), two support scores (W4) and the review screen (A2);
- review on demand instead of reviewing everything: claims are reviewed when a study goal, post or card needs them, plus a random audit sample (A3).

## 2. Ranked summary

Value is judged against the D-029 goals and the review bottleneck; effort is the estimated implementation and measurement work. Ranking is value against effort.

| Rank | ID | Proposal | Value | Effort | Needs owner? |
|---|---|---|---|---|---|
| 1 | A1 | One owner action queue and a standard decision packet | High | Very low | No (presentation only) |
| 2 | W2 | Score the hybrid and escalation options from stored runs, with no new model calls | High | Low | No (within D-035 data, local scoring) |
| 3 | W1 | Deterministic pre-filter for non-claim paragraphs, with recorded skip reasons | High | Low | No (within D-029, adoption rule) |
| 4 | W3 | Context traceability: resolved words must trace to a span, the paragraph, the heading or a neighbour | High | Low | No (within D-029) |
| 5 | W4 | Two support scores: spans only, and spans plus traced context | High | Low | No (within D-029) |
| 6 | C1 | Method hash must cover the rule code the stage imports | Medium-high (correctness) | Very low | No |
| 7 | A4 | Spot-check page for the D-034 reference check and the blind sample | High (unblocks the drafter decision) | Low | No to build; the check itself is the owner's |
| 8 | C2 | Explicit support-run selection in queue and export | Medium | Very low | No |
| 9 | C3 | Agent round trip: batch view, collect and status commands; record the agent protocol | Medium-high | Low-medium | No (D-035 tooling) |
| 10 | A3 | Demand-driven review with audit sampling | Very high | Medium (mostly process) | **Owner** (changes how D-023/D-024 review is applied) |
| 11 | A2 | Phase 4 review screen requirements | Very high | Medium-high | **Owner** (phase 4 approval, D-029/D-030) |
| 12 | W5 | Two-pass drafting: local triage, then a hosted drafter, for owner-selected chapters | High | Medium | **Owner** (D-017/D-028; D-034 check first) |
| 13 | C4 | One `extract` command and CLI structure | Medium | Low-medium | No |
| 14 | C5 | Cache writes on their own connection | Medium (robustness) | Low | No |
| 15 | G1 | Collaboration index and normalized task states | Medium | Low | No (lead may integrate; protocol text change needs owner under REQ-11) |
| 16 | C6 | Decouple `corpus` from the legacy modules before phase 4 | Medium | Medium | No (phase 4 prep), but schedule with phase 4 |
| 17 | A5 | Local learner events for recall practice | High for REQ-08/17 | Medium | **Owner** (real learner-data policy, D-013) |
| 18 | W6 | Local draft, then agent repair of flagged claims | Medium | Medium | **Owner** (D-017/D-028) |

Section 5 lists the legacy-module findings separately (L1–L6), since they matter mostly for phase 4. Of those, L2 (safe JSON writes) and L4 (server security before write routes, and the PDF hash cache) are worth doing soon, at low cost.

## 3. Extraction workflow

### W1. Deterministic pre-filter for non-claim paragraphs

- **Problem.** On the chapter, the 32 paragraphs where only `qwen3:14b` drew claims were reference-list entries, instructions to the reader, example sentences and test items, with 58 claims. In the blind sample, 10 of 30 `qwen3:14b` claims were rejected as not checkable claims (instruction, example sentence, fragment, citation alone). Each such paragraph also costs up to three model calls (about 19 s per paragraph, phase 2 report).
- **Change.** Add a deterministic classification step before drafting. It sets a `skip_reason` on paragraph units such as:
  - nodes under a heading path that names a reference section;
  - entries that look like references (author–year–title pattern, DOI or URL, many commas and initials);
  - imperative openers addressed to the reader, and question-only paragraphs;
  - numbered test items and answer options;
  - quoted example sentences in list items.

  Skipped units are stored with their reason, never silently dropped, and stay visible in the queue as "skipped". The rules go into the method hash. No prompt changes, so the local measurements stay valid.
- **Acceptance.** On the annotated paragraphs, zero reference claims lost (none of the 32 annotated paragraphs may be skipped, or each skip is shown to hold no reference claim). On the chapter, report how many of the 32 qwen-only paragraphs are caught, and how many paragraphs the agent drew claims from are skipped (target 0).
- **Cost and risk.** About 100–150 lines plus synthetic tests; one scoring pass. The risk is skipping real claims in unusual layouts, which the recorded reasons and the zero-loss gate cover. English-only cues, like the qualifier rules.
- **Touches.** REQ-04, REQ-13; D-029 (method change within phase 2), D-033 (drafter unchanged).
- **Owner.** No. The lead adopts by the adoption rule and reports it.

### W2. Score the two-pass options from stored runs before deciding anything

- **Problem.** The comparison measured both drafters over the whole chapter, and the lead measured one triage variant (W5). The escalation and repair variants (W5, W6) have not been estimated, yet the owner will be asked to choose among them.
- **Change.** Run an offline simulation over the stored chapter runs and the held-out runs, with no new model calls and no new source text sent anywhere:
  1. **Triage** (already measured, see W5).
  2. **Escalation by flags.** Keep `qwen3:14b` claims for paragraphs with no rejected claim, no context flag and at least one aligned claim. Use the agent's claims for every other paragraph. Report the share of paragraphs escalated, held-out coverage, support and strict qualifiers of the hybrid, and how many of the blind-sample `qwen3:14b` rejects and edits fall in escalated paragraphs.
  3. **Pre-filter plus each of the above** (after W1).

  Write one table in a short dated report.
- **Cost and risk.** A small script under the scorer, about half a day. The risk is low; it is only arithmetic over stored rows. The hybrid's held-out score uses the same reference set, so the self-family caveat of D-034 still applies to any variant that contains agent claims.
- **Touches.** D-035 (uses its stored outputs only), D-028.
- **Owner.** No. It informs W5 and W6.

### W3. Context traceability rule

- **Problem.** In the blind sample, 12 of 30 agent claims were correct but supported only with context from outside their quoted spans. The disambiguation step resolves "they" or "this method" from earlier sentences, as designed. Code alignment passes, because every quote is verbatim. But neither the scorer nor the review queue records where the resolved words came from, so a reviewer must reread the paragraph. 1.0 minute per such claim against 0.5, in the report's cost model.
- **Change.** Add a deterministic `context_sources` check in `corpus/checks.py`, run for every aligned claim. For each content word of the claim that is missing from its span text (after the existing normalization and a light suffix fold), look for it, in this order:
  1. the other sentences of the paragraph;
  2. the heading path;
  3. the neighbouring paragraphs the model saw.

  Record each word's source sentence ID, or `heading` or `neighbour`. A word found nowhere becomes an `unsourced_terms:<word>` flag. That is either a paraphrase or an addition, and either way the reviewer should look. The traced sentences are stored with the candidate and shown in review (A2) in a second highlight colour.

  A later alternative is to require the drafter to return context spans (a schema field with the role "context"). That changes the prompts, so every drafter would need re-measuring. Prefer the deterministic check first.
- **Acceptance.**
  - On the 30-claim agent sample, the 12 context-dependent claims get a non-empty `context_sources` (checked against the private judgments).
  - The flag rate on held-out is reported for each drafter.
  - Invented content was 0 in the sample, so `unsourced_terms` must not be used as a rejection rule until its false-positive rate is measured.
- **Cost and risk.** About 80 lines plus tests. The risk is false positives for synonyms and morphology. Mitigation: the check is a flag that sorts the queue and never rejects a claim.
- **Touches.** REQ-13 (provenance: it distinguishes quotation from resolved inference, as AGENTS.md requires), D-029.
- **Owner.** No.

### W4. Support checking for standalone rewrites

- **Problem.** MiniCheck reads only the claim's span sentences (`corpus/support.py:95-99`, `premise_for`). For agent claims on the chapter, 73.7% score at least 0.5, against 93.8% for `qwen3:14b`. In the blind sample, all 11 agent claims under 0.5 were accepted, and all but one needed context. So the score penalizes exactly the disambiguation the stage asks for. Span-containment support in the scorer has the same blind spot, plus the granularity misses that cost phase 2 its literal support criterion (2 of 90).
- **Change.**
  1. Keep the span-only score as `support` (unchanged, so D-033 results stay comparable).
  2. Add `support_context`, with the premise made of the span sentences plus the W3 traced sentences and the heading path.
  3. Classify each claim as *supported by its spans*, *supported only with context* (review shows the context) or *unsupported by both* (sorted first for scrutiny, not rejected).
  4. Sort the queue by the better of the two scores within each class.
  5. In the scorer, add a secondary support measure: a reference counts as supported when the union of the matched claims' spans covers it. This keeps the strict measure as the gate and stops one-claim-per-sentence splitting from counting as a support loss.

  Re-scoring the stored runs is cheap: about 0.16 s per claim on CPU, about 3 minutes for the agent chapter run.
- **Acceptance.** On the 30-claim agent sample, the share of accepted claims under 0.5 falls from 11 of 30, and no rejected `qwen3:14b` sample claim rises above 0.5 because of the added context.
- **Cost and risk.** About 60 lines plus tests and a re-score. The risk is that a wider premise lets an unsupported claim pass by borrowing nearby text. That is why the span-only score and the class are kept and shown together.
- **Touches.** REQ-13, D-029, D-033 (keeps its measure).
- **Owner.** No for the extra score. The scorer's acceptance metric stays as defined by D-029. A change to the acceptance criterion itself would need the owner.

### W5. Two-pass drafting: local triage, then a hosted drafter

- **Evidence.**
  - Relayed by the lead session; to be committed in a report: `qwen3:14b`'s select step marks 194 of 397 chapter paragraphs (48.9%) as holding a checkable sentence. Those paragraphs hold 99.2% of the agent's chapter claims, so about 8 of 1,010 claims fall outside them.
  - The agent alone would need about 22 million subagent tokens for the whole textbook (comparison report).
  - The local select step costs one call per paragraph, about 6.3 s, so about 42 minutes per chapter.
- **Options, using the measured numbers.**

  | Option | Hosted processing | What it fixes | What it leaves | Evidence |
  |---|---|---|---|---|
  | (a) Local triage → agent drafts the triaged paragraphs | about 49% of paragraphs | The agent's coverage (held-out 1.000) and non-claim behaviour on the paragraphs that matter | About 0.8% of agent claims lost; still hosted source text | Lead's simulation; token saving is below 51%, because paragraphs the agent finds uncheckable already stop after one call. Measure from the stored request counts. |
  | (b) Escalation by flags (W2) | Paragraphs with rejected claims, context flags or empty output | `qwen3:14b`'s rejects (10% of claims) and context flags (20.4%) | `qwen3:14b`'s missed claims in paragraphs that look clean (held-out coverage 0.841) | Not yet estimated: run W2 |
  | (c) Local draft → agent repair (W6) | Flagged claims and their paragraphs | Standalone wording and non-claims | Coverage gap | Not estimated |
  | (d) Local only, with W1, W3 and W4 | None | Cheap non-claims; review shows context | Coverage 0.841; a third of claims need edits | D-033 as it stands |

- **Proposal.** Order of work: W1, then W2, then the owner's D-034 spot-check (A4). Then put one option to the owner as a bounded decision under D-017/D-028 for owner-selected chapters, with `qwen3:14b` as the local default. On the current numbers, (a) with the W1 pre-filter ahead of the triage is the likely recommendation, because it needs no new measurement beyond W2.
- **Cost and risk.** The code is small (a `--triage-run` option that limits `agent-requests` to selected paragraphs). The risk is the data boundary, not the code: every chosen paragraph still goes to a hosted service. A second risk is self-grading: until the D-034 spot-check passes, the agent's coverage advantage is not established.
- **Touches.** REQ-04, REQ-12, REQ-13; D-017, D-028, D-033, D-034, D-035.
- **Owner.** **Yes.**

### W6. Local draft, then agent repair

- **Problem and change.** As option (c) above. The agent receives the paragraph and `qwen3:14b`'s rejected or flagged claims and returns corrected claims or a "not a claim" verdict. It never drafts unflagged paragraphs.
- **Cost and risk.** A new prompt and schema, so a new method to measure on tuning and held-out. It does not fix missed claims. Ranked below W5(a) unless W2 shows that escalation covers most of the agent's advantage.
- **Owner.** **Yes** (hosted processing).

## 4. Code (`corpus/`)

### C1. Method hash must cover imported rule code

- **Problem.** The candidates stage hashes its own module source (`corpus/runner.py:32-39`) and the source of `corpus/checks.py` (`checks_sha256`, `corpus/candidates.py:231-235, 256`). But the rules depend on code in other modules:
  - `checks.py` imports `qualifier_check`, `citation_key`, `typographic` and `NOT_SURNAMES` from `corpus/scorer.py` (`checks.py:26`), and `normalize` from `corpus/text.py` (`checks.py:27`);
  - `scorer.py` takes its citation year pattern from `book_chapters.sentence_evidence` (`scorer.py:25`).

  Editing a qualifier cue in `scorer._CUE_FORMS` changes the flags a rerun would produce, but the method hash stays the same. The stage is then reported as `skipped`, and stale flags remain in the store. No test covers this (`tests/test_corpus_candidates.py` has no rule-change test).
- **Change.** Hash the source of an explicit list of rule modules (`checks`, `scorer`, `text`, `book_chapters.sentence_evidence`), or of the import closure inside the repository. Add a test that patches a cue table and expects a new run.
- **Cost and risk.** Under 20 lines. Existing method hashes change once, so the next run of every candidates subject re-runs. All model calls are cached, so that costs seconds, not GPU time. Recorded D-033 runs keep their old hashes and stay reproducible from their stored rows.
- **Touches.** REQ-13, REQ-14; the runner design of proposal 4.2.
- **Owner.** No.

### C2. Explicit support-run selection

- **Problem.** Without `--support-run`, `candidates.support_scores` reads every support run of a candidates run and keeps the last by `rowid` (`corpus/candidates.py:321-328`). If two checkers, or two support versions, have scored the same run, the queue order and the exported `support` field come silently from whichever ran last.
- **Change.** Use the latest complete support run for a named checker, or refuse when there is more than one and none is named. Export the chosen support run ID in each part (`export_many` already records the list, at `candidates.py:379`).
- **Cost and risk.** About 15 lines plus a test. No risk.
- **Owner.** No.

### C3. A smoother agent-files round trip

- **Problem.** For one drafting pass, the D-035 run needed:
  - three rounds of `agent-requests` and `agent-answers` (`corpus/agent.py:76-155`, `corpus/cli.py:335-348`);
  - a split of each requests file into batch files, which show the system message, the step instructions and the schema once, then each request's input. This was an ad hoc script that is not in the repository (comparison report, "Setup");
  - instructions for the drafting subagents, also not in the repository;
  - a merge of the subagents' answers into one `paideia.corpus.agent-answers/1` file.

  So the batch format and the subagent instructions are part of the drafting method, yet they are neither versioned nor hashed. The report also notes that batching (12 to 35 requests per context) cannot be audited afterwards, because `model_calls` does not record which answers shared a context. `candidates --agent` also walks every paragraph twice: once to count pending requests (`cli.py:354-357`) and once to run.
- **Change.**
  1. `agent-batches --requests FILE --size N --out DIR`: deterministic batch views (shared header once, then numbered inputs, with each request's key), plus a committed instruction template (`corpus/agent_protocol.md`, holding no source text).
  2. `agent-answers` accepts a directory or repeated `--answers`, and records each answer's batch ID in a small `agent_batches` table (key, batch ID, batch size, protocol SHA-256). This is a new table, not a change to `model_calls`, so cache keys stay as they are.
  3. `agent-status` shows pending and answered counts per step and extraction, so a round's completeness is visible without a dry export.
  4. The protocol hash goes into the candidates stage parameters, not into `AgentModel.describe()`, because that is part of every request key (`corpus/models.py:137-140`) and would orphan the stored answers.

  The batch views hold source text and belong under `data/`, like the requests.
- **Cost and risk.** About 150 lines plus tests on the synthetic fixture. Low risk: the import path keeps its checks (request-hash recomputation, schema validation, no overwrite).
- **Touches.** D-035 (tooling for the bounded comparison), REQ-13 (method provenance).
- **Owner.** No for the tooling. Using it beyond D-035's named sources needs W5's decision.

### C4. One `extract` command and a CLI structure

- **Problem.** `corpus/cli.py` dispatches 22 subcommands through one if/elif chain (lines 230-393). The phase 2 path needs four commands (`candidates`, `support`, `export-candidates`, `score`), with run IDs copied from one JSON output into the next command by hand (the comparison report's reproduction block uses `RUN` placeholders). One-off upgrade-trial commands sit beside the pipeline commands. Line 196 is a single long physical line holding a conditional expression, probably a lost line break.
- **Change.**
  1. Add `extract --extraction ID --model M [--nodes FILE] [--support] [--out FILE]`, which runs candidates, then support, then export, and prints the run IDs.
  2. Group the trial commands under `trial` (`trial upgrade`, `trial tally`, `trial time`, `trial compare`), keeping the old names as aliases for one release.
  3. Have each module register its own subparser and handler.
- **Cost and risk.** Half a day. The risk is breaking the documented commands; keep the aliases and test `--help` for each command.
- **Owner.** No.

### C5. Cache writes on their own connection

- **Problem.** `CachedModel.generate` commits on the stage's own connection (`corpus/models.py:163-168`), inside the `with db:` block that `run_stage` opens for the stage (`corpus/runner.py:71-76`). This is safe only because `_run` makes every model call before writing any row (`corpus/candidates.py:268-269`). A future stage that interleaves model calls and writes would commit partial rows on the next cache commit, and the run would still be marked failed only afterwards.
- **Change.** Write cache rows through a second connection to the same file (WAL mode), or have the runner reject commits inside a stage. Keep the existing "cache survives a failed run" test and add one with an interleaving stage.
- **Cost and risk.** About 30 lines. A low risk of SQLite locking on Windows; WAL mode and a short busy timeout handle it.
- **Owner.** No.

### C6. Decouple `corpus` from the legacy modules before phase 4

- **Problem.** `corpus` imports primitives from the modules that phase 4 plans to retire:
  - `book_chapters.pipeline` (`corpus/build.py:10`, `convert.py:20`, `pages.py:15`);
  - `source_ingest.pipeline` (`convert.py:21`, `store.py:11` for `stable_id`);
  - `source_ingest.page_map` and `folio_plan` (`pages.py:16`);
  - `source_ingest.page_text` (`text.py:21`);
  - `book_chapters.sentence_evidence` (`scorer.py:25`).
- **Change.** Move these primitives into one small shared module, and keep re-exports in the old modules until they retire. Because module source is part of method hashes, do it in one step, together with C1, and re-run the phase 1 stages once (no Docling conversion is needed). Check that the stored outputs reproduce.
- **Cost and risk.** About a day. The risk is a mismatch in content-addressed IDs if `stable_id` changes behaviour. A test must pin `stable_id` outputs.
- **Owner.** No. Schedule it with phase 4.

## 5. Legacy modules and the loopback app (code reading)

These come from a read-only review of `source_ingest`, `book_chapters`, `anki_evidence`, `concept_graph` and `paideia_pilot`. A subagent read the code and reported file:line evidence, and this session re-checked a sample of the claims (L2, L3, L4, L5). Most of these modules are due to be replaced by phase 4, so the proposals below are limited to (a) what phase 4 should keep or must not copy, and (b) a few fixes worth making while the old paths are still in use.

### L1. Shared primitives are written several times (feeds C6)

- **Evidence.**
  - File hashing is written four times: `book_chapters/pipeline.py:26`, `anki_evidence/workbench.py:22`, `corpus/scorer.py:234` (reads the whole file into memory) and inline at `paideia_pilot/server.py:109`.
  - `now()` is defined five times.
  - Canonical-JSON hashing appears three times (`book_chapters/passage_review.py:40-45`, `corpus/store.py:184-189`, `source_ingest/dependencies.py:45`).
  - The writable SQLite open with foreign keys on appears six times.
  - The Docling dependency closure is copied (`source_ingest/dependencies.py:18-42`, `corpus/convert.py:31-50`).
  - Sentence splitting exists three times; `corpus/text.py` documents its copy and has an agreement test (`tests/test_corpus.py:85`).
  - Qualifier cues exist as two different word lists (`book_chapters/qualified_passages.py:39-43`, `corpus/scorer.py:39-80`).
  - The name `digest` means a file hash in `book_chapters/pipeline.py:26` but a value hash in `anki_evidence/workbench.py:18`.
- **Change.** Do it as part of C6: one shared module with `file_sha256` (chunked), `stable_id`, `canonical`/`hash_value`, `now`, `connect`/`connect_read_only`, JSON read and write, and the citation and qualifier patterns. Corpus's versions are the canonical ones. The old modules re-export until they retire.
- **Cost and risk.** About a day, together with C6. `stable_id` outputs must be pinned by a test first.
- **Owner.** No.

### L2. JSON file handling: one safe convention

- **Evidence.**
  - Four writing styles: atomic temp file (`anki_evidence/edit_workflow.py:34`), fixed `.tmp` suffix (`passage_review.py:52`), exclusive create, and plain overwrite.
  - The plain overwrite includes the in-place rewrite of the hand-reviewed book chapter manifest during `apply` (`book_chapters/pipeline.py:303`, `346`). A crash mid-write can corrupt the reviewed file.
  - Readers disagree about the byte-order mark: `utf-8` in `edit_workflow.py:45` and `book_chapters/pipeline.py:378`, `utf-8-sig` elsewhere. A manifest saved by a Windows editor with a BOM loads in one tool and fails in another.
- **Change.**
  - Write every file atomically (temp file in the same folder, then replace). Refuse to overwrite reviewed inputs, and write derived files beside them.
  - Read every file as `utf-8-sig`.
  - This is a small fix worth making now, because the book chapter and Anki tools are in live use.
- **Cost and risk.** A few hours plus tests. No behaviour change except safer writes.
- **Owner.** No (Codex's area under D-032, so through a task record).

### L3. Fragile spots to fix now or not carry into phase 4

- **Repeated decisions are not idempotent.** `disposition_id` includes `decided_at` (`anki_evidence/workbench.py:306-307`), so repeating a decision adds rows. "Latest disposition" is then chosen with three different orderings (`workbench.py:336-337` and `paideia_pilot/frameworks_graph.py:54-65` use `decided_at DESC, rowid DESC`; `anki_evidence/__main__.py:93` uses `rowid` only). Phase 4's `decisions` table should store an explicit sequence number and one documented "current decision" view.
- **`rowid` ordering** on tables with TEXT keys (`anki_evidence/queue.py:36`, `frameworks_graph.py:58, 67`, `anki_evidence/__main__.py:84, 93`). The order can change after a VACUUM. Order by an explicit column instead.
- **Hard-coded `data/` root** relative to the module file (`book_chapters/passage_review.py:229-230`, `passage_review_view.py:89`, `source_ingest/page_map.py:275`). In a worktree it points to the worktree's own `data/`. Corpus avoids this by taking paths as arguments, and phase 4 should keep that.
- **Migration outside the transaction.** The `ALTER TABLE` in `IngestStore` runs before `BEGIN IMMEDIATE` (`source_ingest/pipeline.py:287-290`). It is harmless while there is one writer, but it does not belong in a pattern to copy.
- **Silent fallbacks:**
  - the graph drops claims whose material check fails (`frameworks_graph.py:83-86`);
  - the feed drops approved posts that fail `check_current` (`anki_evidence/posts.py:203-207`);
  - Crossref errors become an empty list (`source_ingest/pipeline.py:98`).

  Each should count and report what it dropped, so the reader cannot lose a post without anyone noticing.
- **A stale lock file after a killed Anki edit run** (`edit_workflow.py:300-307`) must be deleted by hand. Record the process ID and allow a checked takeover.

Cost: each item is small. Owner: no. The Anki and feed items are Codex's area, so they go through a task record.

### L4. Loopback app: per-request cost and a second review server

- **Evidence.**
  - Every `/api/frameworks` request re-hashes each cited original PDF: `posts.feed` calls `check_current`, then `material`, then `ReviewQueue.original`, which runs `file_sha256` (`anki_evidence/queue.py:85`, `posts.py:71`).
  - The graph PDF route rebuilds the graph and hashes the PDF twice (`frameworks_graph.py:157`, `queue.py:85`, `server.py:109`).
  - Manifests are read once at start-up (`queue.py:23-28`), so an attachment change needs a restart.
  - The private feed is configured with up to five SQLite files plus three or more JSON files (`paideia_pilot/private_feed.py:61-99`). This is P8 of the redesign proposal, still present.
  - A second loopback review app, `anki_evidence/queue.py` (port 8767), has stricter rules than `paideia_pilot/server.py`. It requires an exact Host and Origin, has a per-process CSRF token (`queue.py:122, 176, 188`) and silences request logging (`queue.py:97`). The main server accepts a POST with no Origin header (`server.py:125-128`), serves the PDF without a CSP (`server.py:112-118`), and logs request paths to stderr.
- **Change.**
  - Cache file hashes by (path, size, modification time), with a full re-hash on start-up and on demand.
  - Before phase 4 adds write routes to the main server, adopt `queue.py`'s stricter model: exact Origin, a CSRF token for every POST, a CSP on every response, and quiet logs. A review screen that writes decisions is a bigger target than the read-only reader.
  - Phase 4's single store (proposal 4.1) removes the multi-file configuration. Until then, keep it as it is.
- **Cost and risk.** The hash cache takes about an hour. The security alignment takes about half a day plus tests for Host, Origin, missing Origin, the size limit and CSP headers. Of these, only the Origin refusal is tested today (`tests/test_pilot.py:99-103`).
- **Touches.** REQ-13, REQ-14; D-025, D-030.
- **Owner.** No.

### L5. Tests missing where live data is touched

- **Evidence.** No test imports `anki_evidence/expansion.py` or `paideia_pilot/expansion_handoff.py` (checked by search). That is the path that remaps live Anki card IDs and rewrites the active app configuration (`expansion_handoff.py:120-124`). Also untested:
  - every old-module CLI `main()`, including the inline-SQL `report` command (`anki_evidence/__main__.py:77-102`);
  - `passage_review.run` with its checkpoint and resume behaviour;
  - the `load_topics` validation branches.

  The old modules have about 44 test methods, against about 78 for `corpus` (subagent count).
- **Change.**
  - Synthetic-fixture tests for `expansion_handoff.rebind`: a dry run, and refusal on a stale configuration.
  - Tests for `expansion.stage_reviewed_additions` and for the `report` query.
  - Do not invest in tests for code that phase 4 replaces without a live use.
- **Cost and risk.** About half a day. No risk.
- **Owner.** No (through a task record for Codex's modules).

### L6. CLI and hand-edited files: what phase 4 should remove

- **Evidence.**
  - There are 15 separate old-module entry points beside `corpus`'s 22 subcommands.
  - `--db` names a different store in each tool.
  - The source database is a positional argument in `anki_evidence/__main__.py` but `--source-db` elsewhere.
  - The reviewer is named three ways: positional, `--reviewer` and `--editor`.
  - Output is `--out` in some tools and `--output` in others.
  - Hand-edited approval files: the book chapter manifest's `approved` flag, the intake manifest's `approved_local_only`, folio plans, and Anki batch fingerprints.
  - Values are copied between steps by hand: the rehearsal SHA-256 pasted into `approve --sha256` (`edit_workflow.py:291-296`), and claim IDs pasted into `posts enqueue --claim`.
- **Change.**
  - Phase 4's acceptance test already says "no hand-edited files are needed to publish". Add to it "no hash or ID copied by hand between commands": each step reads the previous step's record from the store.
  - Until then, document the flag differences in one table rather than renaming flags in modules that will retire.
- **Owner.** No. It is input to the phase 4 proposal.

### What to keep

The review also found patterns worth carrying into phase 4:

- revision IDs that are the hash of the canonical payload, checked on every read (`anki_evidence/posts.py:143-144, 164-165`);
- the Anki rehearsal, approval and apply ledger with fingerprints (`edit_workflow.py:271-360`);
- DOM built with `textContent` only, with no `innerHTML` (`paideia_pilot/static/frameworks.js:8-13`, `frameworks-graph.js:14-24`);
- the retry that keeps its attempt ID (`app.js:16-28`), and idempotent attempt envelopes (`paideia_pilot/core.py:164-204`);
- `queue.py`'s CSRF and redirect-after-POST form pattern;
- the page-image packet layout (`anki_evidence/post_packet.py`).

## 6. The app in general

### A1. One owner action queue and a standard decision packet

- **Problem.** Owner actions are scattered across handoffs, reports and findings:
  - the D-034 spot-check and the blind-sample review (H-88e9f985);
  - review and merge of draft PRs #7 and #8;
  - phase 3 approval (D-029);
  - the trial retention date in F-PRIV-3dc357ce (about 2026-12-28, per H-acda00e3);
  - six open Codex findings (H-acda00e3).

  9 of 25 feedback records have no response or synthesis that names them (a filename search over `collaboration/responses` and `collaboration/synthesis`; heuristic). `PROJECT_STATUS.md` is titled "Phase 0, 2026-11-25" and has grown into a 59-line append-only log, with no list of what waits on the owner.
- **Change.**
  1. Add a short `docs/09_governance/OWNER_QUEUE.md` at the top of the status documents: one line per pending owner action, with the decision or finding it unblocks, the estimated minutes, and a link to the packet.
  2. Add a decision-packet template for proposals that ask for a decision: the question; the options; the measured numbers with intervals; the caveats (for example self-grading); the recommendation; *what the owner should check personally, and how long it takes*; and the decision text to record if accepted.

  The D-035 report already follows most of this.
- **Cost and risk.** An hour. No risk. Status wording changes are presentation, not decisions.
- **Touches.** REQ-11; D-009, D-010 (proposed).
- **Owner.** No to create it. The owner decides whether it replaces the status log's top section.

### A4. Spot-check page for D-034 and the blind sample

- **Problem.** The drafter decision waits on the owner's spot-check of at least 20 reference claims (D-034, D-035) and, as advised, part of the 60-claim blind sample. Today that means opening private JSON and Markdown files and the PDF pages separately.
- **Change.** A command that writes a private, self-contained HTML page under `data/`, as the editorial packet already does (`anki_evidence.posts packet`, STUDY_POST_WORKFLOW.md):
  - a seeded random sample of reference claims, each beside its page image with the quoted sentences highlighted;
  - three buttons: agree, disagree, unsure;
  - an export of the judgments as a small JSON file, whose aggregate is then recorded in the decision log.

  The same page can show blind-sample claims with the drafter label hidden. Rendering reuses the packet's `pdftoppm` path and hash checks.
- **Acceptance.** The owner can complete 20 checks in roughly 15 minutes (to be measured, not assumed), and the aggregate result goes into the decision log without any private text.
- **Cost and risk.** About a day, mostly reuse. The page holds source page images, so it stays private, like the editorial packet.
- **Touches.** D-034, D-035, REQ-13. It is also a small, early version of the phase 4 review screen (A2).
- **Owner.** No to build. The check is the owner's.

### A2. Phase 4 review screen: requirements from what has been measured

D-030 places the review screen in the existing loopback app. The measurements so far suggest these requirements for the phase 4 proposal:

1. **Group by paragraph.** Show the page image with the claim's spans highlighted, the W3 context sources in a second colour and the heading path. Each paragraph's claims appear together, so the paragraph is read once.
2. **Show both support scores and the class** (W4), the rule flags in plain words, and the drafter's trace (select and disambiguate steps; already stored in `candidates.trace_json`).
3. **Keyboard-first decisions:** accept, edit, reject with a reason code, merge with another claim, and "accept the remaining clean claims of this paragraph", which is allowed only for claims with no flags and the "supported by spans" class.
4. **Bind each decision to the exact revision hash** in a `decisions` table (proposal 4.1), with the reviewer's identity, rationale and time. That keeps the D-023/D-024 binding without the digest-then-approve chain.
5. **Measure reviewer time per decision.** The proposal's last metric, reviewer minutes per accepted claim, has only been estimated by a cost model so far. The screen should log the time between showing a claim and deciding on it, locally and as part of the decision record.
6. **Built-in audit sampling.** Every N-th decision is drawn from low-priority items, and reviewer agreement is recorded, as proposal section 8 recommends against queue-order bias.
7. **The stricter security model of `anki_evidence/queue.py`** (L4): exact Host and Origin, a CSRF token, a CSP on every response and quiet logs. Its write routes need more than the read-only reader's checks.

- **Cost and risk.** It is phase 4's main deliverable, so the cost is the phase. The risk is building review for every claim. Pair it with A3.
- **Touches.** REQ-04, REQ-06, REQ-13, REQ-14; D-023, D-024, D-029, D-030, D-031.
- **Owner.** **Yes**: phase 4 needs its own approval (D-029).

### A3. Demand-driven review with audit sampling

- **Problem.** See section 1: about 12 reviewer hours per chapter, and about 115 per book, if every candidate is reviewed.
- **Change.** Treat aligned candidates as a searchable, unapproved pool (FTS5 is already in the store). Review is triggered by a study need:
  - a concept profile, a post or an Anki proposal pulls the candidates linked to its concept or passage;
  - only those are reviewed, through A2.

  Alongside that, a small random audit sample per chapter (for example 30 claims, as in the blind review) estimates the pool's quality with a Wilson interval and is recorded. Nothing unreviewed reaches posts, cards or the feed: D-023's gate is unchanged.

  Optionally, and only by a new owner decision, the agent could do a first-pass triage of pooled candidates under a D-024-like delegation, with owner audits. That should not be the same model family and session that drafted them, given the self-grading caveat.
- **Cost and risk.** Mostly process. Code is a query from concepts and passages to candidates, plus the audit sampler. The risk is that rarely needed claims are never reviewed. That is acceptable, because only reviewed claims are ever used.
- **Touches.** REQ-04, REQ-06, REQ-13; D-023, D-024, D-029.
- **Owner.** **Yes**, because it changes how the review workload is defined. The optional agent pre-review would need its own decision.

### A5. Local learner events for recall practice

- **Problem.** The learner-facing side lags the extraction side. D-025 keeps recall practice in browser memory, and D-013 keeps the event store synthetic. So nothing records what was practised or recalled, and neither REQ-08 (learning events) nor REQ-17 (effectiveness beyond engagement) can collect evidence. The MVP's loop ends with "answer → log event → change later ranking" (MVP_SPECIFICATION.md), and that part has never run on real study.
- **Change.** An owner decision on a minimal real learner-data policy:
  - local-only events for the private reader's recall practice, stored in a Git-ignored store;
  - item ID, time, self-rating and an optional confidence rating, with no typed text unless chosen;
  - a retention rule and deletion command.

  A simple rule-based "due again" list for posts would follow. Anki stays the grader of Anki cards (D-012).
- **Cost and risk.** The code is small; the policy is the real work. The privacy risk is bounded by staying local and by the retention rule.
- **Touches.** REQ-06, REQ-08, REQ-15, REQ-17; D-012, D-013, D-025.
- **Owner.** **Yes.**

### G1. Collaboration records: an index and normalized states

- **Problem.**
  - There are 50 handoffs and about 45 task records, with no index.
  - Task states are free text: "completed", "complete", "Complete. Owner decisions recorded…" and long in-progress sentences. The protocol defines proposed, claimed, in_progress, blocked, completed and cancelled (AI_COLLABORATION_PROTOCOL.md, "IDs and states").
  - `collaboration/syntheses/` is empty beside `collaboration/synthesis/`.
  - Findings without responses are only found by search.
  - The decision log lists D-035 to D-016 newest-first after D-015, but D-016 to D-020 sit at the end in mixed order.
- **Change.**
  1. A read-only script writes `collaboration/INDEX.md`: tasks by state, findings without a response, handoffs by date and task.
  2. Normalize the `Status:` line to the protocol states, with the explanation on a separate line, for new records only, since old records are immutable.
  3. Add an index table to the decision log's section order note. Do not reorder existing entries: "Do not rewrite history".

  The protocol already anticipates an index once the file workflow proves useful.
- **Cost and risk.** A few hours. No risk to records, because nothing old is edited.
- **Touches.** REQ-11; D-010.
- **Owner.** No for the index script. A change to the protocol text itself goes to the owner.

## 7. Evidence into the decision log

The D-033 to D-035 entries cite reports by path and quote their key numbers, which works. Three small conventions would make the record easier to check later. None needs a decision; the lead can adopt them for new entries.

- Name the commit that holds the report. Report paths move and branches merge.
- Name the private run IDs (shortened) and file hashes the decision rests on. D-033 does this for the model digest; the reference-set and score-run hashes appear only in the reports.
- When a decision rests on agent-produced evidence (references, reviews, simulations), say so in a "Who produced the evidence" line. D-034 already requires a spot-check in that case, and the line makes it visible.

## 8. Not proposed

- Replacing MiniCheck, or adding an LLM-as-judge support check. Either would bring in a model family that might match a drafter. W4 addresses the measured problem first.
- Adopting a prompt-optimization tool (DSPy). D-030 requires a measured need, and the remaining gaps are about review and data boundaries, not prompts.
- Re-annotating the reference set with the same annotator. The D-034 spot-check is the agreed control.
