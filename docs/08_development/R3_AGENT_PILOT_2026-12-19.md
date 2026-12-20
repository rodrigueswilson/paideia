# R3 agent pilot: agents against the local pipeline on three sources (2026-12-19)

Decision D-067 (a bounded pilot, with owner consent). Task: T-ccc94b23. Before: [R3_VERIFY_EVAL_2026-12-19.md](R3_VERIFY_EVAL_2026-12-19.md).

## Question
Can a Claude Code agent that reads a source list and define its concepts more accurately, and find more of them, than the local pipeline? The local pipeline is `qwen3:14b` proposals plus the R3 verifier, v3. Every agent quote still passes the code check.

## Method
- **Sources:** chapter 1 of the trial book `UCL3GI6D` (94 units), the phonology paper `6XNQNI52` (59 units) and the syntax paper `ZQR3NYRB` (77 units). The units come from the retrieval store, without references.
- **Agents:** one Claude Code agent (Opus) per source, working from a fixed brief. Each agent read only its exported units. It listed every technical concept the source defines or usefully characterizes, with a verbatim quote, the unit and a strength, and listed the central terms the source leaves undefined. The agents wrote to Git-ignored files and never touched the store. Together they used about 270k tokens.
- **Code check:** each quote must align with its unit, contain the term and be at most 500 characters, the same R3 v3 rules as the pipeline. 72 of 77 agent entries passed. The 5 dropped quotes did not contain their term.
- **Comparison set:** the local queue's definitions whose unit is in the same three scopes, 37 items.
- **Also judged:** the 59 concepts that the v2/v3 checks newly added to the queue.
- **Judging:** seven judges graded all 168 items with the 2026-12-19 rubric. They were Claude Code agents on a smaller model (Sonnet), blind to origin, with items shuffled. The rubric's concept rules were spelled out: a span that defines a longer term is `no`, examples alone are at most `partial`, and study variables are not concepts. Each item had one judge, and agreement was not measured. Judges and agents are the same model family, so under D-034 the owner's spot-check must come before this decides anything.

## Precision

| Set | n | Real concept | Concept with defining span | Fully defined |
|---|---|---|---|---|
| **Agent** | 72 | 0.90 (0.83–0.96) | **0.88** (0.79–0.94) | 0.50 (0.39–0.61) |
| Agent, claimed `defines` | 41 | 0.95 | **0.95** (0.88–1.00) | **0.83** (0.71–0.93) |
| Agent, claimed `partial` | 31 | 0.84 | 0.77 | 0.06 |
| **Local, same three sources** | 37 | 0.84 (0.70–0.95) | **0.78** (0.65–0.92) | 0.49 (0.32–0.65) |
| Local, verifier `defines` | 23 | 0.91 | 0.83 | 0.61 |
| Added by the v2/v3 checks (whole store) | 59 | 0.63 | 0.49 (0.36–0.63) | 0.22 |

The local figures here are well above its whole-queue figure of 0.54, because these three sources are clear and definitional. The fair comparison is the like-for-like row, against agents on the same sources.

## Recall
A pooled measure was used. For each source, the pool is every distinct concept (by normalized label) that either method gave with a span the judges accepted.

| Source | Pool | Agent found | Local found | Both |
|---|---|---|---|---|
| `UCL3GI6D` ch. 1 | 47 | **39** | 15 | 7 |
| `6XNQNI52` | 12 | **11** | 5 | 4 |
| `ZQR3NYRB` | 16 | **12** | 9 | 5 |
| All | 75 | **62 (0.83)** | 29 (0.39) | 16 |

Pooled recall can't count concepts both methods missed. The agents' own lists of central terms left undefined, such as markedness, interlanguage and the null subject parameter, suggest where those are.

## Findings
1. **Agents find about twice as many good concepts** on the same sources (62 against 29), at higher precision (0.88 against 0.78). When an agent says `defines`, it is right 95% of the time, and the quote fully defines the term 83% of the time.
2. **Neither method's `partial` reliably means a definition.** That label should mean "described in", not "defined".
3. **The code check still matters.** It dropped 5 agent entries whose quote did not contain the term. It also found a real alignment bug: line-break hyphens were joined in quotes but not in source text (fixed in v3).
4. **The v2/v3 additions to the local queue are weak (0.49),** no better than the queue's average. They mostly add specific phrases rather than the missing core concepts.
5. **Cost:** about 270k agent tokens for about 160k characters of source text. Running all 44 sources this way would cost on the order of a few million tokens, plus judging.

## Extension: ten more sources (2026-12-19)
The owner said "Run agents on the next 10 sources, track the costs." (D-067 extension).

The ten sources were `PQRPZT2I`, `M2GF6ES7`, `9JNJ7LGP`, `5KMLPXH8`, `2I357WCC`, `7JVYLY2H`, `DGSJ6MU6`, `6HHVBY9D`, `LKID9QJF` and `D66NXERV`. They were chosen to cover concepts the external review found missing. The method was the same as the pilot: one agent per source with the same brief, then the same code check.

All 139 kept agent entries and all 75 local queue items from these sources were judged blind and mixed by seven Sonnet judges.

**Code check.** The agents proposed 144 entries and 139 were kept. The 5 dropped all had the term missing from the quote: "phonological process", "voiced sound", "quantitative awareness", "qualitative awareness" and "tense-prominent language".

**Precision** (95% bootstrap intervals):

