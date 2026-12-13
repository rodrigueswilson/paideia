# Private study post workflow

The workflow assembles a study post from active, supported paraphrases in the evidence review store. Each claim includes the original PDF title and local page, Zotero item key, document hash, extraction and element locators. Before accepting a citation it resolves the attachment through a private manifest and checks the original PDF's bytes.

For a reviewed Book Section, the reader and graph also display the original whole-book PDF page and printed page derived from the chapter intake manifest. Editorial `show` and packet output can display the same mapping without changing an approved post revision. The PDF link still opens the checked chapter attachment at its local page.

## Draft and review

Use a private editorial database separate from the source and claim databases. Keep it, the manifests and any Markdown previews in the ignored local data directory. Supply repeatable `--manifest` arguments when the claims use multiple source batches.

```powershell
$postArgs = @('--db', $editorialDb, '--review-db', $reviewDb, '--source-db', $sourceDb, '--manifest', $manifest)
python -m anki_evidence.posts @postArgs enqueue --title $title --objective $objective --prompt $recallQuestion --claim $claimOne --claim $claimTwo
python -m anki_evidence.posts @postArgs list
python -m anki_evidence.posts @postArgs show $revision
python -m anki_evidence.posts @postArgs packet $revision --output data/editorial-packet.html
```

Use active claim IDs from the evidence report. The draft records their current paraphrases and a separate recall question. The revision hash binds the exact wording and evidence locators. `show --output` writes a private Markdown copy for the editor.

For a revision with reviewed concept profiles, supply `--graph-topics` with the private profiles file. Pass `--concept` once per profile when enqueuing. The workflow binds each definition and example from the sources to the original PDF pages recorded for its reviewed claims. Illustrative examples and bilingual classroom suggestions are separately labeled in the draft and review packet. The editor checks whether both are consistent with the concept and whether the suggestion is usable in the classroom.

```powershell
$postArgs += @('--graph-topics', $topics)
python -m anki_evidence.posts @postArgs enqueue --title $title --objective $objective --prompt $recallQuestion --claim $claimOne --concept $concept --supersedes $approvedRevision
```

The packet uses Poppler's `pdftoppm` on PATH and contains the cited original page images. It renders each unique document and page once, with all the associated claims beside it. It verifies the original attachment hashes and renders from temporary local copies that match those hashes. Keep the self-contained HTML private because it includes original source pages.

Under [D-024](../09_governance/DECISION_LOG.md#d-024--agent-editorial-authority-for-private-study-posts), the agent is responsible for editorial decisions on private study posts that use current supported paraphrases and verified original PDF page citations. For each exact revision, the agent compares the wording and citations with the original pages, checks the recall question for misleading implications, and records its identity and rationale. It may approve a revision that passes without separate owner signoff. It requests changes when the evidence or wording falls short and refers posts outside this scope to the owner.

```powershell
python -m anki_evidence.posts @postArgs decide $revision approved --editor $editor --rationale $rationale
```

Use `changes_requested` to return a draft for revision. Submit the changed content as a new revision. Approval is local and tied to the exact revision. The approval command automatically verifies that the dynamic feed contains the same revision, claims and citations. If that check fails after approval, the decision remains recorded and the command reports the failed feed check. Retry the check using `verify-feed` after inspecting the evidence. An approved and eligible replacement takes the previous revision's place in the feed. The editorial database retains both revisions and their decisions. Supply the same `--graph-topics` file when checking or reading a feed containing these revisions.

## Feed handoff

```powershell
python -m anki_evidence.posts @postArgs feed
python -m anki_evidence.posts @postArgs verify-feed $revision
```

This outputs structured private JSON for a feed reader. It returns approved revisions with current claim versions, reviewed evidence and matching PDFs. A pending, returned or stale revision is absent. The synthetic pilot feed is a separate system. Consume this output at read time to retain the source checks.

The [local Frameworks reader](PRIVATE_FRAMEWORKS_READER.md) consumes the same checked handoff and provides reading and recall practice.

## Frameworks trial

The first real draft compares funds of knowledge and funds of identity. The editor checked its three paraphrases against two original PDF pages and approved the exact revision. The private feed handoff returned that revision with all three citations. The approved Markdown preview and editorial database are in ignored local storage.

The Frameworks packet displays three claims alongside two unique original pages. The editor judges whether each paraphrase preserves the source's meaning and whether the practice question creates a misleading implication. In this trial, a single resource can serve both roles. The distinction in the post concerns how the resource is used.

The follow-up batch grouped the remaining 22 active supported Frameworks claims into seven posts. The agent reviewed 23 distinct original PDF pages across the batch, recorded a rationale for each exact revision under D-024, and verified all seven in the private feed. Together with the first post, the feed covers all 25 active supported Frameworks claims.
