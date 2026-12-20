# Retrieval and knowledge-graph design for the source store

Status: design proposal, 2026-12-13. Task T-b43075a9. **This document approves nothing.** Every recommendation is labelled *adoption proposal*, *experiment candidate* or *research*. The owner decisions it needs are listed in section 10. No product code was changed, no package was installed, no model was downloaded, and no store was written. The measurements used read-only SQLite connections (`mode=ro`) and in-memory indexes only; they are reproducible with [`retrieval_kg_measure.py`](retrieval_kg_measure.py). No source text appears in this document. Example queries are the owner's own topic phrases. Upstream facts in sections 4–8 come from public pages fetched on 2026-12-13 (links inline); points that could not be confirmed are marked **unverified**.

Scope: how Paideia's source data can better serve reading, synthesis and agent use, in six areas: elements, chunking, embeddings, hybrid search, concepts, and concept relations. The test case is the 42 papers on Brazilian Portuguese → English interference added on 2026-12-13 (phonology, grammar, cognates, crosslinguistic-awareness instruction).

## 1. Summary

**Recommendation.** Extend the corpus store; do not build a second retrieval system beside it. The corpus store already has the hard part: structure-preserving `nodes` with heading paths, reading order and every page/bbox/charspan, plus sentence offsets, FTS5, `runs` and a scorer. What is missing is (a) the 42 interference papers themselves, which are only in the flat ingest store, (b) zones that keep reference lists and furniture out of default search, (c) a chunk layer built with Docling's own chunker, (d) local embeddings with RRF fusion and a reranker, (e) evaluation sets for retrieval, (f) span-grounded concept and relation candidates under the D-042 review gate, and (g) one documented query interface for agents.

| Phase | Work | Acceptance test (summary) | New dependency |
|---|---|---|---|
| R0 | Import the 42 papers into a new corpus store; add zones; repair symbol-font IPA; freeze a retrieval query set | Every element maps to one node; reference zone recall ≥ 0.95 on a hand-checked sample; IPA repair has zero unreviewed substitutions | None |
| R1 | Chunks from Docling's `HybridChunker`, with breadcrumbs and exact locators; FTS5 over chunks | Every chunk resolves to page + bbox + node offsets; BM25 baseline recorded on the query set | None (already installed) |
| R2 | Local embeddings, RRF fusion, reranker, filters, diversification | Hybrid beats BM25 on nDCG@10 on held-out queries, with no query losing all relevant hits; latency targets met | Embedding runtime and models (D1, D2) |
| R3 | Concept candidates with defining spans; alias merging; seed from reviewed Frameworks concepts | Precision of accepted concepts and alias merges measured on a held-out sample; every existing approved concept maps to a registry entry | None beyond R2 |
| R4 | Relation candidates of the D-042/D-046/D-047 types, span-aligned and support-checked | Relation precision and evidence validity on held-out; zero `causes` edges without an explicit span | None beyond R2 |
| R5 | Agent interface: CLI then a thin local MCP server over the same functions | Contract tests pass; an agent answers the four example tasks without opening SQLite | MCP SDK (D1) |

R0 and R1 need no new dependency and can start as soon as the owner approves the scope. R3 and R4 are the phase 3 work of the extraction redesign and need their own approval under D-029.

## 2. Current state (measured 2026-12-13)

### 2.1 Two stores with two models of a document

| Store | What it holds | Structure kept |
|---|---|---|
| Ingest store (`source_ingest`, `real_sources.sqlite`) | 79 sources, 20,993 elements, 10,527 table cells. Docling 2.154.0 for 42 extractions, 2.82.0 for 37 | Flat `elements`: kind, label, text, **first page only**, all bboxes as JSON, caption refs. No heading path, no reading-order index, no parent or list grouping, no charspans. |
| Corpus store (`corpus`, phase 1–2) | 11 extractions of one textbook: 5,339 nodes, 14,039 sentences, FTS5, 252 runs, 3,035 claim candidates, 2,792 support checks | `nodes`: parent, reading-order ordinal, depth, heading path, furniture flag, every provenance page with bbox and charspan. `sentences`: exact offsets into node text, page basis, cross-page flags. Crosswalk between extractions. |

None of the 42 interference papers is in a corpus store. Today they can be searched only as raw ingest elements.

Two structural losses limit what can be rebuilt without re-running Docling:
- **37 extractions (all Docling 2.82.0) have no stored Docling export.** Their hierarchy, reading order and charspans can be recovered only by converting the PDFs again. 26 of these sources also have no page-text rows.
- **All 42 interference extractions have exports**, so nodes, sentences and chunks can be rebuilt from the store with no Docling run (`corpus import-ingest`).

### 2.2 Element quality on the interference set

| Measure (42 papers, 1,007 pages) | Value | Consequence |
|---|---|---|
| Body text elements / characters | 6,137 / 2.13 M | |
| Elements under a References heading | 1,880 elements, 350 k characters (14% of text) | Docling labelled no element `reference`, although the label exists in docling-core; entries arrive as `list_item` or `text`. |
| Table cells | 9,640 cells, 110 k characters | Cells outnumber body elements but carry ~4% of the text. They are not in the corpus store or any index. |
| Private Use glyphs | 150, 111 and 73 in three phonology papers (5 in a fourth) | A legacy symbol font maps IPA to U+F0xx. /θ/ and /ð/ appear as U+F054 and U+F044, so no query can match them. |
| Portuguese passages | 102 k characters (≈4%), in 35 of 42 papers | One full paper and the Portuguese abstracts (*resumos*) of Brazilian journals. Queries in English must reach them. |
| Ligature loss, letter-spaced text | Not found | The text layers are otherwise sound. |

