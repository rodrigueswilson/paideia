# Retrieval R0–R2: implementation and evaluation, 2026-12-13

Implements phases R0–R2 of the [retrieval design](RETRIEVAL_KG_DESIGN_2026-12-13.md), under owner decisions D-058 (R0–R1), D-059 (local models) and D-060 (separate CUDA environment). Following D-034, this report contains no source text, titles or machine paths.

## What was built
- **Store.** It is a new trial store under Git-ignored `data/`, built read-only from the ingest store. It holds 44 sources, the 42 interference papers plus 2 books, as 6,126 units: 3,885 chunks and 2,241 table rows.
- **Zones** (`corpus/retrieval.py`):
  - The zones are front, body, references, appendix, index and furniture.
  - Reference lists are found by headings, by Docling labels, or by a trailing-citation fallback.
  - In a book, a chapter reference list returns to body at the next heading.
  - Default search excludes references, index and furniture.
- **Units.**
  - Chunks come from Docling's HybridChunker, at about 380 estimated tokens, with heading breadcrumbs.
  - Each table row becomes one unit, written as `header: value` with its caption.
  - Every unit keeps node IDs and page or bounding-box locators back to the extraction.
- **Glyph remap** (`corpus/ipa_remap.py`):
  - It repairs symbol-font IPA that Docling extracted as Private Use characters.
  - Only entries checked against a rendered page are applied, and only to search text; quoted text stays verbatim.
  - The repairs touched 150 units in three papers.
- **Search.**
  - Keyword search is unit BM25 (FTS5) with filters for zone, kind, batch, year and language.
  - Dense search is a NumPy brute-force index (`corpus/embeddings.py`).
  - The two rankings are combined by RRF with k=60, and the top 50 are reranked by a cross-encoder.
  - An optional per-source cap is available.
  - The CLI adds `retrieval-build`, `retrieval-search` and `passage`.
- **Models** (D-059): Qwen3-Embedding-0.6B, bge-m3 and bge-reranker-v2-m3, local at pinned revisions. Their licences are recorded in the [component registry](../06_open_source/COMPONENT_REGISTRY.md).
- **GPU speed.** On the RTX 4090, embedding all 6,126 units takes 39 s with Qwen3 and 15 s with bge-m3. A query takes 0.21 s with Qwen3 plus reranking, or 0.03 s with bge-m3 alone.
- **Evaluation:**
  - `corpus/retrieval_eval.py` computes nDCG@10, recall@10, strict recall@10 (grade 2), MRR, and paired-bootstrap 95% intervals.
  - `corpus/retrieval_bench.py` runs the systems, pools their results and scores them.

## Evaluation method
- **Queries (Q-INT).**
  - The set has 40 queries, frozen before any system was run.
  - By type: topic 10, table grounding 8, table lookup 7, lesson 6, learner words 5, Portuguese 4.
  - They are split by fixed seed into 21 tuning and 19 held-out.
  - Five queries were seen during design and are flagged.
- **Pool.**
  - The pool is the top 10 of every system: 1,240 passages.
  - Each passage was graded 0, 1 or 2 against a written rubric by agent judges (D-034), one judge per query, blind to which system retrieved it.
  - Grade 2 required the passage itself to answer the question. One passage of Q37 was left unjudged and counts as 0.
- **Choices.** The model and pipeline were chosen on the tuning split and confirmed once on held-out.

## Results (nDCG@10)

| System | Tuning | Held-out | Held-out Δ vs zoned BM25 (95% CI) |
|---|---|---|---|
| BM25, all zones, no cap (pre-R0 baseline) | 0.487 | 0.592 | — |
| BM25, zoned, cap 3 | 0.447 | 0.499 | — |
| Dense Qwen3-0.6B | 0.496 | 0.651 | +0.15 (0.05–0.25) |
| Dense bge-m3 | 0.566 | 0.678 | +0.18 (0.09–0.27) |
| Hybrid RRF, bge-m3 | 0.557 | 0.665 | +0.17 (0.09–0.24) |
| Hybrid RRF, Qwen3 | 0.557 | 0.649 | +0.15 (0.10–0.20) |
| **Hybrid Qwen3 + reranker** | **0.665** | **0.713** | **+0.21 (0.13–0.30)** |

Hybrid Qwen3 + reranker, compared with zoned BM25, across all 40 queries:
- Strict recall@10 rose from 0.25 to 0.49, and MRR from 0.42 to 0.67.
- No held-out query lacks a relevant passage in its top 10.
- On the four Portuguese queries, nDCG rose from 0.38 to 0.78.
- On learner-words queries (everyday phrasing), it rose from 0.29 to 0.58.
- On table lookups, it rose from 0.40 to 0.69.

