# Private study post workflow

The workflow assembles a study post from active, supported paraphrases in the evidence review store. Each claim includes the original PDF title and local page, Zotero item key, document hash, extraction and element locators. Before accepting a citation it resolves the attachment through a private manifest and checks the original PDF's bytes.

## Draft and review

Use a private editorial database separate from the source and claim databases. Keep it, the manifests and any Markdown previews in the ignored local data directory. Supply repeatable `--manifest` arguments when the claims use multiple source batches.

```powershell
$postArgs = @('--db', $editorialDb, '--review-db', $reviewDb, '--source-db', $sourceDb, '--manifest', $manifest)
python -m anki_evidence.posts @postArgs enqueue --title $title --objective $objective --prompt $recallQuestion --claim $claimOne --claim $claimTwo
python -m anki_evidence.posts @postArgs list
python -m anki_evidence.posts @postArgs show $revision
```

Use active claim IDs from the evidence report. The draft records their current paraphrases and a separate recall question. The revision hash binds the exact wording and evidence locators. `show --output` writes a private Markdown copy for the editor.

After checking the wording, citations and recall question, the editor records a decision on that revision.

```powershell
python -m anki_evidence.posts @postArgs decide $revision approved --editor $editor --rationale $rationale
```

Use `changes_requested` to return a draft for revision. Submit the changed content as a new revision. Approval is local and tied to the exact revision. The workflow only assembles paraphrases, with questions for practice. Verbatim quotations and explanatory prose need their own evidence and review path.

## Feed handoff

```powershell
python -m anki_evidence.posts @postArgs feed
```

This outputs structured private JSON for a feed reader. It returns approved revisions with current claim versions, reviewed evidence and matching PDFs. A pending, returned or stale revision is absent. The synthetic pilot feed is a separate system. Consume this output at read time to retain the source checks.

## Frameworks trial

The first real draft compares funds of knowledge and funds of identity. Three supported claims use two original pages. It is queued for editorial review and the feed handoff is empty. The private draft and its editorial database are available in ignored local storage.
