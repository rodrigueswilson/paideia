# Rule hash, support-run selection, pre-filter and context sources (C1, C2, W1, W3)

Status: **implemented on a branch, measured on stored runs; not adopted.** 2026-11-29. Task T-ccc8b40c-a1b8-42fe-9a66-166706796fe2, branch `claude/improvement-review-7f26bd`. The owner asked for these four items from `IMPROVEMENT_PROPOSALS_2026-11-29.md`. None of them changes a prompt, the drafter (D-033) or an acceptance criterion (D-029). The pre-filter is **off by default**: turning it on for real runs is the lead's adoption step, under the adoption rule. Nothing was approved or published, no model was called, and the D-035 store was opened read-only.

## What changed

### C1. The method hash covers the imported rule code

- Before, the candidates stage hashed its own source and `corpus/checks.py` only. Now it hashes an explicit list of rule modules: `corpus.checks`, `corpus.scorer`, `corpus.text`, `book_chapters.sentence_evidence` and the new `corpus.prefilter` (`RULE_MODULES`, `rules_sha256` in `corpus/candidates.py`). The run parameters record one hash per module under `rules_sha256`.
- Editing a qualifier cue, the citation year pattern or a pre-filter rule now starts a new run. Model calls still come from the cache, so a rerun costs seconds.
- Every existing candidates subject re-runs once on its next call, because the method hash changed. Recorded D-033 and D-035 runs keep their old hashes and rows.
- Test: `RuleHashTest` patches the hash of `corpus.scorer` and expects a new run with zero model calls.

### C2. The support run behind the queue is explicit

- `support_run_for` picks the support scores. A named run must be a complete support run of that candidates run. Otherwise the latest complete run is used, but only when one checker scored the run. When two checkers have scored it, `queue`, `export` and `export-candidates` refuse and ask for `--support-run`. Before, scores were merged by `rowid`, so the last run won silently.
- Each export now records its `support_run`. The `support_runs` of `export_many` list the runs actually used.
- Tests: `SupportRunSelectionTest`.

### W1. Deterministic pre-filter (`corpus/prefilter.py`, version 1)

The pre-filter sets a skip reason before any model call. A unit is skipped only when the whole unit matches one of these rules:

| Reason | Rule |
|---|---|
| `reference_section` | A heading in the path names a reference list: "References", "Bibliography", "Works cited" and similar. Numbering is ignored; the match is exact, so "References to feedback" is kept. |
| `reference_entry` | An "Author, A. B., & ..." or "Author, A. (year)" opening with a year in parentheses. Or a DOI or URL with a year, in a unit of up to three sentences. "However, A. Smith (2001) found..." is kept. |
| `questions_only`, `instruction` | Every sentence is a question or an imperative addressed to the reader ("Think about...", "List three..."). The first word must be one of a fixed list of reader verbs. Not counted as imperatives: "List learning is...", "Compare that with...", "Think-aloud protocols...". |
| `answer_option` | A list item of up to 15 words lettered "a)", "(b)" or "C.". |
| `example_sentence` | A list item that is entirely one quoted sentence. |
| `fragment` | At most four words, with no sentence-final mark or fewer than three words: labels, caption remnants, lone terms. A short punctuated sentence is kept. |

- **Recording.** Skipped units go to a new `skipped_units` table, with run ID, node ID and reason. They count in the run summary and appear in exports. They still appear as neighbouring text in other units' prompts, so the other prompts, and their cache entries, do not change.
- **Options.** `candidates`, `agent-requests` and `paragraphs` take `--prefilter 1` (default `off`). `paragraphs --prefilter 1` reports the skip counts by reason without running anything.
- **Store.** Schema 5 adds `skipped_units` and `candidates.context_sources_json`. A schema 4 store is upgraded in place, and its rows are kept.

### W3. Context sources (`corpus.checks.context_sources`)

- **The check.** For every aligned claim, each content word that is not in the claim's own spans is looked up in this order:
  1. the paragraph's other sentences (recording the sentence ID);
  2. the heading path;
  3. the neighbouring text that the model saw.
- **Matching.** Words are compared after the existing normalization and a light suffix fold: "learners" matches "learner", "spaced" matches "space".
- **Unsourced words.** A word found nowhere is listed under `unsourced`, as written in the claim, giving the flag `unsourced_terms:<word>`.
- **Storage and queue.** The result is stored per candidate and exported as `context_sources` and `unsourced_terms`. The review queue sorts on unsourced words after the rule flags and before support.
- **What it never does.** It never rejects a claim. It isn't a support check, and synonyms count as unsourced.

