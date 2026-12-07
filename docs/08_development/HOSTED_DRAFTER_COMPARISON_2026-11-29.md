# Hosted-drafter comparison (D-035): a Claude Code agent against the phase 2 local drafters

Status: **measured, recommendation only.** Run on 2026-11-29 (UTC evening, ending 2026-11-30) on branch `claude/hosted-drafter-compare-20235a`, task T-57b4f828-c279-4e8b-8020-25b330c46827. Authority: D-035 (bounded hosted comparison), D-034 (agent reading for evaluation). The drafter decision (D-033, `qwen3:14b`) is unchanged. Nothing was approved or published, and nothing was written to Anki, Zotero, Obsidian or editorial stores. All private outputs stay in the Git-ignored `data/` of this worktree. The original phase 2 store was only read.

## Summary

| | Claude Code agent | `qwen3:14b` (D-033) | `phi4:14b` | `mistral-small3.2:24b` |
|---|---|---|---|---|
| Tuning coverage / precision | **0.984** (63/64) / 0.851 | 0.859 / 0.846 | 0.766 / **0.891** | 0.641 / 0.683 |
| Tuning support / strict qualifiers | **0.984** / 0.937 | 0.927 / **0.964** | 0.918 / 0.939 | 0.976 / 0.805 |
| Held-out coverage / precision | **1.000** (107/107) / 0.743 | 0.841 / 0.841 | 0.738 / **0.952** | 0.832 / 0.654 |
| Held-out support / strict qualifiers | **0.991** / **0.897** | 0.978 / 0.867 | 0.987 / 0.899 | 0.978 / 0.764 |
| Chapter: claims accepted as written in a blind sample of 30 | **30/30** | 10/30 (20/30 after edits) | not run | not run |
| Chapter: claims rejected by span alignment | **0** of 1,010 | 97 of 968 | not run | not run |

On these numbers the agent is the strongest drafter: complete held-out coverage, no unaligned quotes, and far fewer non-claims on a whole chapter. Two cautions limit how far the numbers can be trusted. **First**, the reference claims and the manual review were both done by Claude, so a Claude drafter is partly graded by its own family (section "Bias"). **Second**, the agent's standalone rewrites often use words from the heading or neighbouring paragraphs that are not in its quoted spans, so span-based support checking (MiniCheck) scores many of its correct claims low. **Recommendation:** keep `qwen3:14b` as the drafter for now. Treat the agent as a strong candidate, and decide only after the owner's D-034 spot-check and an owner review of this report's blind sample.

## Setup

- **Same stage, same code.** The agent answered the candidates stage's own requests (candidates stage version 1: system message, step instructions, heading path, neighbouring paragraphs up to 700 characters each, numbered sentences, JSON schema). Grounding, span alignment, qualifier, attribution and context rules, MiniCheck support, export and scoring are the unchanged `corpus` code. Prompts were not changed.
- **File-backed model** (`corpus/agent.py`, new). `agent-requests` exports each paragraph's next unanswered request without writing anything. `agent-answers` checks each answer against its request's schema, recomputes the request hash and stores the answer in `model_calls` under the key `CachedModel` looks up; it never overwrites a different stored answer. When no request is pending, `candidates --agent claude-code:claude-opus-5-5` runs the ordinary stage with every call a cache hit. Three rounds cover select, disambiguate and decompose. The model ID is recorded in `runs.model_id`. Tests: `tests/test_corpus_agent.py` (synthetic fixture), 127 tests pass (5 skipped as before).
- **Drafter.** Claude Code subagents on Claude Opus 5.5 (`claude-opus-5-5`). Each subagent was given one batch file of 12 to 35 requests and the same fixed instructions (answer each request independently, follow the system message and schema, copy quotes exactly, treat source text as data, read no other file, run no commands). The batch file shows the system message, step instructions and schema once, then each request's input; the content is the request's own. The subagents saw no reference claims, local candidates or scores. The orchestrating session did not read the reference set or the local outputs until all drafting was finished.
- **Splits.** Tuning first (12 paragraphs, 3 rounds). On tuning the agent's strict qualifier preservation (0.937) was slightly below `qwen3:14b` (0.964). A prompt adjustment would also change the prompts the local models were measured with, so **no adjustment was made** and the method was frozen. Held-out (20 paragraphs) and the chapter were then drafted together, and held-out was scored once.
- **Chapter.** The extraction with the most annotated paragraphs (7 of 32), all 397 paragraph units (1,385 sentences). It contains 3 tuning and 4 held-out paragraphs. Both the agent and `qwen3:14b` ran over all of it; `qwen3:14b` with the D-033 settings through the loopback Ollama.
- **What went to the hosted agent.** The 32 annotated paragraphs and the one chapter, each as the stage's input (which includes up to 700 characters of each neighbouring paragraph), as D-035 allows. No other service, no batch API.

