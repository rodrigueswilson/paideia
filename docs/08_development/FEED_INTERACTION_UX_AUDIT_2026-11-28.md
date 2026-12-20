# Feed interaction UX audit — 2026-11-28

Scope: a new focused audit of the running existing-content feed and a disposable three-card browser fixture. The live collection was inspected read-only; no production card was rated or changed. This audit follows the phone layout audit in `FEED_GUI_UX_AUDIT_2026-11-28.md`.

| Finding | Evidence | Change | Verification |
|---|---|---|---|
| Rating failure had no nearby recovery | The grade handler disabled rating buttons and wrote the error only to the status above the card. A failed or interrupted submit has an uncertain outcome, so sending it again immediately is unsafe. | Show an alert on the affected card and offer **Refresh cards** to read Anki's state before another rating. Keep the rating buttons disabled until that refresh. | A synthetic grade interruption produced disabled rating controls, an alert beside the answer and a local refresh action. Activating it removed the stale error and restored Show answer from a fresh feed response. |
| Failed full-collection search had no retry control | A synthetic Anki search interruption left an error at the top and no results; changing a filter or refreshing was the only way to retry. | Add **Retry Anki search**, shown only after a failed request. | The synthetic search failed once, the retry button appeared, and activating it loaded all three synthetic cards and removed the retry button. |
| One-hand dock occupied phone space in views without Anki actions | The dock was present on Posts, Claims and Concepts even though those views have no Anki review buttons. | Hide it in those three views, while retaining it in Everything and Anki cards. | The Posts view removed the dock from the accessibility tree and computed its display as `none`. |

The rating-failure path preserves Anki's ownership of review state. The browser does not assume whether an interrupted grade was accepted. Search retry uses the existing Anki query, deck and state selection.

Checks: the updated live feed loaded current Frameworks and Anki cards in the browser without an Anki action; `python -m pytest tests/test_feed.py -q` passed 20 tests; JavaScript syntax, fixture compilation and `git diff --check` passed. The repository virtual environment did not contain pytest, so the test suite ran with the available system Python.

Remaining checks: real phone gestures and assistive-technology testing; an end-to-end native secondary-action transaction in the disposable Anki profile after its editor conflict is resolved. The fixture covers a server-side error response, not every network disconnect timing.
