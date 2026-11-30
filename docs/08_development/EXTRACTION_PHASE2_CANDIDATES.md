# Extraction redesign, phase 2: span-first candidates and independent checks

Status: **accepted by the owner on 2026-11-29 (D-033)**; implemented and measured on 2026-11-29 on branch `claude/pipeline-phase2-extraction-c16806`, task T-5b5e703f-2513-4b80-b84c-b4584f5b4de0. Scope: D-029. Model rule: D-028. Dependency rule: D-030. Lead: D-032. Nothing in this phase approves, publishes or writes outside the corpus store. No source text was sent to an external service by the pipeline. The agent's in-session reading for annotation is covered by D-034.

**Result against the D-029 acceptance test (held-out, full-paragraph annotations):**

| Criterion | Baseline (best phase 0 run per measure) | Phase 2, `qwen3:14b` | Verdict |
|---|---|---|---|
| Coverage ≥ 5× baseline | 0.047 (5 of 107) | **0.841** (90 of 107), 18× | **Met** |
| Support ≥ baseline | 1.000 (5 of 5; 95% interval 0.57–1.00) | **0.978** (88 of 90; 0.92–0.99) | **Not met as written.** No statistically meaningful drop. |
| Strict qualifier preservation > baseline | 0.333 (1 of 3) | **0.867** (78 of 90) | **Met** |

The support criterion is missed by two matches out of 90. In both, the reference claim joins two sentences and the model wrote one correct claim per sentence, so the matched claim's spans hold only one of the two sentences (support is measured by span containment). Neither miss is an unsupported statement. The baseline's 1.000 rests on 5 matches. The proposal's adoption rule ("without a statistically meaningful drop in support") is met, but the literal ≥ is not. The owner accepted phase 2 on that reading (D-033).

## What was built (all in `corpus/`)

| Module | Role |
|---|---|
| `models.py` | Model interface. `OllamaModel` sends chat messages and a JSON schema to a local Ollama `/api/chat` (structured outputs; loopback hosts only; temperature 0, seed 0, thinking off, `num_ctx` 8192) and validates the reply against the schema again. `ScriptedModel` is the deterministic offline stand-in for tests. `CachedModel` stores every response in `model_calls` under the SHA-256 of the full request, committed at once, so reruns and interrupted runs repeat no finished call. |
| `candidates.py` | The `candidates` stage. The unit is a paragraph: a `text` or `list_item` node and the sentences that start in it, so a sentence across a page break stays whole and belongs where it starts. The model sees the heading path, the paragraphs on either side (700 characters each) and the numbered sentences, and works in three Claimify-style calls (select → disambiguate → decompose), each with an enforced schema. Each claim returns its spans as `{sentence number, verbatim quote}`. The stage then grounds and checks every claim (below), stores aligned and rejected claims in `candidates`, and records the run with `model_id`, input hash and method hash. The method hash covers the prompts, the stage code, the rules' source (`checks_sha256`), the model's digest and options, and the paragraph selection. Also `queue`, `export`/`export_many` (`paideia.corpus.candidates/1`, which the scorer reads, with `"approved": false`) and `record_model_selection`. |
| `checks.py` | Span alignment and deterministic rules. `locate` finds each quote in the stored sentence text (exact, then case-folded, then typographic) and records offsets. A claim with any quote that does not align, or that names a sentence outside the paragraph, is rejected with its reason. `qualifier_flags` reuses `corpus.scorer.qualifier_check`. `attribution_flags`: a reported claim must have each citation's first author and year in a callout inside its own quoted spans, and a callout in a neighbouring sentence, or elsewhere in the same sentence, is not enough. Resolving callouts to reference entries is phase 3. `context_flags` (added after the tuning review) flags a claim that opens with a pronoun, demonstrative or connective and so does not stand alone. |
| `support.py` | The `support` stage. MiniCheck-Flan-T5-Large scores whether each aligned claim follows from its own supporting sentences, using the input format and label tokens of the authors' code. It runs on CPU through the installed `transformers` and refuses to run when the checker's model family matches the drafter's. Scores go to `candidate_checks` and only sort the queue (fewest rule flags first, then highest support score). |
| `annotation.py` | Reproducible full-paragraph sample (`sample`), annotator worksheet (`template`) and `merge` into a new reference file. |
| `store.py`, `runner.py`, `scorer.py`, `cli.py` | Store schema 4 (`candidates`, `candidate_checks`, `model_calls`); `runs.model_id` filled for model-backed stages (phase 1 method hashes unchanged); scorer `--kind`; new commands `candidates`, `support`, `export-candidates`, `paragraphs`. |

Commands (paths are placeholders under the Git-ignored `data/`):

```
python -m corpus paragraphs --db data/corpus.sqlite --extraction ID [--ids]
python -m corpus candidates --db data/corpus.sqlite --model qwen3:14b (--extraction ID [--nodes ids.json] | --nodes {extraction: [node IDs]}.json)
python -m corpus support --db data/corpus.sqlite --candidates-run RUN [--candidates-run RUN ...]
python -m corpus export-candidates --db data/corpus.sqlite --candidates-run RUN ... [--support-run RUN ...] --out data/<new file>.json
python -m corpus score --db data/corpus.sqlite --reference data/<reference>.json --candidates data/<export>.json --split held_out --kind paragraph_claim --record
```