### 2.3 Keyword search baseline

An in-memory FTS5 index over the 42 papers' text elements and table cells, with the corpus store's tokenizer (`porter unicode61 remove_diacritics 2`) and its query sanitizer (quoted terms joined with AND, or OR):

| Query | AND hits | Top 10 (AND, or OR if AND is empty) |
|---|---|---|
| epenthesis in -ed endings | 33 | 4 of 10 are reference-list entries; 2 sources |
| positive transfer of possessive determiners | 3 | 3 hits, 1 source |
| explicit L1 instruction | 52 | 4 of 10 are reference-list entries |
| cognate awareness and reading | 23 | all 10 from one paper |
| vowel epenthesis past tense | 7 | 2 sources |
| interlingual homographs false cognates | 2 | 2 hits |
| th sound substitution Brazilian learners | **0** | OR: 4 of 10 are table cells. The papers write /θ/, "interdental fricatives" or the broken glyphs above. |

Three failure types follow: **pollution** (reference entries and table fragments outrank prose), **concentration** (one long paper fills the list), and **vocabulary mismatch** (the learner's words differ from the papers'). Zones fix the first, diversification the second, and embeddings plus reviewed concept aliases the third.

### 2.4 Concepts and graph

- `concept_graph` (D-018): a projection with 8 hard-coded concepts and 4 people; 944 `MENTIONS`/`HAS_PASSAGE` edges, all `candidate`; 12 external candidates. No concept discovery, no typed relations.
- Frameworks knowledge graph (D-026): 16 reviewed concepts linked to reviewed claims, pages, posts and Anki cards. Curated by hand; the strongest seed set Paideia has.
- D-040 to D-047 fix the relation vocabulary (17 types), the evidence each type needs, the SKOS / Web Annotation / PROV-O export mapping, and the rule that machine-proposed relations stay `candidate` until a `decisions` row exists. The D-041 fictional-data experiment has not started. No concept, relation or decision table exists yet.

### 2.5 Evaluation assets

- The corpus scorer and its reference set: 206 claim items with gold sentence spans, split into tuning and held-out. Each claim paraphrases its target sentences, so it can be reused as a **known-item retrieval set** for the textbook (query = claim, relevant = its span sentences). It favours lexical match and covers one book only.
- No retrieval query set exists for the interference papers. Section 9 proposes one.

## 3. Elements: what to change

The structure model to keep is the corpus store's `nodes`, not the ingest store's `elements`. Proposals:

