# Existing-content local feed

Status: D-049 feed with D-051 embedded Anki review, 2026-11-28.

This view brings the existing approved Frameworks posts, reviewed claims and current concepts into one feed. It reads the local Frameworks service on each reload and does not copy content to a new database or record learner events. The source service remains authoritative for approvals, review status, attachments and original PDF links.

## Run

Start the locally configured Frameworks reader first, as described in `PRIVATE_FRAMEWORKS_READER.md`. Its read-only endpoints must be available on `127.0.0.1:8767`. Then, from this repository root:

```powershell
.\.venv\Scripts\python.exe -m paideia_feed.server --port 8789 --upstream-port 8767
```

Open `http://127.0.0.1:8789`. The **Everything** view interleaves posts, claims and concepts so each type appears immediately. Scroll to load more cards automatically; use the type filters and search to browse. A post opens the existing full reader and recall practice. Claim and concept cards reveal reviewed source pages when those links are available. Qualified claims are visibly labeled; concepts without a reviewed definition are labeled as awaiting one. Reload rechecks the upstream source. No engagement or mastery ranking is implied.

An exact-match feed editorial correction on 2026-11-28 turns the incomplete translanguaging reflection fragment into a complete, source-checked sentence. It applies to the claim card, the approved post's claim, and the concept definition only while their original wording and record IDs match the reviewed version. Each affected view exposes the original wording and correction note. The upstream review and editorial records are unchanged; this correction should be reconciled into a future upstream revision.

Anki card controls use one review area: **Show answer** is replaced by Anki's four rating buttons. Buttons have touch-sized targets. With an Anki card focused, Space or Enter reveals its answer and then selects Good; keys 1–4 select the displayed ratings. The repeated question is removed from the displayed answer only when it exactly matches the rendered question at the start. The Anki-owned card and review record are unchanged by that presentation edit.

At compact widths (760 pixels or less), the feed reuses the pilot's one-hand control gesture. Drag the floating grip sideways to align Show answer, the stacked rating buttons and Find card in Anki to the left or right. Drag vertically to resize them; tap the grip for a side toggle and size selector. The choice is saved in local browser storage for this feed origin.

Post citations use `p.` for one original PDF page and `pp.` for multiple pages. Claim and concept source links identify a single PDF page with `p.`.

The server binds to loopback and does not save private content, queries or study events. It accepts same-origin POST requests for Anki card actions. It returns an unavailable state if the Frameworks source service is stopped or its current checks fail. Source PDF links go to the existing local service, which revalidates attachments before serving pages.

## Include Anki cards

The owner authorized collection-wide card access on 2026-11-28. Start desktop Anki with a working local AnkiConnect API, then start or reload the feed. It reads cards from every deck in the active Anki profile, including cards that are new, learning, due, suspended, buried, or scheduled for later. Cards load in pages of 100 as the user scrolls; 100 is a transport batch, not a card limit. The feed shows the rendered question text, deck, state, and an action to find each card in Anki's browser. A card that Anki does not currently offer for review can be revealed but has no rating controls. If Anki is offline, Frameworks cards remain visible and the feed reports that Anki is unavailable.

