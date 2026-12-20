# R3 verifying pass: corpus-wide definitions and held-out precision (2026-12-19)

Decision D-065 as amended on 2026-12-19. Code: `corpus/concept_verify.py`. Tests: `tests/test_corpus_concept_verify.py`. Task: T-ccc94b23. First run: [R3_CONCEPT_CANDIDATES_EVAL_2026-12-13.md](R3_CONCEPT_CANDIDATES_EVAL_2026-12-13.md).

The store is the same Git-ignored 44-source retrieval trial store as the first run, so the two sets of figures can be compared. The twelve sources ingested on 2026-12-19 are not in it.

## Method

Every model call goes to `qwen3:14b` (Ollama digest `bdbd181c33f2`, greedy, thinking off) and is cached in `model_calls`. The run made 5,418 calls in about 1 h 20 min on the RTX 4090.

1. **Verdict.** Each of the 2,529 candidates is shown with up to three context windows and given one category: domain concept; descriptive phrase; everyday word; study-specific variable or condition; test or instrument; statistic or measure; person, place or language; fragment or garbled; too vague. The model writes a short reason before choosing.
2. **Definition, corpus-wide.** This step runs for domain concepts only. The R2 default search (BM25 + Qwen3-Embedding-0.6B, RRF, then a bge-reranker on the top 100) runs on "What is X? Definition of X." It returns up to five units, and up to two units that held a first-run defining span are added. The model then either picks a passage and copies one defining quote, or answers none.
3. **Grounding (code).** The quote must align exactly with that unit's text (`checks.locate`). It must contain the label or an alias, be longer than the label plus 8 characters, and be at most 500 characters. Anything else is recorded as `failed_check`.
4. **Confirmation.** A second call sees only the term and the quote, and answers whether the quote defines the term: `defines`, `partial` or `no`. A `no` drops the definition.
5. **Merge labels.** Each of the 407 merge candidates is labelled `same`, `broader_narrower` (with which side is broader) or `related`/`unrelated`. A label is never itself a merge.
6. **Queue.** It holds the domain concepts with a kept definition. Full definitions come first, then concepts found in more sources, then alphabetical order.

Tuning used a separate set of 80 trial candidates and 80 merge pairs. The method was frozen before the full run. Concept, alias and merge rows all remain `candidate`, and the `decisions` table is empty (D-042). All 548 kept definitions were re-checked against their unit text, and none was misaligned.

The approved plan had cheap pre-filters before any model call: source spread, appearing in a heading or front matter, and rare words. Instead, every candidate was verified. Source spread is used only for ranking. A rare-word filter would have needed a new dependency, so there is none.

## Counts

| Step | Count |
|---|---|
| Candidates verified | 2,529 |
| Domain concept | 1,878 |
| Descriptive phrase / everyday word / study-specific | 230 / 124 / 105 |
| Statistic / test / person-place-language / fragment / too vague | 113 / 55 / 11 / 9 / 4 |
| Definition kept (queue) | **548** (276 `defines`, 272 `partial`) |
| from search / from the first-run span | 517 / 31 |
| No definition offered | 1,063 |
| Quote failed the code check | 211 |
| Quote not confirmed | 56 |
| Merge labels: same / broader-narrower / related / unrelated | 60 / 138 / 205 / 4 |

## Held-out precision

The sample was drawn with seed 20261219 after the full run: 100 concepts from the queue, and 40 merge pairs from each of the `same` and `broader_narrower` labels. It excludes the first run's sample and the tuning slice, with zero overlap. Four agent judges graded it against the first run's rubric. Each item had one judge, and judges did not see the verifier's labels. The rubric copy adds only a `broader` field. These are evaluation labels, not D-042 decisions. No owner spot-check has been done yet (D-034).

The first run sampled all 2,529 candidates. This run samples the 548-concept queue. Both figures therefore measure what a reviewer would face.

| Measure (n = 100) | First run | Verified queue | 95% CI |
|---|---|---|---|
| Is a domain concept | 0.46 | **0.64** | 0.54–0.73 |
| Is a concept with a defining or partly defining span | 0.24 | **0.54** | 0.44–0.64 |
| Is a concept with a span that fully defines it | 0.08 | **0.27** | 0.18–0.36 |

| Subset | n | Concept | Concept with defining span | Fully defined |
|---|---|---|---|---|
| Verifier said `defines` | 45 | 0.73 | **0.69** (0.56–0.82) | 0.44 |
| Verifier said `partial` | 55 | 0.56 | 0.42 (0.29–0.55) | 0.13 |
| Found in 1 source | 77 | 0.60 | 0.52 | 0.27 |
| Found in 2 or more sources | 23 | 0.78 | 0.61 | 0.26 |

