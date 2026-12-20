# Focused feed GUI and UX audit — 2026-11-28

Scope: the existing-content feed at `127.0.0.1:8794`, inspected read-only in the in-app browser. This is a focused interface audit, not an Android device test or a screen-reader certification. No production card was rated or changed.

## Findings and changes

| Finding | Evidence before change | Improvement | Check after change |
|---|---|---|---|
| Phone page overflow | With a browser viewport override reporting 355 CSS px inside the page, document width was 629 px and a card was 621 px wide. Cards and controls were clipped horizontally. | Removed the mobile grid's min-content expansion, corrected the narrow shell width, constrained the item grid and allowed card headings to wrap. The content-type row scrolls horizontally within its own width. | At 355 CSS px, document width was 341 px and card width 325 px. At 291 CSS px, document width was 277 px and card width 261 px. No element outside the intentional filter scroller extended past the viewport in the 291 px check. |
| Stale Anki results on filter change | The previous card list and count stayed visible while a new Anki query was pending. | Clear the list immediately and show “Searching all Anki cards…” until the new query returns; cancel an in-flight Anki search when leaving that view. | In a synthetic browser fixture with a 1-second search delay, the list showed zero cards and “Searching all Anki cards…” during the request, then three cards after completion. |
| Hard to return to filters | After several screens of cards, filter controls were out of view. | Show a fixed **↑ Filters** button after scrolling and focus the active filter when used. | At scroll position 2628 px the button appeared; activating it returned to scroll position 0 and focused Everything. |
| Primary review action blended with secondary actions | Show answer and Find card in Anki had the same outlined treatment. | Give Show answer a filled green treatment while preserving the outlined secondary action. | Computed primary background was `rgb(20, 90, 72)` in the compact layout; text remained visible in the browser screenshot. |
| Search scope and keyboard focus were easy to miss | The mixed feed did not state that its search covers loaded items. Select controls had no explicit visible-focus rule. | Add the mixed-feed search scope, visible focus for selects, and an accessible name for each Anki card container. | The search scope and named Anki card containers appeared in the browser accessibility tree; focus styling was checked in CSS. |

Existing strengths retained: 44 px visible filter and review buttons at the measured compact viewport, source provenance on cards, separate Anki and Frameworks search values, and the one-hand control gesture. The feed still uses Anki as the sole grader and collection writer.

## Remaining checks

- Test on an actual Android phone and tablet, including thumb reach, software keyboard, orientation changes and touch gestures.
- Perform a full keyboard and screen-reader pass with an assistive technology user or device; the browser accessibility tree alone is insufficient.
- Test search feedback under an interrupted local API response; the deliberately slow response was checked with the synthetic fixture.
- Native suspend/flag/undo transactions still need the disposable Anki profile after its open-editor conflict is resolved.
