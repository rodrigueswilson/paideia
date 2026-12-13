# R3 concept candidates: first run and held-out precision (2026-12-13)

Decision D-062. Code: `corpus/concepts.py`; tests: `tests/test_corpus_concepts.py`. Store: the Git-ignored retrieval trial store (44 interference sources). READ 520 Frameworks seeds are left out of this store by owner decision, so the R3 check "every approved Frameworks concept maps to a registry entry" does not apply here.

## Method

- **Proposals:** `qwen3:14b` (Ollama digest `bdbd181c33f2`, greedy, thinking off) read each body or front-matter chunk of at least 200 characters (3,255 chunks) and listed up to 8 terms, each with an optional defining quote. About 3.2 s per chunk on the RTX 4090; 2 h 55 min in all. Every call is cached in `model_calls`.
- **Grounding (code):** a term must align with the chunk text (`checks.locate`), or it is rejected. A defining quote is kept only if it aligns, contains the term, is longer than the term, and has defining wording (is/are a…, refers to, means, called, i.e., =, a parenthesis or colon) within 60 characters of the term.
- **Concepts:** proposals are grouped by a normalized key (case, hyphens, quotes, simple plural). A key becomes a concept candidate only if at least one proposal has a kept defining span.
- **Merge candidates:** "long form (ABBR)" in a chunk where both are concepts; and label embeddings (Qwen3-Embedding-0.6B) with cosine ≥ 0.90 among each other's three nearest, skipping pairs whose definition is the same sentence. Embedding label plus definition was tried first and rejected: concepts defined in one sentence (two contrasting sound classes, say) came out as near-duplicates.
- Everything is `candidate`; the `decisions` table is empty.

## Counts

| Stage | Count |
|---|---|
| Terms proposed | 21,041 |
| Rejected: term not in the chunk | 2,887 (13.7%) |
| Rejected: duplicate in the chunk | 85 |
| Aligned terms | 18,069 |
| Defining quote dropped (not in text, no term, too short, no defining wording) | 14,093 |
| Distinct keys | 8,400 |
| Keys with no defining span (no concept) | 5,871 |
| **Concept candidates** | **2,529** |
| Abbreviation merge candidates | 5 |
| Embedding merge candidates (≥ 0.90) | 402 |

## Held-out precision

A fixed-seed random sample of 100 concept candidates and 71 merge pairs (all 5 abbreviation pairs, 66 of 402 embedding pairs), drawn after the method was frozen. Six agent judges graded them against `data/retrieval/concepts/RUBRIC.md` (one judge per item; 70 of 71 merge pairs were returned). These are evaluation labels, not D-042 decisions, and no owner spot-check has been done (D-034).

| Measure (n = 100) | Precision | 95% CI |
|---|---|---|
| Is a domain concept | 0.46 | 0.36–0.56 |
| Is a concept and its span defines or partly defines it | 0.24 | 0.16–0.33 |
| Is a concept and its span fully defines it | 0.08 | 0.03–0.14 |

| Subset | n | Concept | Concept with defining span |
|---|---|---|---|
| Found in 1 source | 75 | 0.40 | 0.16 |
| Found in 2 or more sources | 25 | 0.64 | 0.48 |

| Merge method | n | Same concept | Broader/narrower | Related | Unrelated |
|---|---|---|---|---|---|
| Abbreviation | 5 | 5 | 0 | 0 | 0 |
| Embedding ≥ 0.90 | 65 | 20 (0.31) | 12 | 33 | 0 |
| Embedding ≥ 0.93 | 20 | 9 | | | |
| Embedding ≥ 0.95 | 6 | 5 | | | |

Reviewer time per decision: not measured for a human reviewer. The agent judges took about 1 minute per 25 items, which says nothing about human review time.

## Findings

1. **The defining-span gate is too weak.** 22 of the 46 real concepts had a span that does not define them; the wording check accepts colons, parentheses and "is a" sentences that only use the term. The drafter also fills the definition field for most terms despite the prompt.
2. **Single-source candidates are mostly noise:** study conditions, test names, everyday words, fragments and IPA garbled by OCR. Spread across sources is the strongest cheap signal.
3. **Abbreviation merges are reliable (5/5); embedding merges are not (0.31 same)**, mostly siblings and broader/narrower pairs. Only the top band (≥ 0.95) is usable as-is.
4. As run, the queue would cost a reviewer roughly four rejections for every useful concept. It does not yet meet a level worth review.

## Candidate next steps (not done)

- A second, verifying model call per candidate: "is this a domain concept?" and "does this quote define it?" (2,529 calls, about 2.5 h), then re-measure on a fresh held-out sample.
- Rank the queue by source spread and defining-span verdict; keep abbreviation merges and embedding pairs ≥ 0.95 only.
- An owner spot-check of a slice of the agent grades before any of this decides a method.
