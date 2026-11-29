# Concept-to-evidence graph pilot

Status: bounded local proof, 2026-11-26. This branch is for owner/lead review. It addresses REQ-04, REQ-06 and REQ-09 without changing Anki/Zotero data or the synthetic learning-loop scope. The output database is ignored local derived data.

The later [Frameworks knowledge graph](FRAMEWORKS_KNOWLEDGE_GRAPH.md) projects reviewed claims and their learning materials into Paideia. The description below records the earlier candidate mention pilot.

## Learning use case

Starting with a concept such as *funds of knowledge*, find the Zotero sources and exact PDF page/Docling element locators where the term occurs. A reviewer can inspect those passages and classify claims before creating an explanatory feed post, comparison prompt, diagram, or Anki proposal. A term mention is a **candidate**, not evidence of agreement or support. This distinction matters for the Frameworks deck review: a card may name a real author while adding an unsupported detail.

## Current projection

`source_ingest` remains the local authority for Zotero source records, document hashes, extraction versions, and text/table/figure elements. `concept_graph` reads that SQLite database in read-only mode and builds a separate, rebuildable SQLite graph projection. It stores four node kinds (`concept`, `person`, `source`, `passage`), `HAS_PASSAGE` and `MENTIONS` edges, review status, extraction/element IDs, local PDF page, and Zotero library/item keys. It stores no extracted passage text. The fixed seed vocabulary and phrase matching are deliberately small and auditable; they are an entity spotting baseline, not general NER.

Run from a worktree with `source_ingest` data available:

```powershell
python -m concept_graph build --source-db <local-source-db> --graph-db data/concept_graph_pilot.sqlite
python -m concept_graph map --graph-db data/concept_graph_pilot.sqlite --entity concept:funds_of_knowledge
```

On the approved 11-source local extraction group, the initial projection examined 2,220 text elements and produced 412 passage nodes and 444 candidate mention edges. A second run produced the same counts. Four example candidate counts: funds of knowledge 140, translanguaging 157, funds of identity 24, *confianza* 16. These are occurrences across extraction elements, not unique claims or verified support. The source DB is unchanged.

## Identity and provenance

`Source` points back to the Zotero library/item key and the `source_ingest` source ID. `Passage` points to an extraction ID and element ID with local PDF page. A future `Claim` must be a separate node with an explicit support/contradiction relation and a reviewer decision. The graph must not infer `SUPPORTS` from `MENTIONS`. The projection records a source/extraction fingerprint and refuses to append to an existing graph when that set changes; rebuild the derived database, then revalidate any downstream post/card. This check is not a full source-integrity audit.

External IDs are stored separately as candidate matches. Public label/alias searches may suggest a Wikidata QID or Google Knowledge Graph ID, but a human or deterministic disambiguation check must compare type, name, context and alternate candidates. A public entity ID does not validate any claim from a private PDF. We sent only the public name “Pierre Bourdieu” to Wikidata's search API; the top result `Q156268` was stored locally as a **candidate**. No source text or learner data was sent. The initial pilot made no Google API call.

Follow-up Google lookup, 2026-11-26: After the owner supplied a local key and requested a search, 12 public vocabulary labels were queried against Google Knowledge Graph Search API. Five labels returned exact-name results, producing 11 locally stored candidate IDs. Seven labels returned no exact-name result; some top-ranked results were unrelated. Multiple same-name person IDs demonstrate that exact spelling is insufficient for identity resolution. No private source passage or learner data was sent. The API key was sent to Google as required for the requests but was not stored in the graph or report. A local ignored report records the candidate IDs. No candidate was promoted to verified and no claim relation was created.

## NER and external graph route

1. Keep the phrase-matching baseline for known course concepts and authors; measure precision/recall on a hand-labeled, authorized passage sample before adding an NER model.
2. Candidate NER labels: person, work, concept, organization, place. Retain observed surface form, language, passage locator, model/rule version and confidence. Do not merge entities solely on spelling; for example, two people can share a name.
3. Resolve names against Zotero metadata and local aliases first. Query Wikidata for public entity labels/IDs only; it offers entity search and structured CC0 data. Wikipedia prose is a different licensing and evidentiary layer. [Wikibase API](https://www.mediawiki.org/wiki/Wikibase/API/en), [Wikidata licensing](https://www.wikidata.org/wiki/Wikidata:Licensing).
4. Google's Knowledge Graph Search API is an optional second resolver. Its search response returns entity candidates in JSON-LD and requires an enabled project/API key. Keep its response and usage terms under separate review before durable import. No key is requested or stored in this pilot. [Google prerequisites](https://developers.google.com/knowledge-graph/prereqs), [entity search reference](https://developers.google.com/resources/api-libraries/documentation/kgsearch/v1/python/latest/kgsearch_v1.entities.html).

## Feed-post and graph evolution

A post draft should carry: learning objective, target concepts, claim IDs, source evidence locators, distinction between quotation/paraphrase/inference/generated explanation, generation version, and review disposition. The reviewer should inspect every supporting passage in the PDF, resolve conflicting passages, and approve wording before a post appears in the feed. Anki proposals follow the same gate and remain under Anki's scheduling authority (D-012).

Next schema step: add reviewed `Claim` nodes and typed, evidence-bearing relations (`SUPPORTS`, `CONTRADICTS`, `DISTINGUISHES`, `BUILDS_ON`) only after a small human review workflow. Then generate one private draft post comparing two course concepts from verified claims. A diagram can read the same reviewed relations. The initial SQLite edge tables can answer this course use case without a graph server. Evaluate Neo4j only after measuring query complexity, three-hop traversal time, update behavior, operational cost, and whether the proposed queries are materially easier there; D-005 remains proposed. [Neo4j constraint documentation](https://neo4j.com/docs/cypher-manual/current/schema/constraints/).

## Limits and checks

The pilot has four synthetic tests: idempotent projection with locator preservation/no passage text, candidate-only external link, missing-source handling, and changed-extraction rejection. Real-run counts are a functional smoke check, not an accuracy evaluation. High-frequency matches include citations and reference lists; a mention may be critical, historical, or irrelevant. OCR and Docling extraction remain unreviewed. No claim or post was generated from these mentions.