| | n | Real concept | With a defining span | Fully defined |
|---|---|---|---|---|
| Agents | 139 | 0.89 (0.84–0.94) | **0.84 (0.78–0.90)** | 0.45 (0.37–0.53) |
| Agents, claimed `defines` | 51 | 0.92 | 0.92 | **0.88 (0.78–0.96)** |
| Agents, claimed `partial` | 88 | 0.88 | 0.80 | 0.19 |
| Local, same sources | 75 | 0.67 (0.56–0.77) | 0.63 (0.52–0.73) | 0.27 (0.17–0.37) |

**Pooled recall.** The pool is the good concepts either method found: 140 across the ten sources. Agents found **117 (0.84)** and the local pipeline found 47 (0.34); 24 were found by both. Agents found more in every source. The gap is widest in `PQRPZT2I` (20 against 4), `6HHVBY9D` (19 against 5) and `D66NXERV` (19 against 6).

**Agent non-concepts.** The agents' misses as concepts were mostly study-design terms, such as "experimental approach", "listener variable" and "familiarity variable".

**What it confirms.** The pilot's result holds on sources the method wasn't tuned on. Precision with a span is 0.84 against 0.88 in the pilot, and an agent's `defines` is again right about 9 times in 10. Recall is again about 2.5 times the local pipeline's.

**Cost.** Tokens are the per-agent totals Claude Code reports, cache included; the ledger is the Git-ignored `agent_costs.json`.

| | Tokens |
|---|---|
| Extraction, 10 Opus agents (69k–106k each, 28–64 s) | 874k |
| Blind judging, 7 Sonnet agents | 498k |
| Total | 1.37M |

That is about 87k tokens per source and about 6,300 extraction tokens per kept entry. For comparison, the pilot cost 266k for extraction and 488k for judging.

## Second extension: all remaining sources (2026-12-19)
The owner said "Run agents on the remaining sources" (second D-067 extension).

**What ran.** The other 29 articles and both books, the rest of `UCL3GI6D` after chapter 1 and `EWC8QXNL`, Learner English. Each book was split at unit boundaries into 7 parts of up to 100k characters, giving 44 agents in total with the same brief. Every retrieval-store source now has agent entries.

**Code check.** The agents proposed 746 entries and 718 were kept. Of the 28 dropped, 26 had the term missing from the quote and 2 broke the length limit. With the pilot and the first extension, that makes **929 kept entries, or 793 distinct concept labels**.

**Precision.** Four Sonnet judges graded a random sample of 128 kept entries blind; there was no local comparison this time.

| | n | Real concept | With a defining span | Fully defined |
|---|---|---|---|---|
| All sampled | 128 | 0.90 (0.84–0.95) | **0.88 (0.83–0.94)** | 0.53 (0.45–0.62) |
| Agent claimed `defines` | 66 | 0.91 | 0.91 | **0.86 (0.77–0.94)** |
| Agent claimed `partial` | 62 | 0.89 | 0.86 | 0.18 |
| Book parts | 66 | 0.91 | 0.89 | 0.62 |
| Articles | 62 | 0.89 | 0.87 | 0.44 |

The 13 sampled non-concepts were study-specific measures or labels, such as "common phoneme ratio" and "hard word", or terms too vague to stand alone, such as "association" and "argument".

**Learner English.** The worry was that the agents would turn learner-error descriptions into concepts. In the sample, all 18 of its entries were judged real concepts. Its last part gave only one entry: that part is mostly descriptions of Thai learners' errors, which the brief excludes, plus back matter.

**Cost.**

| | Tokens |
|---|---|
| Extraction, 44 Opus agents (63k–111k each) | 4.03M |
| Sample judging, 4 Sonnet agents | 0.28M |
| **All agent work under D-067** (pilot and both extensions) | **6.43M**: 5.17M extraction, 1.27M judging |

That is about 5,600 extraction tokens per kept entry.

## Import into the store (2026-12-19)
The owner asked to import the agent entries. Per D-067, they were imported as `candidate` rows by the new stage `corpus/concept_agent.py`, after a same-family Claude review of the 20 pilot spot-check entries. That review found 17 of 20 usable. It does not replace the owner's D-034 check.

- **Recheck:** each of the 929 code-checked entries was checked again against its unit text (offsets, label or alias in the quote, length). All 929 passed, and every stored quote equals its unit text at its offsets.
- **Grouping:** entries with the same normalized label became one concept. That folds duplicates across book parts and across sources.
  - 362 labels matched an existing extracted concept, and their definitions were attached to it. 221 of those were already in the local review queue.
  - 431 labels became new concepts with origin `agent`.
  - In total, 1,168 concepts now have at least one kept definition, and 53 agent concepts have definitions from two or more sources.
- **Alias pairs:** 117 pairs where an agent alias names another concept were proposed as `candidate` merges (16 abbreviations, 101 others), never applied. The others are often near-synonyms ("interference" and "negative transfer"), so the graph shows only abbreviation pairs as "same" and the rest as "related".
- **Isolation:** the local pipeline's verifying pass, queue and evaluation now read only their own rows (origins `local` and `search`). Its rerun leaves agent rows alone, and the local queue was unchanged by the import (596 rows, identical).
- **Status:** everything stays `candidate`, and `decisions` is empty. The store was backed up first, as `interference.pre-agent-import-20261219.sqlite`.
- **Graph:** the graph page now reads agent definitions from the store instead of side files: 1,168 concepts, 44 sources.

## Not done / next decisions (owner)
- An owner spot-check of at least 20 agent-written entries against the pages (D-034) before this decides a method. A 20-entry pilot sheet is ready.
- Whether agents replace the local drafter for R3. That needs a further decision under D-067.
- Concepts that differ only in wording or by an alias (for example "language transfer" and "transfer") are separate concepts with a `candidate` merge between them. Merging them is a review decision.
