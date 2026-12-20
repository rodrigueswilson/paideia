# Anki card rendering and review integration

Status: 2026-11-28 implementation assessment for D-051.

Anki's [reviewer implementation](https://github.com/ankitects/anki/blob/main/qt/aqt/reviewer.py) renders the question and answer through the card template engine, reviewer hooks and webview, then asks the native scheduler to build and record an answer. The [template renderer](https://github.com/ankitects/anki/blob/main/rslib/src/notetype/render.rs) is part of Anki's AGPL-licensed source. This repository copies none of that code.

The installed [AnkiConnect v1 API](https://github.com/FooSoft/anki-connect/blob/master/API_V1.md) already exposes `cards.render`, `scheduling.predict`, `scheduling.answer`, reviewer methods and media reads. AnkiConnect's legacy v6 endpoint remains in use for the existing card list and browser action. The embedded review path asks Anki to render the card, extracts text for this local feed, presents Anki's offered rating labels, and submits the chosen rating and elapsed time to Anki's scheduler with a state token. The feed keeps only a short-lived, one-use token; Anki owns the review history and due state.

The selected `Culture and Immigration::Frameworks` snapshot consisted of text cards with style, line-break and answer-separator tags and no image, audio or video tags among the 12 initially displayed cards. That supported the original text presentation check. It did not establish parity for other decks or template types. The feed still does not execute card template JavaScript, reproduce typed-answer comparison, apply reviewer add-on hooks, or expose bury, suspend, flag, undo and other secondary actions. Anki's own browser remains available from each card. Exact reviewer parity would need an Anki-owned reviewer surface or reviewer API flow tied to the active Anki card.

The synthetic review experiment used a separate `Paideia API Test 2026-11-28` Anki profile. A Basic note was rated `good` through the feed. Anki's `reviews.list` then reported one learning review with `elapsedMs=2300`. The active profile was switched back to `Wilson`; no production card was graded during testing. The test profile remains available for repeatable experiments.

## Current reviewer timing correction

The feed previously listed due/new cards in collection-search order. Its first card could differ from the card open in Anki's reviewer, so comparing their rating intervals appeared inconsistent. The feed now places the active card from `reviewer.get` first, regardless of deck. For that card, reveal uses `reviewer.showAnswer` and the reviewer-retained choices and state token; grading uses `reviewer.answer` and waits for `operations.get` to confirm completion. Other reviewable cards use `cards.render`, `scheduling.predict` and `scheduling.answer`, with per-card intervals. This follows the [AnkiConnect v1 guidance](https://github.com/FooSoft/anki-connect/blob/master/API_V1.md) to use reviewer methods for the active GUI card.

D-052 removes the selected-deck and due/new listing boundary. The first feed page places the active GUI reviewer card first regardless of deck, then collection-wide `cards.search` cursor pages expose all remaining cards. Card listing remains a snapshot. A card that is neither the GUI reviewer card nor currently due/new can reveal its rendered answer, but does not receive a scheduling token or rating buttons. This preserves Anki's authority over when a card can be reviewed.

On the live Wilson profile, the active card “What is deficit thinking in education?” showed `<1m`, `<6m`, `<10m`, and `3d` in both Anki and the corrected feed. The earlier `<10m`, `1.2mo`, `6.8mo`, and `1.2y` belonged to another card. No Wilson card was graded to verify this correction.

## Constrained media display

D-053 uses AnkiConnect's read-only `cards.render` and `media.get` to display common structural tags and referenced local images, audio and video. The feed strips scripts, style tags, event handlers, external media URLs and active elements. Its same-origin media endpoint re-renders the named card and verifies that the requested basename appears on a card face before returning bytes; responses are size- and MIME-limited. SVG receives a sandboxed content policy. No card or media body is saved to the repository or a new database.

The live active profile contained four cards with image tags and none with audio or video tags. The browser loaded the PNG and SVG images on an image-occlusion front. The answer path retains an answer-specific mask image and suppresses the repeated base image. Synthetic fixtures cover media sanitization and authorization, including audio markup; live audio and video playback remain unverified. Arbitrary card CSS, JavaScript, type-answer behavior, reviewer add-on hooks and full Anki visual parity remain unsupported.