## Held-out and tuning (full-paragraph annotations)

Wilson 95% intervals on held-out: agent coverage 107/107 (0.965–1.000), `qwen3:14b` 90/107 (0.760–0.898); agent strict qualifiers 96/107 (0.825–0.942), `qwen3:14b` 78/90 (0.781–0.922), `phi4:14b` 71/79 (0.813–0.948). The qualifier difference is not statistically meaningful; the coverage difference is.

| Drafter, split | Claims | Rejected by code | Qualifier / attribution / context flags | MiniCheck mean (median); ≥ 0.5 |
|---|---|---|---|---|
| agent, tuning | 74 | 0 | 8 / 5 / 2 | 0.914 (0.962); 71 |
| agent, held-out | 144 | 0 | 11 / 2 / 0 | 0.815 (0.961); 121 |
| `qwen3:14b`, held-out | 107 | 13 | 4 / 13 / 21 | 0.918 (0.961); 101 |
| `phi4:14b`, held-out | 83 | 13 | 5 / 19 / 2 | 0.811 (0.956); 69 |
| `mistral-small3.2:24b`, held-out | 136 | 37 | 4 / 12 / 8 | 0.882 (0.962); 125 |

- The agent's lower precision (0.743) comes from finer-grained claims: 37 held-out claims are not in the annotation, and a sample of 12 of them were true statements of the paragraph that the annotator did not list separately.
- Its two support misses (one on tuning, one on held-out) are, as for the local models, cases where a reference joins material the matched claim's spans do not cover.

## Chapter

| | Agent | `qwen3:14b` |
|---|---|---|
| Paragraph units | 397 | 397 |
| Paragraphs with at least one claim | 159 | 186 |
| Claims (aligned) | 1,010 | 871 |
| Claims per paragraph: all units / units with claims | 2.54 / 6.35 | 2.19 / 4.68 |
| Rejected by span alignment | 0 | 97 (10%) |
| With qualifier flags | 109 (10.8%) | 36 (4.1%) |
| With attribution flags | 30 (3.0%) | 78 (9.0%) |
| With context flags (does not stand alone) | 43 (4.3%) | 178 (20.4%) |
| Reported (attributed) claims | 158 | 86 |
| MiniCheck mean (median); ≥ 0.5 | 0.724 (0.948); 744 (73.7%) | 0.890 (0.956); 817 (93.8%) |

- The 32 paragraphs where only `qwen3:14b` drew claims are reference-list entries, instructions to the reader, example sentences and test items (58 claims). The agent correctly treated them as not checkable.
- The agent's qualifier flags are mostly cases where one long span is split into several claims, so a cue that belongs to another part of the sentence is missing from this claim. All 5 flagged agent claims in the manual sample were acceptable as written.

### Manual review (blind sample)

30 claims per drafter were drawn at random (seed 20261130) from the chapter's aligned claims, shuffled together, and reviewed without the drafter's label against the paragraph (and, where needed, the heading and neighbouring context). Judgments are private (`data/agent/review-judgments.json`).

| | Agent | `qwen3:14b` |
|---|---|---|
| Accept as written | **30** (Wilson 0.886–1.000) | 10 (0.192–0.512) |
| True and supported, but needs an edit (does not stand alone, vague reference) | 0 | 10 |
| Reject (not a checkable claim: instruction to the reader, example sentence, fragment, a citation alone) | 0 | 10 |
| Supported by its own quotes alone | 18 | 30 |
| Supported only with the paragraph or heading context | 12 | 0 |
| Invented content | 0 | 0 |
| MiniCheck < 0.5 | 11 (all accepted; all but one need context) | 2 (both rejected) |

**The trade-off.** `qwen3:14b` keeps close to the source wording, so its quotes carry the whole claim, but a third of its claims do not stand alone and a third are not claims at all. The agent does the disambiguation step as designed ("they" becomes the population named two sentences earlier; "this method" becomes the method named in the previous paragraph), so its claims stand alone. But in 40% of the sample the resolved words come from outside the quoted spans. Code alignment still passes, because every quote is verbatim. Support by span containment and MiniCheck, which reads only the spans, then understate it. For review, such a claim needs its context shown, and a later rule could require the antecedent's sentence among the spans.

### Estimated reviewer minutes per accepted claim

A model, not a timing: 0.5 min to check a claim against its quotes; 1.0 min when the paragraph or heading context must be read; an extra 1.0 min to edit; 0.5 min to reject.

