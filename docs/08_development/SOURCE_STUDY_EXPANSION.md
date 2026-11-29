# Source-first study expansion

Start with the ingested corpus and a teaching objective. Check the current concepts and card prompts for overlap. Search the source database for candidate passages with original PDF coordinates.

```powershell
python -m anki_evidence.expansion --source-db $sourceDb --term 'curriculum' --term 'artefacts' --limit 30
```

Pass `--item` to restrict the search to an ingested Zotero item. The result includes the document hash, extraction ID, element ID, original page, and passage text. Keep this output local. Search is literal and ranks by matched terms. Selection and interpretation still depend on reading the original pages.

For each concept, propose a concise definition, a sourced or separately labeled illustrative example, a practical application, and a recall prompt. Record each exact factual claim with its checked original page, extraction locator, and rationale. Compare definitions and examples with the original PDF and distinguish the author’s argument, a report from a literature review, and a classroom suggestion.

Use the existing [Anki edit workflow](ANKI_EDIT_WORKFLOW.md) to rehearse the additions. The reusable `stage_reviewed_additions` function checks the rehearsal hashes and readback, matches each exact statement with its attested locator, verifies the original attachment, and records dispositions in an isolated review store. For an editorial preview, build topic assignments and use the [post workflow](STUDY_POST_WORKFLOW.md) to approve the exact private post revisions. In the private app, `include_graph_posts` includes approved posts from the graph review snapshot. `proposed_anki_notes` identifies rehearsal cards so the graph displays proposals without presenting copy-only IDs as live IDs.

## Link an approved live batch

Rehearse the exact card proposals against the current collection, record batch approval, and apply through the Anki edit workflow. Seed the live run's review database from the graph ledger that preceded the proposal batch, so it contains the existing reviewed cards without copy-only card rows. Retain the configured proposal preview, its rehearsal directory, and the original review material alongside the new live run.

```powershell
python -m paideia_pilot.expansion_handoff --config $appConfig --preview-run $previewRun --live-run $liveRun --review-db $liveReviewDb --material $reviewedMaterial --editor $editor --activate
```

The handoff matches exact note fields and claim statements, verifies the approved live receipt against Anki, and rechecks original PDF hashes and extraction locators. It rewrites the topic and profile references and creates superseding post revisions with identical wording and citations. The designated editor records approval for the linkage-only revisions by running the handoff. Use `--activate` to point the app at the validated result, then restart the local reader. The prior config and the claim-ID mapping stay with the live run. The post URLs from the proposal preview still resolve through revision ancestry.

Keep original-page judgment, editorial approval, and exact Anki batch approval explicit. Add sources when a specific unresolved question or claim requires evidence the current corpus does not provide.