`candidates` needs a local Ollama serving on 127.0.0.1. It is the only command that calls a model, and the tests never call one.

## Reference set: full-paragraph annotations

The phase 1 reference set (35 frozen items, SHA-256 `67d25f72…11bd`) has one target per passage, so it cannot measure coverage. Phase 2 adds `paragraph_claim` items: every checkable claim of a sampled paragraph, each with verbatim sentence-ID spans, its attribution and, through the claim text, its qualifiers.

- Sample (`corpus.annotation.sample`, seed 20261129):
  - held-out: all 11 paragraphs that hold the frozen held-out anchors plus 9 random prose paragraphs (114 sentences, **107 claims**);
  - tuning: 8 of the 26 tuning-anchor paragraphs plus 4 random ones (61 sentences, **64 claims**).

  No paragraph is in both splits.
- New file: SHA-256 `b71608e20f53bb1f39200abc524dad8e5ef17bf7338a8d503a9d16be0d19df61`. It holds the 35 frozen items unchanged plus the 171 new items, and is stored privately under `data/reference/`.
- **Annotator and order.** The agent (Claude Code) annotated every paragraph before any drafter ran and did not change the file afterwards. The drafters' prompts were written by the same agent. To annotate, the agent read the sampled paragraphs in its session, as earlier sessions did when building the frozen targets and checking pages. That is the one point where source text reached a hosted model. D-034 records the practice as acceptable and requires an owner spot-check of at least 20 sampled reference claims before this set decides a model choice involving a Claude drafter. A second annotator has not checked the set yet.
- Known flaws, kept rather than edited after scoring:
  - one reference lists a single year where the source cites two;
  - two references join two sentences that the models reasonably split (the support misses above).

## Model selection (D-028)

Candidates were local open-weight models that fit in 24 GB, served by Ollama 0.40.19 with the default Q4_K_M quantization. One drafting method throughout: candidates stage version 1 prompts, greedy decoding, thinking off. The tuning split was used for every design choice. Held-out was scored once per model, after the method was frozen.

| Model (Ollama digest) | Split | Coverage | Precision | Support (containment) | Strict qualifiers | Attribution | Rejected claims |
|---|---|---|---|---|---|---|---|
| `qwen3:14b` (`bdbd181c33f2`) | tuning | **0.859** (55/64) | 0.846 | 0.927 (51/55) | **0.964** (53/55) | 0.836 | 4 |
| `phi4:14b` (`ac896e5b8b34`) | tuning | 0.766 (49/64) | **0.891** | 0.918 (45/49) | 0.939 (46/49) | **0.939** | 7 |
| `mistral-small3.2:24b` (`5a408ab55df5`) | tuning | 0.641 (41/64) | 0.683 | **0.976** (40/41) | 0.805 (33/41) | 0.927 | 31 |
| `qwen3:14b` | held-out | **0.841** (90/107) | 0.841 | 0.978 (88/90) | 0.867 (78/90) | **0.922** | 13 |
| `phi4:14b` | held-out | 0.738 (79/107) | **0.952** | **0.987** (78/79) | **0.899** (71/79) | 0.899 | 13 |
| `mistral-small3.2:24b` | held-out | 0.832 (89/107) | 0.654 | 0.978 (87/89) | 0.764 (68/89) | 0.899 | 37 |

Every candidate's spans aligned (span alignment 1.0). Claims whose quotes did not align were rejected by code before scoring.

**Choice: `qwen3:14b`.** It had the highest tuning coverage and strict qualifier preservation, and its tuning support lies within the other models' 95% intervals. Held-out confirms the coverage ranking. `phi4:14b` is the more precise and conservative alternative: fewer claims, fewer that do not stand alone (2 against 21 on held-out), and higher held-out support and qualifier preservation, but 10 points less coverage. The choice is recorded in the store as a `model_selection` run.

**Prompt variant tried and not adopted.** A second prompt version asked for standalone, single-proposition wording. On tuning with `qwen3:14b` it halved the claims flagged as not standalone (15 → 7), but coverage fell from 0.859 to 0.688 and strict qualifier preservation from 0.964 to 0.841 (qualifiers such as "many" and "most" were dropped). Under the proposal's rule a change that loses qualifier preservation is not adopted, so the stage keeps the version 1 prompts. The new `context_flags` rule sorts such claims down the review queue instead.

**Frozen held-out items (secondary view).** On the 10 frozen held-out targets, `qwen3:14b` matches 8 (the phase 0 runs matched 1 and 4). Support (4 of 8) and strict qualifiers (2 of 8) are low there, because those targets are long multi-sentence passages and the phase 2 claims are single propositions that match only part of each.

**Support scores.** MiniCheck's mean score over aligned `qwen3:14b` held-out claims is 0.92, and 101 of 107 score at least 0.5. Its median barely differs between matched and unmatched claims (0.96 and 0.94), because unmatched claims are mostly true claims the annotation did not list, not unsupported ones. The score is useful for sorting outliers, not as a quality gate, which is how phase 2 uses it.