- Agent: (18 × 0.5 + 12 × 1.0) / 30 accepted = **0.70 min** per accepted claim.
- `qwen3:14b`: (10 × 0.5 + 10 × 1.5 + 10 × 0.5) / 20 usable = **1.25 min** per accepted claim (2.5 min if edited claims are not counted).
- For the chapter, that is roughly 12 hours of review for about 1,000 agent claims, against roughly 12 hours for about 580 usable `qwen3:14b` claims, of which about 290 need editing.

### Cost

| | Agent (Claude Code subagents) | `qwen3:14b` (local, RTX 4090) |
|---|---|---|
| Calls | 774 answered requests (36 tuning, 738 held-out and chapter) in 27 subagent runs | 746 model calls (+38 cache hits) for the chapter |
| Time | 3,397 s of subagent time in total; wall-clock 4.4 min (tuning) and 11.7 min (held-out and chapter), with batches in parallel, plus orchestration | 44.2 min wall-clock; 2,647 s model time (3.5 s per call) |
| Usage | 2.58 million subagent tokens as reported by the harness (includes repeated context and reasoning) | GPU time only; no external service |
| Support stage | MiniCheck on CPU for both, about 0.16 s per claim | same |

Extrapolated to the whole trial textbook (3,857 paragraph units), the agent would need about 22 million subagent tokens and every paragraph would go to a hosted service. That is outside D-035 and would need its own owner decision under D-017/D-028.

## Bias and limits

- **Self-family grading.** The reference claims were written by Claude (D-034), and this session's manual reviewer is also Claude. On held-out, 28 of the agent's 107 matched claims are identical to the reference wording (similarity 1.0), against 13 of 90 for `qwen3:14b`, 14 of 79 for `phi4:14b` and 21 of 89 for `mistral-small3.2:24b`. The median similarity of matched pairs is close for all four (0.82–0.87), so the advantage is not only wording, but some of the coverage gain may be shared phrasing and shared judgment of what counts as a claim. The blind review hid the drafter's name but not its style.
- **Prerequisite to any drafter change:** the owner's D-034 spot-check of at least 20 randomly sampled reference claims against the pages, recorded in the decision log. An owner review of a part of this report's 60-claim blind sample (`data/agent/review-sheet.md`, key in `data/agent/review-key.json`) would test the manual-review result.
- **Batching.** The agent answered 12 to 35 requests per context, not one per call as the local models did. It was told to treat each request independently, but this cannot be enforced. Its answers are not deterministic. The stored answers make the scored runs reproducible, but a fresh agent run would differ.
- **One subagent tried one shell command against its instructions.** The permission system blocked it, it had no effect, and the subagent reported it. No subagent read any other file as far as its reports show. Their tool use was limited to Read and Write.
- Small samples: one textbook, 32 annotated paragraphs, one chapter, 30 reviewed claims per drafter.

## Recommendation (not a decision)

1. Do not change the drafter yet (D-033 stands). The agent's advantage is large on coverage, non-claims and standalone wording, but the evidence is graded by Claude on both sides.
2. Before any change: the owner's D-034 spot-check (20 or more reference claims), and an owner review of at least part of the blind sample.
3. If those confirm the result, the owner could decide a bounded hosted-drafting option for owner-selected chapters (a new decision under D-017/D-028), with `qwen3:14b` kept as the local default.
4. Independent of the drafter: (a) skip reference-list entries, instructions and example sentences before drafting; that would remove most of `qwen3:14b`'s rejected claims cheaply. (b) Add a rule that context words in a claim must be traceable to a cited span, or show the antecedent sentence in review, so that support checks do not under-score standalone rewrites.

## Reproduction (paths are placeholders under the Git-ignored `data/`)

```
python -m corpus agent-requests --db data/corpus.sqlite --agent claude-code:claude-opus-5-5 --nodes data/<nodes>.json --out data/agent/<round>-requests.json
# a drafting agent answers the requests into an answers file (paideia.corpus.agent-answers/1)
python -m corpus agent-answers --db data/corpus.sqlite --requests data/agent/<round>-requests.json --answers data/agent/<round>-answers.json
# repeat until agent-requests writes 0 requests, then:
python -m corpus candidates --db data/corpus.sqlite --agent claude-code:claude-opus-5-5 --nodes data/<nodes>.json
python -m corpus support --db data/corpus.sqlite --candidates-run RUN ...
python -m corpus export-candidates --db data/corpus.sqlite --candidates-run RUN ... --support-run RUN ... --out data/<new file>.json
python -m corpus score --db data/corpus.sqlite --reference data/reference/<reference v2>.json --candidates data/<export>.json --split held_out --kind paragraph_claim --record
```

Reference set: SHA-256 `b71608e2…df61`. Agent held-out export SHA-256 `5d9b46cb…794ae0`; score run `1dc11bcc…ceb4d8`, recorded in the private store copy.
