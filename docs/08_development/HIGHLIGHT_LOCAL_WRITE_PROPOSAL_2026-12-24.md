# Proposal: Paideia writes the quote highlights itself, through Zotero's local API

- Status: **Approved** by the owner, 2026-12-24 (D-073): option B; `--apply` only at the owner's request; the trial approved. **Built and trialled** the same day (see "Built" and "Trial" at the end).
- Task: T-2756ec71-52aa-4897-9fe0-42cd8564ff90. Handoff: H-2756ec71-highlight-local-write-proposal.
- Related: D-036 (standing Zotero trust for Paideia), D-037 (writes through the local API), D-069 (Zotero highlights for concept quotes), D-020 (limits on Zotero writes).

## Problem

After every review session, the owner brings the Zotero highlights up to date by hand (see "Zotero highlights" in `CONCEPT_REVIEW_SCREEN.md`). An agent plans the highlights. The owner opens Tools > Developer > Run JavaScript in Zotero, ticks "Run as async function", pastes a script and runs it, and the agent reads the result back. The owner asked for a way to do this through the API, without these manual steps and prompts.

D-069 chose the pasted script because, as its context says, "the local API is read-only" and the web API needs a write-enabled key. That is no longer the whole picture:

- Zotero 10's local API accepts writes once an app holds a key from `/local/authorize` (D-036). Paideia's paper and attachment importers already create items, upload files and read them back this way (D-037, `book_chapters.pipeline.Zotero`).
- The standing grant now holds. On 2026-12-24 three authorization requests for "Paideia reviewed paper additions" each returned `remember: true` in 1.1–2.8 s, so no dialog was shown. Nothing was written, and the key was not printed. D-036's open question, a request that hung on 2026-12-05, did not come back.
- The local API returns Paideia's highlights as ordinary annotation items, with every field the sync script sets (read on 2026-12-24 from Zotero 10.0.11): `parentItem`, `annotationType` `highlight`, `annotationText`, `annotationComment`, `annotationColor`, `annotationPageLabel`, `annotationSortIndex`, `annotationPosition` (a JSON string holding `pageIndex` and `rects`) and `tags`.

## Options

**A. Keep the pasted script (today).** No change. The owner pastes two scripts per review session, and the agent verifies.

**B. A `sync` command that writes through the local API (recommended).** `corpus.quote_highlights` gets a `sync` command that does what the sync script does, from the same plan, through `/api/users/0/items` with the D-036 key:

- **Dry run first.** By default, `sync` reads Zotero, compares it with the plan and prints what it would add, update, leave and remove. It writes nothing. `--apply` writes.
- **The same limits as the script.** It changes only items whose key is in the plan and that carry `paideia-quote`. It creates an item only where its key is free and only on the planned PDF attachment. It removes only planned removal keys that carry the tag. It never touches the owner's own annotations.
- **Safe writes.** Each write sends `If-Unmodified-Since-Version` (as `Zotero.create` and `patch` already do), so an item that changed in Zotero after it was read is refused rather than overwritten. Writes go in batches of at most 50 items, the web API's limit, which the local API is assumed to share. A batch with any failure stops the run, and the failure is reported.
- **A record and a readback.** Every key written, and its before and after state, goes into `sync-<time>.json` beside the plan, under Git-ignored `data/`. Then `verify` runs on its own, and the result is recorded in a handoff as today.
- **Undo.** The highlights are derived data: the plan can always make them again. To take them all away, run `sync --remove-all --apply`, the counterpart of today's remove script. Zotero has no item-level backup to copy while it runs, and none is needed for these items.
- **No prompt.** It uses the same app name and grant as the importers. If Zotero does not answer `remember: true`, the command stops before any write and says so (as `Zotero.authorize` already does).
- **Who runs it.** An agent runs plan, `sync` (dry run), `sync --apply` and `verify` at the owner's request after a review session, and reports the counts. The Run JavaScript scripts stay available as a fallback.

**C. As B, and the review screen syncs after every save.** The highlights would always match the decisions. But each save would then write to Zotero, a failed write would sit in the middle of the review, and an extra sync after a session costs little. Not recommended now.

## Recommendation

Option B. It removes the manual steps without widening what is written: the same items, keys, tags and colours as D-069, under the same D-020 discipline (dry run, record, readback). The only change is the channel: Paideia's own local-API client instead of a script the owner pastes.

## Risk

- **Any local program that sends the same app name gets a write key without a prompt.** This is D-036's existing risk. B adds no new grant. The endpoint is loopback-only, and the owner can revoke the grant in Zotero.
- **The local API's write path for annotations has not been tried.** Reading shows the fields. Whether a create keeps a client-supplied key, as the Zotero web API allows, and accepts `annotationPosition` has not been checked, because checking needs a write. The first build step would be a trial: write the same three accepted highlights the trial script uses today, then open them in Zotero and read them back. If keys are not kept, the command would keep a map from planned to Zotero keys in the plan folder, and the review screen and graph page would read their links from the readback, as they do now.
- **Sync to zotero.org.** As today, highlights reach zotero.org if Zotero sync is on.

## Decisions for the owner

1. **Option:** A (keep the script), B (recommended) or C.
2. **Who may run `sync --apply`:** only at the owner's request after a review session (recommended), or also on the agent's own judgement whenever the plan changes.
3. **Trial:** may the build write the three trial highlights through the local API to test the write path, as the D-069 trial script did?

If approved, the decision log gets an entry that amends D-069's channel and records the trial, and `CONCEPT_REVIEW_SCREEN.md` describes `sync`.

## Owner's decisions (2026-12-24)

1. "Approve option B".
2. Who applies: "Only when I ask".
3. Trial: "Yes, run the trial".

## Built

- `corpus/highlight_sync.py`: `compare` (the dry run), `apply`, `trial`, `remove_all`, and the write record.
- `corpus.quote_highlights sync --plan … [--apply] [--trial | --remove-all]`.
- `tests/test_corpus_highlight_sync.py`: nine tests on a synthetic local API. They cover the dry run writing nothing, every change applied and recorded, the owner's annotations and foreign keys left alone, a missing PDF, a refused write for an item changed since it was read, a create that comes back with another key, batches of 50, the trial, and remove-all.

## Trial

On 2026-12-24, on plan `highlights-20261220-212907.json` (after the owner's script sync and a clean readback):

- Dry run: add 0, update 0, unchanged 1,023, remove 0, problems 0.
- `--trial --apply`: deleted and re-created `Y7S28IK2` (intelligibility), `8RYC5L9N` (explicit information) and `IG8AQS94` (interlanguage). Zotero returned the same keys. The readback matched each highlight's position, sort index, page label, comment, colour, tags and text, and 1,023 of 1,023 planned highlights are present. The record is `sync-20261224-161354.json` beside the plan.
- Not yet exercised on the real API: an update (PATCH), which the next state change will use.