Select **Anki cards** to search the full active Anki profile without scrolling through the feed first. The **Deck** picker selects one exact deck; **Card state** offers Due, New, Learning, Review, Suspended and Buried. The search field uses [Anki's search syntax](https://docs.ankiweb.net/searching.html), including ordinary text and terms such as `flag:1`. Results load in pages as you scroll. The **Everything** view retains the mixed feed; its general text search filters items already loaded in that view.

In the **Anki cards** view, choose **Review one card at a time** for a focused presentation of the current search results. Previous and Next move among cards, loading the next Anki search page when needed. A confirmed rating advances to the next card; a card that Anki does not currently allow rating can still be passed with Next. The progress text counts loaded search results, not due cards or reviews completed. **Show all Anki cards** returns to the list, and **Back to Everything** returns to the mixed feed. Refresh or a new Anki search starts the focused view at its first result. Rating choices and scheduling still come from Anki.

The active content type names the view and explains its source. The feed and Anki views keep separate search text while switching between them, so an Anki search does not silently filter Frameworks content. **Clear** removes the current view's query; in the Anki view it also resets deck and card-state filters. Keyboard guidance appears once above the Anki list instead of repeating on every card. At compact widths, deck and state controls share a row.

The mixed-feed search explicitly covers loaded items; Anki search reaches the full active collection. At phone widths, the content-type row scrolls sideways within the page, while cards fit the viewport. After scrolling down, **↑ Filters** returns focus to the selected content filter. **Show answer** is the filled primary action; secondary Anki actions remain outlined. A focused GUI/UX audit and its measured layout checks are in `FEED_GUI_UX_AUDIT_2026-11-28.md`.

If a full-collection Anki search fails, **Retry Anki search** repeats the current query. If answer reveal fails, the affected card shows the error and keeps Show answer available. If a rating request fails, the card shows an alert and a **Refresh cards** action; the rating buttons remain disabled because the request may have reached Anki. Refresh reads Anki's state before another attempt. The phone one-hand dock is visible in Everything and Anki cards, where review controls can appear, and hidden in Posts, Claims and Concepts. The focused interaction audit is in `FEED_INTERACTION_UX_AUDIT_2026-11-28.md`.

AnkiConnect can reject a rating while a card editor is open. The feed now distinguishes Anki's structured `editorConflict`, changed reviewer state and add-on veto errors from a disconnected Anki service. For an editor conflict, finish or close the editor in Anki, then use **Refresh cards** before reviewing again. The feed does not close an editor or repeat an uncertain rating automatically.

Disposable-profile testing reproduced a separate stale-token conflict on learning cards: a prediction accepted immediately can be rejected after a three-second pause. For cards outside Anki's active reviewer, the feed now saves the card's Anki scheduling snapshot and visible choices at reveal, checks the active Anki session and card again at rating time, then requests a fresh native prediction before submitting once. A changed card or changed choices still requires refresh and a new reveal. Anki remains the only scheduler and grader; an uncertain request is never retried automatically.

The earlier `Culture and Immigration::Frameworks` selection and 12-card limit have been superseded by the collection-wide instruction. The `--anki-deck` argument is accepted temporarily for older launch commands but ignored. On 2026-11-28, the active profile returned 152 unique cards across 12 decks through AnkiConnect pagination; browser scrolling displayed all 152 on the Anki filter. Keep Anki open while using the feed. Counts reflect the live profile and may change.

The embedded review instance checked earlier that day ran on port 8792. On an Anki card, **Show answer** fetches the rendered answer and Anki's current rating choices. **Again**, **Hard**, **Good** and **Easy** are offered only when Anki supplies them; the displayed intervals come from Anki. Choosing one submits through AnkiConnect API v1 `scheduling.answer` with a one-time, short-lived state token. Anki writes the review and reschedules the card; the feed reloads. The browser action remains available for editing or for Anki-only card behaviors. The server keeps no card body or rating history.

D-053 adds a constrained card renderer: common structural formatting and referenced local image, audio and video files can appear in the feed. The media endpoint permits only supported basenames actually referenced by the requested card, has an 8 MB file limit, and does not persist the media. SVG responses are sandboxed. The live profile has four image cards; PNG and SVG on an image-occlusion card loaded in the browser. Audio and video playback have only synthetic markup coverage because no live card in the current profile contains either. Arbitrary template CSS and scripts, typed-answer comparison and full Anki visual parity remain outside this implementation.

The **More Anki actions** panel offers Suspend or Resume and flags 0–7 through AnkiConnect API v1. After a successful feed rating or card change, **Undo last Anki action** appears for 60 seconds. It is a one-use request to Anki's collection-wide undo, so an intervening action in Anki can become the action undone. The feed does not claim a card-specific undo. The installed API does not expose bury; **Find card in Anki** opens the card for that action. These controls do not write Anki's collection files directly.

After Anki confirms a rating, the feed keeps its current position and marks that card as rated in this browser view. It moves keyboard focus to the next visible Anki card and shows a nearby confirmation with the latest-action Undo control. The browser view keeps the local rated marker while switching filters; **Refresh** reads Anki's current state again. The confirmation's Undo is still collection-wide, subject to the caveat above. This flow does not add a Paideia review record or change the scheduling authority.

The feed never writes Anki collection files directly and saves no card body or learner event. It rechecks card existence before actions and asks Anki whether the card can currently be reviewed. Anki search state is a snapshot; the feed does not reproduce Anki's deck study limits, queue order or reviewer hooks. The local API should remain bound to loopback and enabled only for a trusted local profile.

## Verification and limits

At a tested 355-pixel browser viewport, the Study now and focused-browse entry buttons clear the fixed one-hand dock without horizontal page overflow. A physical phone has not been tested.

The Anki cards view now has **Study now with Anki's queue** beside focused browsing of search results. Study now requests the next card and remaining new, learning and review counts from AnkiConnect's native `scheduling.getQueue`; after a confirmed rating it asks Anki for the next card. Undo refreshes the queue. Search and deck filters belong to Browse and do not change Anki's current study selection. Anki's own deck selection and study settings govern the native queue. **Show all Anki cards** returns to collection-wide browsing, including cards not currently in the queue. The feed does not calculate queue order or daily limits itself.

The latest disposable-profile browser run verified keyboard Show answer, a delayed keyboard rating, and Anki's latest-action Undo. A changed test card was rejected without a rating; Refresh cards showed its current suspended state. After a failed rating, keyboard focus now moves to Refresh cards and returns to the same card after refresh if it remains in view. Starting another card clears the previous confirmation. A synthetic browser fixture verified a failed request followed by refresh and a successful rating. No production card was rated during this run.

The 2026-11-28 live check returned 38 approved posts, 396 supported or qualified claims, and 210 concepts, totaling 644 feed items. Browser checks showed all three types in the first loaded set, working claim and concept filters, concept search, and a claim evidence link. Ten focused tests passed with synthetic feed fixtures and the existing synthetic pilot tests. Counts are a live snapshot and may change with upstream decisions.

The Frameworks projection remains read-only. The Anki review path records ratings only through Anki. This feed does not create posts, review claims, synchronize Android devices, or make the Frameworks service available when it is offline.

For the secondary Anki actions, 20 focused feed tests passed with synthetic responses; the running browser showed the new action panel on live cards without submitting a production mutation. A later disposable-profile check reproduced and fixed a delayed learning-card rating conflict through the feed HTTP endpoint. The 26 current focused feed tests pass, the live feed was inspected read-only after server restart, and the original Wilson profile was restored. The browser rating flow itself has not been repeated on a production card after this fix.
