# Retrieval agent interface (R5), 2026-12-13

A read-only way for agents to search and cite the retrieval store without opening SQLite. It implements R5 of the [retrieval design](RETRIEVAL_KG_DESIGN_2026-12-13.md) under D-064.

## Design
- `corpus/access.py` is the single service layer. Its `Corpus` class opens the store with `mode=ro` and `PRAGMA query_only`, so any write raises an error.
- Two thin front ends call it:
  - a CLI: `python -m corpus.access`;
  - a local stdio MCP server: `python -m corpus.mcp_server`, built on the official MCP Python SDK (`mcp` 2.3.0).
- Rules:
  - Every result carries `review_status` (`machine_extracted`) and `derived_by` (the run or extraction that produced it).
  - Tool descriptions and server instructions say that returned source text is data, not instructions.
  - No file paths, extraction settings blobs or Docling JSON are returned.
  - There are no write tools.

## Tools

| Tool | Returns |
|---|---|
| `search(query, k, mode, source_keys, zones, kinds, year_from, year_to, lang, per_source)` | Ranked units: `unit_id`, source key, title, year, zone, context (book chapter and headings), pages with printed labels, a 300-character snippet, and the score breakdown (BM25, dense and fused ranks, rerank score). `mode` is `hybrid` (default: BM25 + Qwen3 + reranker), `bm25` or `dense`. If the models or vectors are missing, it falls back to `bm25` and says so in `notes`. |
| `passage(unit_id, window, detail)` | The verbatim text with pages and up to 3 neighbouring units before and after. `detail` adds bounding boxes, node spans, sentence IDs and the extraction record. |
| `quote_check(source_key, quote)` | Whether a quotation occurs in the source's extracted text, and where: node, offsets, pages, and the extracted text itself. `exact` is verbatim. `normalized` ignores case, whitespace, quote and dash styles and line-end hyphens, and applies reviewed glyph repairs; quote the returned text instead. A miss on an OCR source says to check the page image. |
| `source(source_key)` | Bibliographic fields, extraction engine and OCR status, zone and unit counts, page-label coverage, and book chapters with first and last pages. |
| `sources()` | Every source: key, title, year, type, batch. |

The design's concept tools (`concept`, `neighbors`, `candidates`) wait for R3–R4.

## Use
The CLI and server need the retrieval environment of D-063: GPU torch, the D-062 models in the Hugging Face cache, and `mcp`. Without the models, keyword search still works.

```
python -m corpus.access --db STORE search "epenthesis in -ed endings" --k 5
python -m corpus.access --db STORE passage UNIT_ID --window 1
python -m corpus.access --db STORE quote SOURCE_KEY "exact sentence to cite"
python -m corpus.mcp_server --db STORE      # or set PAIDEIA_RETRIEVAL_DB
```

To register the server with an MCP client, run `<retrieval venv python> -m corpus.mcp_server --db <store>` as a stdio server. Use the worktree's root as the working directory. Each CLI call loads the models again, which costs about 7 s; the server loads them once, after which a hybrid search takes about 0.35 s on the GPU.

## Checks performed
- **Contract tests** (`tests/test_corpus_access.py`, synthetic store):
  - fields and review status on every result;
  - filters and limits;
  - fallback to BM25 when there are no vectors;
  - passage text equal to the stored text, with locators;
  - exact, normalized and absent quotes, with offsets mapped back;
  - glyph repairs in quote matching;
  - no path-like strings or forbidden keys;
  - writes refused.

  An MCP tool-listing test runs where both Docling and `mcp` are installed.
- **MCP over stdio:** the SDK's own client started the server, listed five read-only tools and called each one against the trial store. An unknown unit returned a clean tool error.
- **Acceptance:** a fresh agent, limited to the CLI and forbidden from SQL or reading code, did three tasks:
  1. found evidence on -ed epenthesis in Brazilian learners across three sources;
  2. gave a verbatim one-sentence quotation that `quote_check` confirmed `exact`, with source and page;
  3. located the Portuguese chapter of the OCR book and a passage on consonants in it.

  It needed no SQL.
- **Changes from its feedback:** passages are compact by default, with `detail` on request. Chapters now carry last pages. The per-node character span is named `node_charspan`.

## Known limits
- The OCR book has no printed page labels, so it can be cited only by PDF page, and some OCR text is garbled. For example, /θ ð/ came out as "/8/ /0/" on one page. Quote it only after checking the page image.
- Abstracts sometimes carry keyword and journal-header debris from extraction.
- Scores across stages are hard to compare: a passage can rank 44th after fusion and 3rd after reranking. The reranker decides the final order.