| Verifier merge label | n | Judged same | Judged broader/narrower | Judged related | Agreement (95% CI) |
|---|---|---|---|---|---|
| `same` | 40 | 35 | 1 | 4 | **0.88** (0.78–0.98) |
| `broader_narrower` | 40 | 3 | 20 | 17 | 0.50 (0.35–0.65) |

On the 20 pairs where both agree on broader/narrower, the direction matches in 18 (0.90).

### Coverage: what the filter loses

The first run's 100 graded candidates were left out of tuning and sampling. Their 2026-12-13 grades were made blind to this method, so they show what the verifier keeps:

- **Verdict:** all 46 real concepts were judged domain concepts, so the verdict lost none. Of the 54 non-concepts, it rejected 30.
- **Definition:** only 16 of the 46 real concepts reached the queue (0.35). For the other 30, no definition was found or kept.
- **Old sample in the queue:** 21 items reached it, and 16 of those are real concepts (0.76).
- **Whole corpus:** applying the first run's 0.46 to all 2,529 candidates gives about 1,160 real concepts. The queue holds about 350 (0.64 × 548). That roughly agrees with the 0.35 above.

## Findings

1. **Precision more than doubled.** The share of real concepts with a defining span rose from 0.24 to 0.54, and the share fully defined from 0.08 to 0.27. The verifier's `defines` half reaches 0.69, about two useful items for every reject. The queue is already ordered with that half first.
2. **The verdict step is safe and the definition step is the bottleneck.** No real concept was dropped at the verdict. About two-thirds lose out because the 44 papers hold no defining passage that search and the drafter can find. Many are defined in books or works that aren't in this store.
3. **`partial` definitions are weak (0.42).** They are often example lists or properties. They may suit a "described in" link better than a definition.
4. **The `same` label is a usable merge queue (0.88).** The first run had 0.31 `same` among embedding pairs. The `broader_narrower` label is only 0.50, with most misses judged `related`, but its direction is reliable. It can feed hierarchy candidates for R4, but it is not good enough to accept as it stands.
5. **Single-source concepts are no longer mostly noise.** Their precision rose from 0.16 to 0.52, which supports not cutting them with a source-spread filter.

## Revisions after an external review (v2 and v3, 2026-12-19)

The owner shared a NotebookLM review of the high-confidence slice. Its specific complaints checked out against the data:
- a quote defining a longer term ("voicing" quoted the definition of *voicing change*);
- duplicates;
- table rows that give only examples;
- one book's descriptions of particular learners' errors;
- study variables.

Tracing the concepts it listed as missing showed that many had been found but lost at the code check. On the owner's "Fix and rerun", the alignment step changed:

- **v2.**
  - The quote may align with any shown unit, not only the one the drafter numbered.
  - If the full quote doesn't align, its longest opening that does (at least 60% of its words) is kept, so a quote the drafter tidied near its end still counts.
  - The term may match by stem (epenthesis / epenthetic).
  - A quote whose first mention of the term is part of a longer concept label is rejected (`longer_term`).
  - A table row is at most `partial`.
  - Failure reasons are recorded.
- **v3.** A quote copied across a hyphenated line break ("environ- ment") now aligns. Before, `checks.locate` joined the hyphen in the quote but not in the text, so such a quote never aligned. 167 units have such breaks. `checks.locate` itself is unchanged, and other stages that use it may have the same issue.

Results (v3 against v1):
- **Queue:** 548 → 596. 65 concepts were added, at 0.49 judged precision (agent pilot report). 16 were removed: duplicates, `longer_term` cases and two non-concepts.
- **Earlier held-out sample:** of its 100 items, 98 remain, and the 2 removed were judged non-concepts.
- **Recall on NotebookLM's 121-concept list:** 87 → 89. The list is partly built from our own file, so it flatters us.

Then an agent pilot (D-067) compared Claude Code agents with this pipeline on three sources. See [R3_AGENT_PILOT_2026-12-19.md](R3_AGENT_PILOT_2026-12-19.md).

## Candidate next steps (not done)

- An owner spot-check of a slice of the agent grades (D-034) before these figures decide a method.
- Review order: `defines` items first (276), then `same` merges (60).
- **Owner decision, 2026-12-19:** "We will leave the insufficient concepts as they are. If we need to define them later, we will look for new sources and definitions." The 1,063 domain concepts with no kept definition stay `candidate` with their verdicts, outside the review queue. Nothing is deleted. Coverage is not pursued in bulk: a definition is sought, from a new source if needed, only when a concept is needed. A retrieval-store rebuild with the twelve 2026-12-19 sources is therefore not a pending step for coverage.
- R4 relations need their own approval (D-029).