| # | Change | Label |
|---|---|---|
| E1 | Import the 42 interference papers into a **new** corpus store file with `corpus import-ingest` (no Docling run, exports already stored). Existing stores stay untouched while the interference study reads them. | adoption proposal |
| E2 | Add a `zone` to nodes: `front` (title, authors, abstract, keywords), `body`, `references`, `appendix`, `furniture`. Rule: a heading matching a reference heading opens the references zone until the next heading of the same or higher level; Docling's `reference` label is also honoured when a later version emits it. Zone is derived data, recorded with its rule version in `runs`. | adoption proposal |
| E3 | Index table cells as **table rows**: one text unit per row, `header: value` pairs, with the table's caption and heading path, and the row's cell bboxes as locators. A row is the smallest unit that still means something (a phoneme with its error rate, a word pair with its cognate status). | adoption proposal |
| E4 | Repair symbol-font IPA with a reviewed remap table keyed by codepoint and source, never guessed. The original text stays in `nodes.text`; the repaired form is a separate `search_text`, and each substitution is listed in a review record. Unmapped codepoints stay visible. | experiment candidate |
| E4b | When a text layer is broken beyond a codepoint remap (glyph codes, dropped spaces), ingest with the existing `ocr_mode: tesseract_full_page` and record the OCR mode with the extraction. English-only Tesseract will not read IPA or Portuguese diacritics reliably, so OCR'd phonetic notation is flagged `low_fidelity` in its zone and the page image remains the authority for citations. A detector for broken layers (share of Private Use, replacement or unmapped glyph codes, and the ratio of spaces to letters, per page) runs at ingest and sends such sources to OCR before Docling. | adoption proposal |
| E5 | Link captions to their tables and figures (Docling's caption refs are already stored) and index captions with the figure or table they describe. | adoption proposal |
| E6 | Tag the language of each node (`en`, `pt`, `mixed`) with a small, documented heuristic or a language-ID model, so Portuguese abstracts can be filtered or boosted. | adoption proposal |
| E7 | For the 37 older extractions without exports: re-convert only when a source is selected for study, through the existing Docling upgrade runbook and crosswalk. Do not bulk re-convert. | adoption proposal |

**Second real case (pending ingest).** Two owner-selected books are joining the corpus for the interference study. One is a 302-page monograph on crosslinguistic influence with a clean text layer. The other is a reference book on learner English whose text layer is broken in the same way as the three phonology papers (glyph codes, dropped spaces). Its Portuguese chapter is about 16 PDF pages and will be a chapter split under D-016. When both are ingested, E4/E4b and the chunker are re-measured on them: the clean book tests chunking on long chapters, and the broken one tests the OCR route and page-label locators on a split chapter.

**Exact locators.** Every unit that search returns (sentence, chunk, table row) resolves to: document SHA-256, extraction ID, node IDs with character offsets, local PDF page, printed page label when reviewed, and bbox(es). This is the Web Annotation selector set that D-040 already requires (page fragment, exact quote, offsets, extraction version).

## 4. Chunking

**Options compared.**

| Option | Strength | Weakness |
|---|---|---|
| Sentences only (exists) | Exact offsets; the claim pipeline is built on them | Too small for semantic search; loses context ("this effect" without its antecedent) |
| Paragraph nodes (exists) | Natural unit; exact locators | Very uneven size (one-line list items to page-long paragraphs); headings not in the text |
| Fixed windows | Simple | Cuts across sections and tables; locators become approximate |
| **Structure-aware chunks (Docling `HybridChunker`)** | Respects headings, merges small peers, splits large items by tokens, keeps every source item with its provenance; `contextualize()` prepends the heading breadcrumb | A tokenizer must be fixed for the size limit; references and furniture must be excluded by zone first |
| Late chunking / contextual retrieval (LLM summary prepended to each chunk) | Better recall for ambiguous chunks | Generated text in the index needs labelling; extra model cost; deferred |

**Measured.** Docling's `HybridChunker` is already installed (docling-core 2.108.0 with semchunk), so it needs no new dependency. Run in memory on the 42 stored exports with a word-based token estimate (≈380 tokens): **2,330 chunks**, median 52 per paper, 10th–90th percentile 54–274 words, maximum 284. Every chunk carried provenance for all its items; 689 span two pages; 325 include a table; 13 have no heading.

**Proposal (adoption proposal).** A `chunks` table derived from `nodes`, never edited by hand:
- `chunk_id` (content-addressed from extraction, node IDs and chunker version), `extraction_id`, `zone`, `ordinal`;
- `node_ids_json` with start and end offsets, so a chunk maps back exactly to nodes and therefore to sentences, pages and bboxes;
- `heading_path`, `text` (verbatim concatenation) and `embed_text` (breadcrumb + text, what is embedded and indexed);
- `token_count` under the named tokenizer, `chunker` name and version, parameters in `runs`.

Rules: chunks never cross a section boundary or a zone boundary; references and furniture are excluded unless asked for; table rows (E3) are separate units, not merged into prose chunks; the tokenizer is the embedding model's own, so the size limit is exact. The size target is a tuning parameter (start at 256 and 512 tokens and compare on the tuning queries). Sentences stay the unit for quotation and claims; chunks are the unit for finding.

## 5. Embeddings

### 5.1 Requirements

- **Bilingual:** English queries must reach Portuguese *resumos* and the Portuguese paper, and the reverse. A cross-lingual model is needed, not an English-only one.
- **Long chunks:** chunks reach ~380 tokens; a 512-token model limit is too tight once the breadcrumb is prepended.
- **Local by default:** D-017 and D-028 keep automated pipeline stages local. Embedding every chunk is a pipeline stage, so a hosted embedding API would send all source text out and needs a new owner decision.
- **Permissive licence** for a personal system that may be shared later (REQ-18 is open).
- **Scale is small:** about 2,300 chunks for the 42 papers, perhaps 10–20 k for the whole library and up to ~200 k in the long run.

### 5.2 Local models (all fit on the 24 GB RTX 4090)

Facts from the Hugging Face model pages, checked 2026-12-13.

| Model | Size | Dimensions | Max tokens | Licence | Fit |
|---|---|---|---|---|---|
| [Qwen3-Embedding-0.6B / 4B](https://huggingface.co/Qwen/Qwen3-Embedding-0.6B) | 0.6 B / 4.0 B | 1024 / 2560, Matryoshka (user-set) | 32 k | Apache-2.0 | Instruction-aware, 100+ languages; 0.6B is fast, 4B fits easily. **Recommended first candidate** |
| [BAAI/bge-m3](https://huggingface.co/BAAI/bge-m3) | 568 M | 1024 | 8192 | MIT | Strong multilingual baseline; its sparse and ColBERT outputs need FlagEmbedding and partly duplicate FTS5. **Second candidate** |
| [Snowflake arctic-embed-l-v2.0](https://huggingface.co/Snowflake/snowflake-arctic-embed-l-v2.0) | 568 M | 1024 (Matryoshka 256) | 8192 | Apache-2.0 | Good third candidate |
| multilingual-e5-large(-instruct) | 560 M | 1024 | 512 (**unverified**) | MIT | Too short for chunks with breadcrumbs |
| EmbeddingGemma-300m | 303 M | 768 | 2 k | Gemma licence, gated | Licence friction |
| jina-embeddings-v3 | 572 M | 1024 | 8192 | CC-BY-NC-4.0 | Non-commercial; excluded |

MTEB standings change often and the Qwen3 card's "No. 1 multilingual" claim dates from June 2025; the current rank is **unverified**. The choice should be made on Paideia's own query set (section 9), not a leaderboard: compare the first two or three candidates on the Q-INT tuning split, confirm once on held-out.

### 5.3 Hosted models (comparison only)

Voyage's official pricing lists voyage-4-large at $0.12, voyage-4 at $0.06 and voyage-4-lite at $0.02 per million tokens, with the first 200 M tokens free ([pricing](https://docs.voyageai.com/docs/pricing)). OpenAI, Cohere and Gemini prices were found only on aggregators (**unverified**), and no provider's data-retention terms were verified. The whole library is perhaps a few million tokens, so cost is negligible; the real issue is policy. **Recommendation: local.** The GPU is ample, the models above are permissively licensed, and staying local needs no change to D-017/D-028. A hosted model could be compared later only under a bounded, owner-approved decision like D-035.

### 5.4 Runtime

| Library | Version | Licence | Note |
|---|---|---|---|
| [sentence-transformers](https://pypi.org/project/sentence-transformers/) | **5.7.0** (2026-08-06) | Apache-2.0 | The 6.x line needs `transformers>=5`; Docling's stack has transformers 4.57, so 5.7.0 is the compatible pin. Its other requirements (torch, transformers) are already installed with Docling. Provides `CrossEncoder` for rerankers. **Recommended** |
| fastembed | 0.9.1 | Apache-2.0 | ONNX, no torch; supports Qwen3-Embedding-0.6B and bge-reranker-v2-m3. CPU fallback |
| FlagEmbedding | 1.4.2 | MIT | Heavier (datasets, accelerate, peft); only needed for bge-m3 sparse/ColBERT |
| Ollama embeddings endpoint | v0.40.22 | MIT | Already used for the drafter; no rerank endpoint; acceptable for embeddings if the model is published there |

### 5.5 Storage and versioning

- **Storage:** an `embeddings` table keyed by (`unit_id`, `model_key`), holding a float32 BLOB (or int8 with a float rescore), plus an `embedding_models` table: model repository, exact revision hash, dimensions, pooling, normalization, instruction prefix, tokenizer hash and the runtime's version. `model_key` is a hash of those fields, the same way `extraction_id` hashes the Docling version and settings.
- **Search engine:** at this scale exact search is enough. 20 k × 1024 float32 is 80 MB and a matrix product over it takes milliseconds. Two options: NumPy brute force (no dependency), or [sqlite-vec](https://github.com/asg017/sqlite-vec) 0.1.9 (MIT/Apache-2.0, Windows wheel, brute-force KNN with metadata and partition columns in `vec0`). sqlite-vec is still pre-1.0, warns of breaking changes, and has ANN indexes only in alpha. **Recommendation:** start with NumPy brute force over BLOBs; adopt sqlite-vec 0.1.9 only if SQL-side filtering and fusion in one query prove worth the dependency. usearch and faiss-cpu stay in reserve for over ~500 k units.
- **Re-embedding:** a model change adds a new `model_key`; the old vectors stay until the new model passes the evaluation, then are dropped in one recorded run. Embeddings are derived data: they are rebuilt, never migrated. A Docling upgrade changes node IDs; the existing sentence crosswalk shows which units changed, so only those are re-embedded.
- **Pins:** the embedding model, its revision and the runtime version are pinned in a `requirements-embeddings.txt` and a model manifest, checked at run time like `requirements-docling.txt`. Model weights are loaded offline (`HF_HUB_OFFLINE=1`, as the Docling pipeline does) after a recorded, owner-approved download.

## 6. Hybrid search

### 6.1 Retrieval pipeline (adoption proposal, R2)

1. **Query preparation:** sanitize as today; expand with approved concept aliases (section 7.2); detect language.
2. **Lexical:** FTS5 BM25 over chunk `embed_text` and table rows (OR mode with BM25 ranking, since AND mode returns nothing for long natural-language queries), top 100.
3. **Dense:** cosine similarity over chunk and table-row vectors, top 100, using the model's query instruction.
4. **Fusion:** reciprocal rank fusion, `score = Σ 1/(k + rank)` with k = 60 as the starting value, tuned on the tuning split. RRF uses ranks only, so BM25 scores and cosine distances never have to be put on one scale. The SQL pattern is Alex Garcia's FTS5 + sqlite-vec CTE query, described by [Simon Willison](https://simonwillison.net/2024/Oct/4/hybrid-full-text-search-and-vector-search-with-sqlite/); it is about 30 lines and is copied, not adopted as a framework.
5. **Rerank:** a cross-encoder on the fused top 50. Candidates: [bge-reranker-v2-m3](https://huggingface.co/BAAI/bge-reranker-v2-m3) (568 M, Apache-2.0, multilingual; first choice) and Qwen3-Reranker-0.6B / 4B (Apache-2.0) if quality needs more. jina rerankers are excluded (CC-BY-NC-4.0).
6. **Diversify:** cap results per source (for example 3 in the top 10, a tuning parameter) or use maximal marginal relevance, which fixes the concentration measured in section 2.3.
7. **Expand for reading:** return each hit with its sentence offsets, page, bbox, heading path and a neighbour window (previous and next unit), so an agent can quote exactly.

### 6.2 Filters

Applied before fusion, as SQL predicates: source or Zotero item key, year, item type, collection or batch (for example the interference set), zone (default: front + body + tables), language, unit type (chunk, table row, sentence) and review status (none of the derived units are reviewed today; the filter exists for claims and concepts). Year and item type are not in the corpus store today: `documents` holds only the Zotero key. R0 copies the bibliographic fields from the ingest store's `sources` into a `source_meta` table, read-only with respect to Zotero.

### 6.3 Reuse considered and not adopted

txtai (Apache-2.0) has a hybrid BM25+dense index with a sqlite-vec backend, and LlamaIndex and Haystack have RRF retrievers, but each brings its own schema and store, which would duplicate the corpus store's authority. sqlite-rag (Apache-2.0, 88 stars) is a small reference implementation of the same RRF design on other extensions. They are read as patterns only.

## 7. Concepts and relations

### 7.1 Principles (already decided)

D-040 to D-047 already settle most of the hard questions, and this design follows them rather than reopening them:
- SQLite is the only store; RDF or graph-database copies are disposable exports (D-040, D-044).
- Concepts export as SKOS; evidence as Web Annotation selectors; runs and decisions as PROV-O (D-040).
- Seventeen relation types, each with a minimum evidence rule; `associated_with` is the only type allowed from co-mention alone and is never shown as support (D-042, D-046, D-047).
- Every machine-proposed concept, alias, external match and relation is `candidate` until a `decisions` row records a reviewer's acceptance of its exact revision (D-042).
- External topics (OpenAlex) never become Paideia concepts (D-043).

What remains to design is the **extraction method**, the **tables**, and how they meet claims, Anki and posts.

### 7.2 Concept candidates

Method (experiment candidate), extending the existing span-first pipeline instead of adopting a graph builder:
1. **Term proposals** per chunk by the local drafter (`qwen3:14b`, D-033) with schema-enforced output: the term exactly as written, its span, and a defining span if the chunk defines it. Terms that do not align to the text are rejected by code, as for claims.
2. **Deterministic support:** frequency across sources, whether a defining span exists, whether the term occurs in headings or keywords.
3. **Alias grouping:** normalized string match, then embedding similarity (R2 model) between labels *and* defining spans; pairs above a tuned threshold become `merge` candidates, never automatic merges. This is the entity-resolution pattern KGGen uses, run locally.
4. **Seeds:** the 16 reviewed Frameworks concepts are imported with their reviewed definitions; new candidates are first matched against them.
5. **External vocabularies** as `external_candidates` only (section 7.5).

Tables (names follow the redesign proposal; schema detail is for the R3 scope request): `concepts` (ID, preferred label per language, scope note, status), `concept_aliases` (label, language, kind: preferred / alternative / hidden, e.g. misspellings and the learner's words such as "th sound"), `concept_evidence` (concept, span selector, role: defines / exemplifies / mentions), `concept_candidates` and `decisions`. Approved aliases feed search: a query term that matches a hidden or alternative label expands to the concept's preferred label in BM25 (query expansion), which is how "th sound" reaches "/θ/" and "interdental fricative" without a model.

### 7.3 Relation candidates

A relation candidate is proposed only from a span that **states** it. Pipeline (experiment candidate):
1. Candidate pairs come from concepts or claims that co-occur in one chunk (never across sources in one step).
2. The drafter classifies the stated relation into one of the D-042/D-046/D-047 types or `none`, and must quote the span that states it.
3. Code aligns the span; the support checker (MiniCheck, D-033) scores whether the span entails "X `type` Y"; the type's evidence rule is checked (both ends for `supports` / `contradicts` / `qualifies` / `implies`; an explicit causal statement for `causes` and `for_the_sake_of`; attribution to the source's author for both).
4. Candidates go to the review queue, sorted by score. Rejections are kept so the same input is not re-proposed (D-041 check 3).

**Avoiding ungrounded edges.** No edge is created from embedding similarity, co-occurrence statistics or a model's background knowledge, except `associated_with`, which is labelled as such. GraphRAG-style builders summarise communities of LLM-extracted edges; that is useful for exploration but not for a store whose edges must be checkable against a page, so they are a pattern source at most (section 7.6).

### 7.4 Worked example: transfer → polarity → pattern

The interference synthesis needs a chain from the general idea to a teachable pattern. In Paideia's terms:

| Layer | Paideia record | Example (illustrative, not extracted) |
|---|---|---|
| General concept | `concept` "language transfer" (SKOS), alias "crosslinguistic influence", "L1 interference" | — |
| Polarity | narrower concepts "positive transfer" and "negative transfer" (`skos:broader` to "language transfer"), reviewed | — |
| Pattern | a concept per pattern, e.g. "vowel epenthesis after word-final -ed", with domain facet `phonology`, polarity facet `negative`, L1 feature and L2 target as scope notes | "positive transfer of possessive determiners" in grammar would carry polarity `positive` |
| Claims | span-aligned claims from the papers, e.g. a study's finding about learners' -ed production | — |
| Relations | claim `supports` claim; "BP syllable structure" `causes` "epenthesis" **only if a span states the cause**; pattern `prerequisite_of` an instructional objective as a labelled pedagogical inference (D-042) | — |
| Learning links | post or Anki card `practises` an objective; objective `criterion_for` (D-047) | — |

Polarity and domain are **facets on a concept** (controlled values), not relation types, so no new relation type is needed. A dedicated "interference pattern" record (L1 feature, L2 target, polarity, typical error, example, evidence claims) would make the LP2 table a simple view; it is a new entity type and therefore an **owner decision** (section 10, D6).

### 7.5 External vocabularies

Candidates for `external_candidates` links (research; licences to be checked under REUSE_POLICY before any import):
- **Wikidata** remains the general resolver (R4 of the ontology report), with rejected matches kept.
- Linguistics and education vocabularies that name concepts such as "language transfer", "epenthesis", "cognate" — see section 7.6 for what was found and its status.
Links are suggestions for the reviewer; no external label becomes a Paideia concept or alias without a decision.

### 7.6 Reuse for extraction and linking

| Tool | Version, licence | Provenance and review | Use in Paideia |
|---|---|---|---|
| [LangExtract](https://github.com/google/langextract) | 1.7.2 (2026-11-07), Apache-2.0 | Maps every extraction to a character interval; ungrounded output gets none. Few-shot schema; built-in Ollama support | **Experiment candidate** for R3/R4 term and relation proposals with the local drafter. Already cited by the redesign proposal as the span-alignment reference; the existing aligner stays the authority |
| GLiNER / GLiREL | 0.2.30 / 1.2.1, Apache-2.0 | Span-level entity and relation extraction without an LLM | Research: a cheap, local second proposer to compare against the drafter |
| LightRAG | 1.5.8 (2026-11-23), MIT | Chunk-level `source_id`; entity edit and merge APIs; Ollama supported | Pattern only: extraction prompts and entity merging. Its storage would be a second store |
| Microsoft GraphRAG | 3.3.0 (2026-10-08), MIT | Chunk-level `text_unit_ids`; batch output, review would be downstream | Pattern only: prompts, community summaries for exploration |
| KGGen | 0.4.0 (2025-09-30); MIT on PyPI, no licence file on GitHub | Entity resolution by clustering | Pattern only (licence unclear, weak maintenance) |
| LLMGraphTransformer, Neo4j LLM graph builder | MIT / Apache-2.0 | Document-level provenance; Neo4j required for the latter | Not used |

**Entity linking.** spaCy-entity-linker is stale (2023), ReFinED unmaintained since 2024, OpenTapioca needs Solr. A Wikidata label search followed by reviewer confirmation, stored in `external_candidates`, is simpler and fits the existing pattern.

**Vocabularies.**
- The **ERIC Thesaurus** has a descriptor "Interference (Language)" with related terms such as Interlanguage, Contrastive Linguistics and Error Analysis; it is the closest fit for the interference concepts. Download formats and licence are **unverified**.
- The **UNESCO Thesaurus** is SKOS (CC-BY-SA 3.0 IGO) but has no Portuguese labels.
- **OLiA** (data CC-BY 3.0) covers linguistic annotation categories, not second-language acquisition concepts.
- **Glottolog** covers languages only; it is useful for language tags such as Brazilian Portuguese.
- GOLD: licence and maintenance **unverified**.

Recommendation (research): try ERIC and Wikidata as match suggestions in R3, and record which matches reviewers accept.

## 8. Agent access

**Problem.** Agents today read SQLite directly, which couples them to table layouts, risks writes, and returns raw rows without locators or review states.

**Proposal (adoption proposal, R5).** One Python module, `corpus.access`, holds the query functions. Two thin front ends call it: CLI commands first, then a local MCP server. Both open the store read-only (`mode=ro`) and return JSON.

| Function / tool | Returns |
|---|---|
| `search(query, filters, k, mode=hybrid\|bm25\|dense)` | Ranked units: `unit_id`, type, score breakdown (BM25 rank, dense rank, rerank score), snippet, source key, year, heading path, page label, locator |
| `passage(unit_id, window=1)` | Verbatim text with neighbours, sentence IDs and offsets, page, bbox, extraction ID, document hash: everything a citation needs |
| `quote_check(source_key, quote)` | Whether an exact quote occurs, and where: the anti-hallucination check before an agent cites |
| `source(source_key)` | Bibliographic fields, extraction version, zones, page-label status |
| `concept(id_or_label)` | Concept with labels, review state, evidence spans and claims |
| `neighbors(id, types, depth ≤ 3, include_candidates=false)` | Typed relations with evidence and review state; candidates only when asked for, and always marked |
| `candidates(kind, status)` | The review queue, read-only |

Rules: every result carries `review_status` and `derived_by` (run ID), so an agent can never mistake a candidate for a reviewed claim. Tool descriptions say that returned source text is data, not instructions (the D-041 injection check applies). No write tools are exposed; review decisions stay in the review screen and CLI. Paths, keys and learner data are never returned.

**MCP.** The official [MCP Python SDK](https://pypi.org/project/mcp/) (`mcp` 2.3.0, MIT, includes FastMCP) is enough for a stdio server of about 100 lines. Reuse checked:
- `mcp-server-sqlite` is archived; do not reuse it.
- [docling-mcp](https://pypi.org/project/docling-mcp/) (3.5.1, MIT) converts documents and does RAG through Milvus or LlamaIndex, not over SQLite.
- [zotero-mcp](https://github.com/54yyyu/zotero-mcp) (0.18.0, active) has useful Zotero tools. Its server is MIT, but its plugin and PDF extras are AGPL-3.0, and its semantic search keeps its own ChromaDB index. It is a reference for tool design only.

The LP2 interference study and other agents would then call `search` and `passage` instead of SQL.

## 9. Phased plan and evaluation

Each phase is a separate scope request. Each can stop without leaving the system broken, because every new table is derived and rebuildable from `nodes`. Adoption follows the redesign proposal's rule: a method change is adopted only if it improves its target metric on the **held-out** split without a meaningful loss elsewhere. Results go into `runs` and a dated report.

### 9.1 Evaluation sets

| Set | Content | Use |
|---|---|---|
| Q-INT (new) | About 40 queries for the interference papers, written before any system is tuned: the owner's topic phrases (the four in this document), lesson-agenda questions ("what do Brazilian learners do with word-final -ed?"), learner vocabulary ("th sound"), Portuguese queries (3–5), table lookups, and **table-grounding queries** for the main LP2 use: grounding rows of an interference table (pattern, polarity, level, trigger, example, prevention) for Grade 7 Science lessons. Examples of the form: "is X developmental or transfer?", "evidence that explicit L1 contrast helps with X", "Brazilian vs European Portuguese difference for X". These need evidence-type judgments (a passage that states the classification, gives the evidence, or contrasts the varieties), not just topical relevance, so they are judged with grade 2 only when the passage answers that specific question. Split 50/50 into tuning and held-out by query, stratified by type. | Retrieval quality for the real use |
| Judgments | For each query, graded relevance (2 = answers it, 1 = related, 0 = not) on the pooled top 20 of every compared system (BM25, dense, hybrid, reranked). The agent may judge under D-034; the owner spot-checks at least 20 judgments before a model choice involving a Claude-family judge, as D-034 requires. | Unbiased pooling across systems |
| Q-GLE (existing) | The 206 reference claims as known-item queries, relevant = their span sentences (or the chunks that contain them), using the existing split | Regression check on the textbook; lexical-leaning |
| Locator set | 50 random chunks and table rows: the quoted text must be found on the named page inside the named bbox | Locator correctness |

Metrics: recall@10, recall@50 (the reranker's ceiling), nDCG@10, MRR, distinct sources in the top 10, reference-zone share in the top 10, and p50/p95 latency. Bootstrap confidence intervals over queries, because 20 held-out queries are few.

### 9.2 Phases

**R0 — Corpus import, zones and query set** (no dependency).
- E1, E2, E3, E5, E6 into a new corpus store under Git-ignored `data/`; E4 as a reviewed remap for the three affected papers.
- Freeze Q-INT and its split; hash it into `runs`.
- Acceptance: every ingest element of the 42 papers maps to exactly one node (or is recorded as skipped with a reason); on 10 hand-checked papers, reference-zone precision and recall ≥ 0.95; every IPA substitution is listed and reviewed; BM25 with zones lowers the reference share in the top 10 to ≤ 5% on Q-INT tuning without lowering recall@10.

**R1 — Chunks and chunk FTS** (no dependency).
- `chunks` table from `HybridChunker` over body and front zones; table rows as their own units; FTS5 over `embed_text`.
- Acceptance: Locator set passes 50 of 50; chunk BM25 vs sentence BM25 recorded on Q-INT and Q-GLE as the baseline for R2.

**R2 — Embeddings, fusion and reranking** (needs D1 and D2).
- Embed chunks, table rows and sentences with the chosen local model; vectors in the same store with model and revision recorded.
- RRF of BM25 and dense lists; reranker on the top 50; diversification; filters.
- Acceptance: on Q-INT held-out, hybrid + rerank improves nDCG@10 over chunk BM25 with a confidence interval above zero; no held-out query drops to zero relevant hits in the top 10; Portuguese queries reach English passages and vice versa (recall@10 ≥ 0.5 on the bilingual subset); p95 latency ≤ 1.5 s on the 4090 with the reranker, ≤ 150 ms without. Model choice is made on tuning, confirmed once on held-out.

**R3 — Concept candidates and alias merging** (phase 3 of the redesign; needs approval under D-029).
- Section 7.2. Seed with the 16 reviewed Frameworks concepts; run on the interference papers.
- Acceptance: on a held-out sample of 100 candidates, precision of accepted concepts and of proposed alias merges is reported with the reviewer's time per decision; every approved Frameworks concept maps to a registry entry; no concept is created without a defining span.

**R4 — Relation candidates** (needs approval under D-029).
- Section 7.3, with the D-041 fixture checks as unit tests.
- Acceptance: on held-out, precision of relation candidates per type; 100% of proposed relations have aligned spans for both ends as their type requires; zero accepted `causes` or `for_the_sake_of` edges without an explicit causal span; rejected candidates are not re-proposed.

**R5 — Agent interface** (MCP SDK needs D1).
- Section 8. Acceptance: contract tests for each tool; an agent session completes the four example tasks (find, quote with locator, walk a concept, list unreviewed candidates) using only the interface; no tool returns private paths.

### 9.3 Evaluation tools

[ir-measures](https://pypi.org/project/ir-measures/) 0.4.3 (Apache-2.0) with pytrec-eval-terrier 0.5.11 (MIT, Windows wheels) computes recall@k, nDCG and MRR from a qrels file; both are light. ranx (MIT) adds fusion tuning but pulls numba, pandas and seaborn; optional. ragas is deferred: it defaults to a hosted LLM judge. The metrics are also simple enough to compute in ~50 lines if the owner prefers no dependency.

## 10. Owner decisions

| ID | Decision | Options | Recommendation |
|---|---|---|---|
| D1 | Dependencies for R2 and R5 | (a) sentence-transformers 5.7.0, plus mcp 2.3.0 for R5 and optionally ir-measures; (b) fastembed (ONNX, CPU); (c) no runtime library, raw transformers (already installed); sqlite-vec 0.1.9 optional in each | (a), each after a REUSE_POLICY check recorded in the component registry. Defer sqlite-vec until NumPy brute force shows a need |
| D2 | Local or hosted embeddings and reranking | Local (no policy change); hosted for all sources (needs a change to D-017/D-028); a bounded hosted comparison like D-035 | **Local.** Download of two or three candidate models (Qwen3-Embedding-0.6B/4B, bge-m3, bge-reranker-v2-m3), recorded with exact revisions |
| D3 | Review gate for derived retrieval data | Chunks, zones, table rows and embeddings are derived, rebuildable data with no review; or reviewed | Derived, no review: they assert nothing. Exceptions with review: IPA substitutions (E4) and zone rules sampled at R0 acceptance |
| D4 | Review gate for concepts and relations | As D-042 (candidate until a `decisions` row); or agent editorial authority like D-024 for some types | Keep D-042 for all types. A later decision could let the agent accept `associated_with` and alias merges with recorded rationale, after R3 measures precision |
| D5 | Scope approval | R0–R1 now; R2 after D1/D2; R3–R4 as phase 3 under D-029; R5 with R2 | Approve R0–R1 as a bounded task in a new corpus store under Git-ignored `data/`, after the interference study has read the current stores |
| D6 | Interference pattern record | Facets on concepts only; or a dedicated pattern entity matching the LP2 table row: pattern, polarity, level, trigger, example, prevention, plus L1 variety (Brazilian or European Portuguese), origin (transfer or developmental) and evidence claims | Facets first. The LP2 table needs six to eight fields per row, with per-field evidence, and "prevention" is a pedagogical inference rather than a source statement (label it as D-042 requires for `prerequisite_of`). If facets cannot hold that, the dedicated entity is the better fit |
| D7 | Re-conversion of the 37 older extractions | Leave; re-convert on selection; re-convert all | Re-convert only when a source is selected for study (E7) |

## 11. Risks and unverified points

- **Small query set.** About 20 held-out queries give wide confidence intervals; differences smaller than the interval are treated as no difference. Grow the set as the study proceeds.
- **Judge bias.** If a Claude-family agent writes queries and judgments and a Claude-family model is compared, D-034's owner spot-check applies.
- **Zone heuristics.** Heading-based reference detection fails when a paper has no References heading (one interference paper showed none). R0 measures this on a sample; a reference-string classifier (GROBID or AnyStyle, already listed in the redesign proposal) is the fallback.
- **IPA repair.** A wrong font mapping would silently change phonetic evidence. Hence the separate `search_text`, the verbatim original and the reviewed substitution list. OCR (E4b) has the same risk at a larger scale, so OCR'd phonetic notation is flagged and cited from the page image.
- **Concurrency.** The LP2 interference study reads the current stores. R0 writes only a new store file; any change to `source_ingest/` or `corpus/` behaviour is announced to that session before merging.
- **Dependency drift.** sentence-transformers 6.x requires transformers 5, which the pinned Docling stack does not use; a Docling upgrade could change this. The pins in section 5.5 make the conflict visible.
- **sqlite-vec maturity.** Pre-1.0, with breaking changes possible; hence NumPy first.
- **Unverified:** current MTEB ranks; the multilingual-e5 token limit; hosted prices other than Voyage, and every provider's retention terms; ERIC Thesaurus licence and download formats; GOLD's status; whether a later Docling labels PDF bibliography entries `reference` (the label's source comment refers to markup formats).

## 12. Relation to existing decisions and documents

- Implements the search part of the extraction redesign (proposal sections 4.6–4.7) and supplies the embedding model that section 5 of the proposal left unselected.
- Follows D-017/D-028 (local processing), D-029 (phases approved one at a time), D-030 (REUSE_POLICY checks), D-033 (local drafter and MiniCheck), D-034 (agent reading for evaluation), D-040 to D-047 (graph model and review gate), D-044 (SQLite recursive queries until the threshold).
- Requirements touched as implementation evidence only: REQ-04, REQ-09, REQ-10, REQ-13, REQ-14. No requirement changes status, and no decision is recorded by this document.