## Measured on the stored D-035 chapter (counts only)

Inputs:
- the D-035 agent chapter run (397 paragraph units, 1,010 aligned claims);
- the D-033 `qwen3:14b` chapter run on the same extraction (871 aligned claims);
- the reference set v2 with its 32 annotated paragraphs (the tuning and held-out node lists).

All of these were read in place. Nothing was re-drafted.

### W1 acceptance

| Measure | Result | Target |
|---|---|---|
| Annotated paragraphs skipped | **0 of 32** (0 reference claims lost) | 0 |
| Chapter paragraphs skipped | **202 of 397** (50.9%) | report |
| By reason | 132 `reference_section`, 57 `fragment`, 9 `questions_only`, 4 `instruction` | report |
| Agent claims in skipped paragraphs | **0 of 1,010** | 0 |
| `qwen3:14b`-only paragraphs caught | **11 of 32** (15 of their 58 claims) | report |
| `qwen3:14b` claims in skipped paragraphs | 15 of 871 | report |

- **Cost.** The pre-filter costs no model call and saves at least one call per skipped unit: 202 select calls, about 21 minutes per chapter at 6.3 s per call.
- **Against the W5 triage.** For this chapter, the pre-filter removes about as many paragraphs as the local triage step did (194 kept by triage, 195 kept here) and loses none of the agent's claims; the triage lost 0.8%. Whether the kept paragraphs are the same set was not measured.
- **The 21 missed `qwen3:14b`-only paragraphs** were examined by features only, never by text. None holds a year, so they aren't reference entries. Most are four to nine words with sentence punctuation, and several address the reader as "you".
  - Skipping every unit of up to four words would catch 4 more of them (up to five words: 6, but then one agent claim is lost).
  - But a plain word count also skips real short claims, which the synthetic test shows: "Spacing helps adult learners." is four words. So the `fragment` rule keeps short punctuated sentences, and catches none of these.
  - So those paragraphs are left to the drafter or to W2 and W5.
- **Tuning caveat.** The `fragment` rule was tuned on this same chapter, so these numbers are optimistic for other books. That is why the pre-filter stays off by default.

### W3 acceptance

| Measure | Agent | `qwen3:14b` |
|---|---|---|
| Aligned claims | 1,010 | 871 |
| With at least one traced word | 495 (49.0%) | 76 (8.7%) |
| With unsourced words | 198 (19.6%) | 54 (6.2%) |
| Traced words by source: other sentence / heading / neighbour | 1,039 / 125 / 172 | 153 / 21 / 97 |
| With a context flag (pronoun or connective opener) | 43 | 178 |
| ... of which traced | 18 | 7 |

The two drafters differ in the expected direction. The agent writes standalone claims, which borrow words from context in half its claims. `qwen3:14b` copies its spans and leaves pronouns, so it has a higher context-flag rate.

**Not checked:** the W3 sample gate, that the 12 context-dependent claims in the 30-claim agent blind sample get context sources. It needs the private review judgments, and this session was not permitted to open them. The lead (or the owner) should run it from the judgments file. The unsourced rate (19.6% for the agent) hasn't been checked for false positives, so `unsourced_terms` must not become a rejection rule.

## Checks run

- `python -m unittest discover -s tests`: 139 tests, OK (5 skipped, as before; 127 before this change). New: `tests/test_corpus_rules.py` (11 tests) and a schema 4 to 5 upgrade test.
- The measurements above came from a read-only script over the D-035 store. It printed counts only and isn't committed, because it names private paths. It can be rebuilt from `candidates.paragraph_units`, `prefilter.classify` and `checks.context_sources`.

## Next steps (lead)

1. Run the W3 sample gate from the private judgments.
2. Decide by the adoption rule whether to run phase 2 with `--prefilter 1`. A held-out run with the pre-filter on should give the same scores, because no annotated paragraph is skipped. Confirm that with one `qwen3:14b` held-out run (all cache hits).
3. W2 (offline escalation simulation) can now include "pre-filter plus each option" from the stored runs.
4. W4 can build its second premise from `context_sources.sentence_ids`.
