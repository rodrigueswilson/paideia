# Candidate registry — no dependencies adopted
URLs are research starting points carried forward from planning; current availability, license and maintenance not independently rechecked for this release.

| Candidate | Upstream | Evaluation |
|---|---|---|
| Anki core | https://github.com/ankitects/anki | Embedded vs external; AGPL implications |
| AnkiDroid | https://github.com/ankidroid/Anki-Android | Android reference; GPL/component terms |
| FSRS | https://github.com/open-spaced-repetition/py-fsrs | Independent scheduling; compatibility experiment |
| HLR | https://github.com/duolingo/halflife-regression | Historical research baseline, not current Duolingo |
| ePoc | https://epoc.inria.fr/en/ | Offline mobile renderer, content schema or platform foundation |
| H5P | https://h5p.org/ | Interactive exercise renderer, offline, event hooks, per-library terms |
| Docling | https://github.com/docling-project/docling | Extraction benchmark, model licenses |
| PyMuPDF | https://github.com/pymupdf/PyMuPDF | PDF fallback, AGPL/commercial considerations |
| pdfplumber | https://github.com/jsvine/pdfplumber | Tables and extraction |
| Tesseract | https://github.com/tesseract-ocr/tesseract | OCR |
| PDF.js | https://github.com/mozilla/pdf.js | Embedded reader |
| EPUB.js | https://github.com/futurepress/epub.js | EPUB renderer |
| Open Notebook | https://github.com/lfnovo/open-notebook | Source-grounded AI workflow |
| Lute | https://github.com/LuteOrg/lute-v3 | Language reading/lexical tracking |
| LibreLingo | https://github.com/kantord/LibreLingo | Course formats; check maintained forks |
| LanguageTool | https://github.com/languagetool-org/languagetool | Grammar feedback |
| spaCy/Stanza | https://github.com/explosion/spaCy ; https://github.com/stanfordnlp/stanza | Linguistic analysis |
| Neo4j | https://github.com/neo4j/neo4j | Graph persistence later |
| Cytoscape.js | https://github.com/cytoscape/cytoscape.js | Graph visualization |
| Mermaid | https://github.com/mermaid-js/mermaid | Diagrams |
| Oppia | https://github.com/oppia/oppia | Instructional sequences reference |
| Calibre/Pandoc | https://github.com/kovidgoyal/calibre ; https://github.com/jgm/pandoc | Conversion |

Secondary candidates: OCRmyPDF, EbookLib, Moodle, Open edX, Graphviz, Excalidraw, Markmap, React Flow, Whisper, eSpeak NG, LlamaIndex, Haystack, Ollama, LiteLLM, DuckDB, River and ECharts. Do not introduce without a concrete requirement.

Adoption record fields: candidate ID, exact URL, checked date, version/commit, license file and exceptions, proof-of-concept results, security and dependency review, alternatives, integration/exit costs, disposition, decision ID.

## Retrieval models (D-059), checked 2026-12-13

Local open-weight models for R2 of `docs/08_development/RETRIEVAL_KG_DESIGN_2026-12-13.md`. Each was downloaded once from the official Hugging Face repository at the revision below, and is then loaded offline (`local_files_only`). They run through the `transformers` 4.57 and `torch` 2.15 already installed for Docling; no Python package was added. Licence, revision and size were read from the Hugging Face API on the date above. A security review means loading formats: safetensors for two models. The third model's official repository publishes only a pickle checkpoint; it is loaded by `transformers` with torch's `weights_only` loader, which refuses executable pickles. Unmerged community conversions to safetensors were not used.

| Candidate | Exact source | Revision | Licence | Size / format | Role | Disposition |
|---|---|---|---|---|---|---|
| Qwen3-Embedding-0.6B | https://huggingface.co/Qwen/Qwen3-Embedding-0.6B | 97b0c614be4d77ee51c0cef4e5f07c00f9eb65b3 | Apache-2.0 | 1.2 GB, safetensors | Dense embeddings, candidate 1 | Trial (D-059); choice by Q-INT tuning split |
| bge-m3 | https://huggingface.co/BAAI/bge-m3 | 5617a9f61b028005a4858fdac845db406aefb181 | MIT | 2.3 GB, pytorch_model.bin (weights_only load) | Dense embeddings, candidate 2 | Trial (D-059) |
| bge-reranker-v2-m3 | https://huggingface.co/BAAI/bge-reranker-v2-m3 | 953dc6f6f85a1b2dbfca4c34a2796e7dde08d41e | Apache-2.0 | 2.3 GB, safetensors | Cross-encoder reranker | Trial (D-059) |

Runtime: the shared Docling environment has a CPU-only `torch`. Under D-060 the models run in a separate, Git-ignored environment with `torch==2.15.0+cu132` from the official PyTorch index, on the RTX 4090; the shared environment is unchanged.

## Agent interface (D-061), checked 2026-12-13

| Candidate | Exact source | Version | Licence | Role | Disposition |
|---|---|---|---|---|---|
| MCP Python SDK | https://pypi.org/project/mcp/ (modelcontextprotocol/python-sdk) | 2.3.0 | MIT | Local stdio server for `corpus.mcp_server` | Adopted in the Git-ignored retrieval environment only (D-061) |

Notes:
- Installing it added 27 packages, among them pydantic, starlette, uvicorn, httpx2, cryptography and pywin32. torch, transformers and numpy were unchanged.
- Version 2 renamed FastMCP to `MCPServer`. Tools return structured content.
- Alternatives checked in the retrieval design: `mcp-server-sqlite` is archived; docling-mcp targets Milvus or LlamaIndex; zotero-mcp's extras are AGPL. None was reused.
- Exit cost is low: the server is about 100 lines over `corpus.access`, which has no MCP dependency.