**Cost.** Mean time per model call on the RTX 4090: `phi4:14b` 5.1 s, `qwen3:14b` 6.3 s, `mistral-small3.2:24b` 8.8 s. A paragraph takes up to three calls, so `qwen3:14b` needs about 19 s per paragraph, roughly 20 GPU-hours for the 3,857 paragraph units of the trial textbook. MiniCheck on CPU took about 0.16 s per claim.

## Dependency review (REUSE_POLICY, D-030)

| Component | Exact version / source | License | Dependencies and platform | Security | Maintenance | Decision |
|---|---|---|---|---|---|---|
| Ollama | v0.40.19 Windows zip, SHA-256 `0114b9f1…a308` checked against the published value | MIT | Self-contained binary with CUDA libraries, unpacked outside the repository; no installer, no service, nothing in the shared venv | Served on 127.0.0.1 only, cloud features disabled (`OLLAMA_NO_CLOUD`), models stored outside the repository. `OllamaModel` refuses non-loopback hosts. First start generated a local key pair in the user profile; no account or sign-in. | Active (release 2026-11-26) | Adopted as the local runtime (phase 2 only) |
| `qwen3:14b` | Ollama digest `bdbd181c33f2`, Q4_K_M; upstream Qwen/Qwen3-14B | Apache-2.0 (model card and Ollama license layer) | Runs in Ollama | Weights only (GGUF); no code executed | Upstream updated 2025-07 | Adopted as drafter |
| `phi4:14b` | digest `ac896e5b8b34`, Q4_K_M; upstream microsoft/phi-4 | MIT | Runs in Ollama | Weights only | Updated 2026-07 | Evaluated; kept as alternative |
| `mistral-small3.2:24b` | digest `5a408ab55df5`, Q4_K_M; upstream Mistral-Small-3.2-24B-Instruct-2506 | Apache-2.0 | Runs in Ollama | Weights only | Updated 2025-12 | Evaluated; not chosen |
| MiniCheck-Flan-T5-Large | lytang/MiniCheck-Flan-T5-Large revision `96eafd01cee2`, weights and tokenizer files only (3.1 GB) | MIT (weights); base model Flan-T5-Large Apache-2.0; MiniCheck code Apache-2.0 (not installed; scoring reimplemented from it in 30 lines) | Uses the venv's existing `transformers` 4.57.6 and CPU torch 2.15. The `minicheck` package (which pulls in vLLM and NLTK) is not installed. | Weights are a PyTorch pickle loaded with torch's default `weights_only` loading; the model repository's Python files were not installed or run (one was read as reference for the input format) | Last updated 2024-12 | Adopted as the support checker |
| Gemma 3 | — | Gemma Terms of Use (custom) | — | — | — | Not evaluated: license is not a standard open license |

No Python dependency was added to the repository. The schema check in `models.py` is a 40-line validator for the schema subset the prompts use. `jsonschema` is present in the venv only transitively and was not adopted as a direct dependency.

## Limits and open points

- One textbook, 32 annotated paragraphs, one annotator who also wrote the prompts. The intervals in the tables are Wilson 95% intervals on these counts. A second annotator's spot-check of the references is advisable before comparing a hosted model's output against this set: the annotator was Claude, so a Claude-based drafter would partly be graded against its own phrasing.
- Precision counts every claim that is not in the annotation as wrong. Several unmatched claims are true but finer-grained, or were judged not checkable by the annotator.
- Coverage pairing uses the phase 1 scorer (shared sentences plus content-word similarity ≥ 0.05). On tuning, every `qwen3:14b` pair had similarity ≥ 0.46, and spot-checked pairs were correct.
- Many claims stay close to the source wording, and some do not stand alone (21 of 107 held-out `qwen3:14b` claims carry a context flag). These go to the bottom of the queue; nothing is rewritten automatically.
- Attribution misses are mostly "own" claims whose sentence ends with a parenthetical citation. The attribution flag catches the reverse case (a cited claim without its callout) but not this one. Phase 3 links callouts to references.
- Callout detection is a heuristic and English only, like the qualifier cues.
- Not built here: a run over whole books, the review screen (phase 4, D-030), references, concepts (phase 3).
- Next: a bounded comparison with a hosted Claude Code agent as drafter on the same paragraphs and one chapter (D-035), run in its own session. The drafter changes only by a later owner decision. Result: `HOSTED_DRAFTER_COMPARISON_2026-11-29.md` (recommendation only; the drafter is unchanged).

## Tests

`python -m unittest discover -s tests` runs 122 tests (5 skipped without the Docling conversion flag), including `tests/test_corpus_candidates.py`. The candidates tests use a scripted model on the synthetic fixture store and cover: schema enforcement, the loopback restriction, the request sent to Ollama (mocked), paragraph units across a page break, alignment and rejection, the qualifier, attribution and context rules, skip-on-rerun, the cache surviving a failed run, the support family rule, queue order, export and scoring, annotation sampling and merging, and the schema 3 → 4 upgrade. No test calls a real model.
