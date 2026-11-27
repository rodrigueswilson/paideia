# Reusable Anki edit workflow

The workflow accepts exact proposed note fields and revised claim wording. It rehearses them on a collection copy, binds approval to the rehearsal, verifies the live readback, then creates a queue limited to the revised claims.

Run the write commands with the Python executable in the installed Anki 25.9.4 environment. The workflow reuses Anki's backend and writes note changes through its API. The current scope is regular decks and notes that have one card and two fields named Front and Back. A split creates a new card in the same deck with the original note's type and tags. Its review schedule starts as a new card.

## Prepare the batch

Use a Git-ignored local directory per run and a separate review database per Anki collection. These files contain local paths, card wording and a private collection backup.

```powershell
& $ankiPython -m anki_evidence.edit_workflow inspect --collection $collection --deck 'Course::Evidence'
```

Use the note ID and fingerprint from the inspection. The body supplies plain text for fields to replace. An omitted field on an update keeps its existing HTML.

```json
{
  "schema_version": 1,
  "deck": "Course::Evidence",
  "edits": [
    {
      "action": "update",
      "note_id": 123456789,
      "expected_fingerprint": "<fingerprint from inspect>",
      "fields": {"Back": "The reviewed replacement answer."},
      "revised_claims": ["The exact revised assertion for the reviewer."]
    }
  ]
}
```

For a split, include a separate `add` entry with `from_note_id` and its current fingerprint. Supply both fields and the revised claims for the new note. If the original note also changes, include its own `update` entry.

## Rehearse, approve and apply

```powershell
& $ankiPython -m anki_evidence.edit_workflow rehearse --collection $collection --batch data/edits.json --run data/edit-run
```

Open `data/edit-run/rehearsal.json` and review the exact old and new fields and claim statements. The command prints its SHA-256. The run directory must be new. It contains a backup, a verified rehearsal copy and the preview.

An authorized local reviewer records approval using the SHA-256 displayed by the rehearsal.

```powershell
& $ankiPython -m anki_evidence.edit_workflow approve --run data/edit-run --sha256 $reviewedSha --reviewer 'Reviewer name'
```

Close Anki and keep it closed during the apply. This is a local approval record tied to the preview, with the same filesystem trust as the other run files.

```powershell
& $ankiPython -m anki_evidence.edit_workflow apply --run data/edit-run --review-db data/review.sqlite
```

The workflow rechecks the backup and rehearsal copy, rejects intervening changes to notes, card scheduling, review history, or deck structure, then verifies the live changes through Anki and a readback after closing the collection. A successfully applied batch gets `applied.json`. If queueing fails after that receipt was saved, rerun the same command with the same review database to queue the verified edits without applying them twice. If live readback fails or no receipt exists after an interruption, inspect the collection and backup before attempting recovery.

## Review only the revised claims

```powershell
python -m anki_evidence.queue --db data/review.sqlite --source-db $sourceDb --manifest $manifest --batch-receipt data/edit-run/queued.json
```

The scoped queue contains the claims listed in the approved batch. They start unreviewed. Existing evidence stays in the ledger under the earlier card version, and unrelated pending items remain available in the general queue.