## Findings
1. **R2 acceptance is met.** On held-out, the reranked hybrid beats zoned BM25 with a 95% interval above zero. No held-out query returns zero relevant passages, and the Portuguese queries improve. Most of the gain comes from the reranker; on tuning, the two embedding models tie once fused.
2. **The zone filter works.** Across all 40 queries, reference entries make up 6.5% of raw BM25's top 10, and every one was graded 0. With the zone filter they make up 0%, and nDCG rises from 0.537 to 0.556. This meets R1's target of 5% or less.
3. **The per-source cap of 3 hurts.** Across all queries, it lowers BM25 nDCG from 0.556 to 0.472. Relevant passages cluster in one source: a paper's tables, or the Portuguese chapter of the OCR reference book. This is why "zoned, cap 3" scores below the raw baseline in the table. The cap should be off by default and offered for breadth only. Measuring the reranked pipeline without the cap needs judging the passages that would newly enter its top 10.
4. **Locators hold.** A random sample of 50 units all resolve to page and bounding-box locators.
5. **The corpus has gaps.** Seven queries found no passage that fully answers them:
   - an English vowel contrast that Brazilian speakers merge;
   - Portuguese cognates for science vocabulary;
   - teaching ship vs. sheep to Portuguese speakers;
   - fazer and make/do confusion;
   - Portuguese–English false friends;
   - a proficiency level at which θ/ð errors decline;
   - a comparison of Brazilian and European Portuguese vowel reduction.

   These are missing from this store, not from the literature. The LP2 study's readers found support for five of them in Zotero items held only as PDFs. Those items are not in the ingest store, so they cannot be in this trial store. A qrel with no passage graded 2 therefore means "not in this store". Ingesting those items is an owner decision.
   - **False friends (Q20)** was a retrieval miss, not a gap. The OCR book has a Portuguese–English false-friends list, but OCR labelled the whole list as a section heading with no body below it. The chunker kept it only as a breadcrumb, so no unit contained it. See finding 6.
   - **fazer and make/do** is the one query the LP2 readers also found unsupported.

6. **Orphan text was dropped.** Text that OCR labels as a heading, with no body below it, appeared in no unit. The units stage now emits such text as its own unit: 46 units across the 44 sources, with locators and offsets. A forced rebuild now first clears a source's retrieval rows, then re-imports it. All 1,239 judged unit IDs survived the rebuild unchanged. Q-INT was re-run after the fix (finding 8).
7. **Book chapters now come from running page headers.** OCR gives every heading in the OCR book the same level, so chunk breadcrumbs didn't record which first-language chapter a passage is in. The units stage now reads each book page's chapter from its running header and prefixes it to the search context; quoted text and locators are unchanged.
   - It drops page numbers, roman numerals and one-page OCR noise. It also drops the book title, recognised as a header whose pages span most of the book.
   - A chapter-opening page, which has no header, takes the next page's chapter.
   - Both books map to their real chapters, except one page left wrong where an upside-down header was OCR'd as noise.
8. **Round two: the cap goes, the rerank depth grows.**
   - Turning off the per-source cap, and raising the rerank depth from 50 to 100, brought 165 new passages into the top 10 across the variants. The round-one judges graded them with the same rubric.
   - Every variant's top 10 is now fully judged: 1,404 grades in all.
   - With the store as rebuilt (orphans and chapters), the reranked pipeline scores:

   | Reranked hybrid Qwen3 | Tuning | Held-out |
   |---|---|---|
   | Rerank top 50, cap 3 | 0.632 | 0.704 |
   | Rerank top 50, no cap | 0.718 | 0.798 |
   | Rerank top 100, no cap (new default) | 0.721 | 0.796 |

   - **Removing the cap** gains 0.09 nDCG@10 on both splits. The held-out gain is +0.094 (95% CI 0.05–0.14).
   - **Depth 100 and depth 50 tie on Q-INT.** Depth 100 is the default because it fixes a known recall miss: the reranker scores the Portuguese false-friends list highly (0.94, while the dense top hits score below −4). At depth 50 the list never reached the reranker, because dense search ranked it 423rd. At depth 100 it ranks first for "Portuguese English false friends".
   - **The cost** is 0.33 s per query on the GPU, against 0.2 s.
   - **A paraphrase without the words "false friends" still misses the list.**
9. **bge-m3 with the reranker ties Qwen3 with the reranker.**
   - Setup: the same pipeline (no cap, rerank depth 100) with bge-m3 as the dense model. It brought 19 new passages into the top 10, which the same judges graded in a third round. Every top 10 is fully judged: 1,423 grades.

   | Reranked hybrid, no cap, depth 100 | Tuning | Held-out | All 40 | Strict recall@10 (all) |
   |---|---|---|---|---|
   | Qwen3-Embedding-0.6B | 0.719 | 0.796 | 0.755 | 0.511 |
   | bge-m3 | 0.697 | 0.795 | 0.744 | 0.492 |

   - bge-m3 minus Qwen3, nDCG@10: −0.022 on tuning (95% CI −0.045 to 0.001) and −0.000 on held-out (CI −0.019 to 0.022).
   - Both put the false-friends list first, and both take about 0.35 s per query. With the reranker running, embedding time is not what limits speed.
   - Qwen3 stays the default because it is slightly ahead on tuning. bge-m3 is an equivalent fallback: it embeds 2.6 times faster, but its official weights are pickle-only.

## Limits
- There is one agent judge per query and no agreement measure. The queries were written by the same agent that built the systems.
- 19 held-out queries give wide intervals.
- The OCR reference book comes from OCR, which lost its diacritics. Keyword search strips diacritics, so search is unaffected, but quotes need the page image.

## Recommended defaults
- Search: zones filter on, hybrid fusion of BM25 and Qwen3-Embedding-0.6B with k=60, bge-reranker-v2-m3 on the top 100.
- Per-source cap: off by default (now the code default). A CLI option keeps it available for breadth.
- Rerank depth: 100 (now the code default).
- Next steps:
  - Then R5, the read-only agent interface.
