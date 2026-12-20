# Anki cards in the mixed feed — proposal

Status: proposal for owner and lead review, 2026-11-28. This document does not change D-012, D-013 or D-014 and does not authorize a production Anki connection.

## User experience

The feed is a single ordered stream of two item types: `post` and `anki_card`. A post keeps its existing source, claim and lesson actions. An Anki item shows its deck, question face, due context, and an Anki label. It appears between posts at a configurable cadence (for example, after two posts), with due review cards ahead of new cards. A skipped card returns to Anki's due pool; skipping is not a grade. Refresh or return from Anki updates the card's due status before it appears again. A feed filter can show All, Posts or Anki cards.

The initial production interaction should open the card in Anki for answer reveal and rating, then refresh the feed. A later embedded interaction may use Anki's question, answer and rating flow, but every grade must be submitted to Anki's scheduler and written by Anki. Paideia must never also grade it. This later mode needs a separate approved scope and a disposable-profile experiment under D-012.

## Data ownership

| Data | Authority | Paideia persistence |
| --- | --- | --- |
| Note fields, card template, deck, tags, media and rendered faces | Anki collection and media store | No duplicate card body; fetch on demand. A short-lived display cache is rebuildable and cleared on disconnect. |
| Due state, queue, interval, rating and review history | Anki scheduler and collection | No Paideia grade or independent schedule. A transient due snapshot is used only to build the feed. |
| Post text, claim/source links and lesson events | Paideia | Existing Paideia records. |
| Feed ordering, dismissal and UI state | Paideia | Item references and presentation events only; no Anki grade. |
| Cross-system link | Both | Paideia stores profile-scoped Anki card ID and, when needed, note/deck IDs. Revalidate every ID because cards can be deleted, regenerated or moved. |

If Paideia creates a new study item intended to be an Anki card, it should create a note through an approved Anki operation, capture the returned Anki IDs, and thereafter treat the Anki collection as the owner. A Paideia draft or post is distinct from the Anki note. Creation, duplicate handling and provenance mapping require their own decision and tests.

## Feed planner

1. Request eligible Anki cards and their current due state through a version-checked, local adapter while Anki is the collection owner. Do not open or write `collection.anki2` directly from the feed service.
2. Build an ordered list of existing Paideia post references and Anki card references. Apply a bounded insertion cadence without changing Anki's due dates or deck limits. Preserve Anki's queue order among the chosen Anki cards. Explain each insertion as “Due in Anki” or “New in Anki.”
3. Fetch and render only the visible card. Card HTML, templates and media require a reviewed sandbox and media resolver; do not execute arbitrary template scripts in Paideia's origin.
4. Before opening or grading, revalidate that the card still exists and is eligible. If Anki is unavailable, show posts and an unobtrusive reconnect state. Do not serve a stale card as due.
5. After a review in Anki, request fresh due state and remove or reposition the card as Anki directs. Make retry, undo and sync behavior explicit; never synthesize a successful grade from a network timeout.

Illustrative ordering: `post → post → due Anki card → post → post → due Anki card`. This is a presentation rule, not a scheduler rule. A card that Anki has not made available is not forced into the feed to satisfy cadence.

## Required evidence before integration

- Pick and version-lock a maintained Anki adapter. Compare an Anki desktop add-on/local API with AnkiConnect's current maintained source; verify exact API, license, maintenance and security properties before adoption. The old GitHub AnkiConnect repository is archived and points to SourceHut.
- Use only a disposable Anki profile with synthetic cards to test mapping, due selection, question/answer rendering, media, deck limits, rating through Anki, undo, restart, duplicate requests, sync conflicts and removal/regeneration of IDs. Check Windows and Android paths separately.
- Decide which permissions the local adapter has and whether in-feed grading is permitted. D-012 currently bars Paideia grading an Anki-owned card; D-013 bars real learner data in the technical pilot; D-014 does not include an Anki integration.
- Establish a learner-data and backup/restore policy before touching the existing collection. Update requirement traceability and the decision log only after owner approval.

## Sources

- Anki Manual, [Managing Files](https://docs.ankiweb.net/files.html): collection and media locations; warning about modification while Anki is open.
- Anki Manual, [Syncing](https://docs.ankiweb.net/syncing.html): same-card reviews on different devices and last-answer scheduling state.
- Anki source, [`qt/aqt/reviewer.py`](https://github.com/ankitects/anki/blob/d089d4a338e0f71da7b7897dd5edf6c95b810eeb/qt/aqt/reviewer.py): question/answer state and rating through the scheduler.
- AnkiConnect [archived GitHub repository](https://github.com/FooSoft/anki-connect), which redirects maintainers to SourceHut.
