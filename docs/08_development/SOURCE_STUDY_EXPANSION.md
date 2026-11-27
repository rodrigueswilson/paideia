# Source-first study expansion

Start with the ingested corpus and a teaching objective. Check the current concepts and card prompts for overlap. Search the source database for candidate passages with original PDF coordinates.

```powershell
python -m anki_evidence.expansion --source-db $sourceDb --term 'curriculum' --term 'artefacts' --limit 30
```

Pass `--item` to restrict the search to an ingested Zotero item. The result includes the document hash, extraction ID, element ID, original page, and passage text. Keep this output local. Search is literal and ranks by matched terms. Selection and interpretation still depend on reading the original pages.

For each concept, propose a concise definition, a sourced or separately labeled illustrative example, a practical application, and a recall prompt. Record each exact factual claim with its checked original page, extraction locator, and rationale. Compare definitions and examples with the original PDF and distinguish the author’s argument, a report from a literature review, and a classroom suggestion.

Use the existing [Anki edit workflow](ANKI_EDIT_WORKFLOW.md) to rehearse the additions. The reusable `stage_reviewed_additions` function checks the rehearsal hashes and readback, matches each exact statement with its attested locator, verifies the original attachment, and records dispositions in an isolated review store. For an editorial preview, build topic assignments and use the [post workflow](STUDY_POST_WORKFLOW.md) to approve the exact private post revisions. In the private app, `include_graph_posts` includes approved posts from the graph review snapshot. `proposed_anki_notes` identifies rehearsal cards so the graph displays proposals without presenting copy-only IDs as live IDs.

The next reusable step is to bind source reviews to a stable concept key and exact claim text. After an approved live batch, use the live readback to transfer those bindings to the new live note and card IDs, then regenerate the affected profile references and post revisions. Keep original-page judgment, editorial approval, and exact Anki batch approval explicit. Add sources only when a specific unresolved question or claim requires evidence the current corpus does not provide.
