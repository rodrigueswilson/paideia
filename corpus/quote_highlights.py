"""Zotero highlights for the concept quotes (D-069).

Zotero's ``zotero://open-pdf`` link opens a PDF at a page, or at an existing annotation (``?annotation=KEY``); it
has no text-search parameter. So that a link can open at the exact quote, every concept quote that is not rejected
gets a highlight annotation in the Zotero copy of its PDF, coloured by review state: accepted quotes purple,
quotes not yet reviewed grey. Planning and ``verify`` only read Zotero:

- ``plan`` finds each quote on its PDF page in the Zotero copy, using pypdfium2, and writes under the given
  (Git-ignored) folder a plan and three short scripts for Zotero's Run JavaScript window, which read the plan:
  ``trial`` adds three accepted highlights to check first; ``sync`` adds missing highlights, updates the colour,
  tags and comment of highlights whose review state changed, and removes those of quotes since rejected or
  superseded by a changed quote (D-070); ``remove``
  takes all of them away again. A quote that is not found
  exactly once on its page is reported and gets no highlight. The scripts are D-069's channel and now the
  fallback.
- ``sync`` (D-073, ``corpus.highlight_sync``) does what the sync script does through the local API with Paideia's
  standing grant: a dry run unless ``--apply``.
- ``verify`` reads the highlights back through the local API and reports what is there.

Each highlight's key comes from the attachment, page and quote, so planning again gives the same keys and a sync
never makes a second copy. Every highlight carries the tag ``paideia-quote`` and one of ``paideia-accepted`` or
``paideia-candidate``. The scripts change only items with a planned key that carry ``paideia-quote``, and they
create an item only where its key is free.

Run ``plan`` with the Docling environment, which has pypdfium2 (pinned in constraints-docling.txt); ``verify``, the
review screen and the graph page need only the standard library.
"""

from __future__ import annotations

import argparse
from contextlib import closing
from datetime import datetime
from hashlib import sha256
import json
from pathlib import Path
import re
import sqlite3
import tempfile
import time
import unicodedata
from urllib.parse import quote as quote_url
from urllib.request import urlopen

from source_ingest import ligatures

from . import concept_review as R

TAG = "paideia-quote"
STATES = {  # review state -> (tag, Zotero highlight colour, comment wording)
    "accepted": ("paideia-accepted", "#a28ae5", "accepted definition of"),  # Zotero purple
    "candidate": ("paideia-candidate", "#aaaaaa", "candidate definition, not yet reviewed, of"),  # Zotero grey
}
KEY_ALPHABET = "23456789ABCDEFGHIJKLMNPQRSTUVWXYZ"  # Zotero object keys: 8 of these characters
MIN_LETTERS = 12  # a quote, or each part of a quote split across pages, needs this many letters to place
TEXT_LAYER = 50  # fewer letters than this on a page: a scan without a text layer
HEADER_LETTERS = 400  # a quote's continuation may follow at most this many letters of running header on its page
GLYPH_NAMES = re.compile(r"GLYPH<[^>]*>|/(?:lozenge|uni[0-9A-Fa-f]{4}|g\d)\w*")
ZOTERO_TAGGED = "http://127.0.0.1:23119/api/users/0/items?itemType=annotation&tag={tag}&limit=100&start={start}"


def highlight_key(attachment_key: str, page_index: int, quote: str) -> str:
    """The Zotero key of the highlight for one quote on one page of one attachment."""
    digest = sha256(f"paideia-quote-highlight|{attachment_key}|{page_index}|{quote}".encode("utf-8")).digest()
    number = int.from_bytes(digest, "big")
    out = []
    for _ in range(8):
        number, index = divmod(number, len(KEY_ALPHABET))
        out.append(KEY_ALPHABET[index])
    return "".join(out)


# ---- locating a quote on a PDF page ---------------------------------------------------------------------------

def _norm(text: str) -> str:
    """Letters and digits only, compatibility-folded and case-folded: line breaks, hyphenation, ligatures, quote
    marks and spacing differ between Docling's text and the PDF's own text, the words do not. Docling's names for
    glyphs it could not map ("/lozenge4", "GLYPH<12>") are dropped, as the PDF text has no letters for them."""
    text = GLYPH_NAMES.sub("", text)
    return "".join(c for c in unicodedata.normalize("NFKC", text).casefold() if c.isalnum())


def page_chars(page) -> list[tuple[str, tuple[float, float, float, float]]]:
    """``(character, (left, bottom, right, top))`` for every character pdfium reads on a page, in PDF points."""
    import pypdfium2.raw as raw

    textpage = page.get_textpage()
    try:
        out = []
        for i in range(textpage.count_chars()):
            char = chr(raw.FPDFText_GetUnicode(textpage.raw, i) or 32)
            out.append((char, tuple(textpage.get_charbox(i))))
        return out
    finally:
        textpage.close()


def _letters(chars: list[tuple[str, tuple]]) -> tuple[str, list[int]]:
    """The page's folded letters and, for each, the index of the character it came from."""
    letters, owner = [], []
    for i, (char, _) in enumerate(chars):
        for folded in _norm(char):
            letters.append(folded)
            owner.append(i)
    return "".join(letters), owner


def find(pages: list[list[tuple[str, tuple]]], quote: str) -> tuple[list[list[int]], str] | tuple[None, str]:
    """Character indices of the one place where ``quote`` is, per page (the first page, then a continuation).

    ``pages`` is the quote's start page, optionally followed by the next page. Returns (indices per page, "") or
    (None, reason). The whole quote must be on the start page exactly once. Otherwise its longest opening found on
    the start page must be there once, and the rest must open the next page once, after at most a running header.
    """
    target = _norm(quote)
    if len(target) < MIN_LETTERS:
        return None, "quote too short to place"
    first_text, first_owner = _letters(pages[0])
    if len(first_text) < TEXT_LAYER:
        return None, "no text layer on the Zotero PDF page (scanned page)"
    at = first_text.find(target)
    if at >= 0:
        if first_text.find(target, at + 1) >= 0:
            return None, "quote found more than once on the page"
        return [list(range(first_owner[at], first_owner[at + len(target) - 1] + 1))], ""
    if len(pages) > 1:
        next_text, next_owner = _letters(pages[1])
        for cut in range(len(target) - 1, MIN_LETTERS - 1, -1):  # the longest opening the start page holds
            head, tail = target[:cut], target[cut:]
            a = first_text.find(head)
            if a < 0:
                continue
            # the rest opens the next page, after at most a running header; a short rest must be unique there
            b = next_text.find(tail)
            opening = next_text[:HEADER_LETTERS + len(tail)]
            if (first_text.find(head, a + 1) >= 0 or b < 0 or b > HEADER_LETTERS
                    or opening.find(tail, b + 1) >= 0 or (len(tail) >= MIN_LETTERS and next_text.find(tail, b + 1) >= 0)):
                break
            return [list(range(first_owner[a], first_owner[a + cut - 1] + 1)),
                    list(range(next_owner[b], next_owner[b + len(tail) - 1] + 1))], ""
    return None, "quote not found on its page"


def line_rects(chars: list[tuple[str, tuple]], indices: list[int]) -> list[list[float]]:
    """One rectangle per text line covering the chosen characters, in reading order, as Zotero stores them."""
    lines: list[list[float]] = []
    for i in indices:
        char, (left, bottom, right, top) = chars[i]
        if not char.isalnum() or right <= left or top <= bottom:
            continue  # letters and digits set the boxes: punctuation sits low or high, spaces have no useful box
        for line in reversed(lines[-2:]):  # a superscript or a font change can open a second box on the same line
            height = min(top - bottom, line[3] - line[1])
            overlap = min(top, line[3]) - max(bottom, line[1])
            near = left <= line[2] + 3 * height and right >= line[0] - 3 * height  # not the other column
            if overlap > 0.5 * height and near:
                line[:] = [min(line[0], left), min(line[1], bottom), max(line[2], right), max(line[3], top)]
                break
        else:
            lines.append([left, bottom, right, top])
    return [[round(v, 3) for v in line] for line in lines]


def sort_index(page_index: int, offset: int, page_height: float, rect: list[float]) -> str:
    """Zotero's ``annotationSortIndex``: page, character offset and distance from the top, zero-padded."""
    top = max(0, int(page_height - rect[3]))
    return f"{str(page_index)[:5].zfill(5)}|{str(offset)[:6].zfill(6)}|{str(top)[:5].zfill(5)}"


# ---- the plan ---------------------------------------------------------------------------------------------------

def quotes(db) -> list[dict]:
    """One entry per quote of each concept (local and agent copies of one quote are one entry), with its state.

    ``label`` is the label of the concept the quote counts for: a concept merged into another (D-075) gives its
    quotes that concept's label."""
    from .concept_merging import resolve
    res = resolve(db)
    names = dict(db.execute("SELECT concept_id, pref_label FROM concepts").fetchall())
    out = []
    for concept_id, label in db.execute("""SELECT c.concept_id, c.pref_label FROM concepts c
                                           WHERE EXISTS (SELECT 1 FROM concept_definitions d
                                                         WHERE d.concept_id=c.concept_id)
                                           ORDER BY c.concept_id""").fetchall():
        for group in R.grouped_definitions(db, concept_id):
            state = group["status"] if group["status"] in ("accepted", "rejected") else "candidate"
            out.append({**group, "concept_id": concept_id, "label": names.get(res.of(concept_id), label),
                        "state": state})
    return out


def _comment(state: str, labels: list[str]) -> str:
    names = ", ".join(f'"{label}"' for label in sorted(labels))
    return f"Paideia (D-069): {STATES[state][2]} {names}."


def ligature_fixes(db, document_id: str) -> list | None:
    """The ligature repair (D-072) of the document's extraction in use, when it has one."""
    try:
        rows = db.execute("""SELECT e.settings_json FROM extractions e WHERE e.document_id=? AND EXISTS
                             (SELECT 1 FROM units u WHERE u.extraction_id=e.extraction_id)""", (document_id,)).fetchall()
    except sqlite3.OperationalError:  # a minimal store without extraction settings: no repair to find
        return None
    for (settings,) in rows:
        repair = json.loads(settings or "{}").get("ligature_repair")
        if repair:
            return repair["fixes"]
    return None


def plan(db, attachments, open_pdf=None, chars_of=page_chars, held=None) -> dict:
    """Highlights for every quote that is not rejected and can be placed, the keys of rejected ones, and the reasons
    for the rest. A quote shared by several concepts gets one highlight: accepted if any of them accepted it, and
    removed only when every one rejected it.

    ``held`` (``Readback._all()``: the Paideia highlights Zotero holds now) adds the **superseded** ones to the
    removals: a highlight on a PDF of this plan whose key the plan no longer has, because its quote changed, for
    example when a longer quote across a page break took its place (D-070)."""
    if open_pdf is None:
        import pypdfium2
        open_pdf = pypdfium2.PdfDocument
    placed: dict[str, dict] = {}
    states: dict[str, dict[str, set]] = {}  # key -> state -> concept labels
    skipped, documents, chars = [], {}, {}
    scratch = tempfile.TemporaryDirectory(prefix="paideia-highlights-")
    readable: dict[str, str | None] = {}

    def text_layer(path, document_id):
        """The file whose text layer the quotes came from: for a ligature-repaired extraction (D-072), a repaired
        copy of the Zotero PDF, with the same pages and geometry, made again here and checked against the recorded
        fixes; else the Zotero PDF itself. None when the copy does not reproduce the recorded repair."""
        if str(path) not in readable:
            fixes = ligature_fixes(db, document_id)
            readable[str(path)] = str(path)
            if fixes:
                copy = Path(scratch.name) / f"{len(readable)}.pdf"
                try:
                    made = ligatures.repair(path, copy)["fixes"]
                except ValueError:
                    made = None
                readable[str(path)] = str(copy) if made == fixes else None
        return readable[str(path)]

    try:
        for q in quotes(db):
            where = {"concept": q["label"], "state": q["state"], "source": q["source"], "page": q["page"],
                     "quote": q["quote"][:80]}
            found = attachments.pdf(q["source"], q["document_id"], q["page_count"])
            if not found:
                skipped.append({**where, "reason": "no matching Zotero PDF attachment"})
                continue
            if not q["pdf_page"]:
                skipped.append({**where, "reason": "start page unknown"})
                continue
            attachment_key, exact, path = found
            page_index = q["pdf_page"] - 1
            key = highlight_key(attachment_key, page_index, q["quote"])
            states.setdefault(key, {}).setdefault(q["state"], set()).add(q["label"])
            if key in placed:
                placed[key]["definitionIds"] += [m["definition_id"] for m in q["members"]]
                continue
            source_file = text_layer(path, q["document_id"])
            if source_file is None:
                skipped.append({**where, "reason": "the Zotero PDF does not reproduce the recorded ligature repair"})
                continue
            if source_file not in documents:
                documents[source_file] = open_pdf(source_file)
            pdf = documents[source_file]
            if page_index >= len(pdf):
                skipped.append({**where, "reason": "page beyond the Zotero PDF"})
                continue
            pages = []
            for i in (page_index, page_index + 1):
                if i < len(pdf):
                    if (source_file, i) not in chars:
                        chars[(source_file, i)] = chars_of(pdf[i])
                    pages.append(chars[(source_file, i)])
            indices, reason = find(pages, q["quote"])
            if indices is None:
                skipped.append({**where, "reason": reason})
                continue
            rects = line_rects(pages[0], indices[0])
            if not rects:
                skipped.append({**where, "reason": "no character boxes for the quote"})
                continue
            position = {"pageIndex": page_index, "rects": rects}
            if len(indices) > 1 and indices[1]:
                next_rects = line_rects(pages[1], indices[1])
                if next_rects:
                    position["nextPageRects"] = next_rects
            placed[key] = {
                "key": key, "attachmentKey": attachment_key, "itemKey": q["source"], "exactCopy": exact,
                "text": q["quote"], "pageLabel": q["page"] or str(page_index + 1), "position": position,
                "sortIndex": sort_index(page_index, indices[0][0], pdf[page_index].get_size()[1], rects[0]),
                "definitionIds": [m["definition_id"] for m in q["members"]],
            }
    finally:
        for pdf in documents.values():
            pdf.close()
        scratch.cleanup()
    highlights, remove = [], []
    for key, h in placed.items():
        by_state = states[key]
        state = "accepted" if "accepted" in by_state else "candidate" if "candidate" in by_state else None
        if state is None:
            remove.append({"key": key, "attachmentKey": h["attachmentKey"]})  # every concept rejected this quote
            continue
        tag, color, _ = STATES[state]
        highlights.append({**h, "state": state, "concepts": sorted(by_state[state]), "color": color,
                           "tags": [TAG, tag], "comment": _comment(state, sorted(by_state[state]))})
    planned = {h["key"] for h in placed.values()}
    for attachment_key in sorted({h["attachmentKey"] for h in placed.values()}):
        for key in sorted((held or {}).get(attachment_key, {})):
            if key not in planned:
                remove.append({"key": key, "attachmentKey": attachment_key, "reason": "superseded"})
    for r in remove:
        r.setdefault("reason", "rejected")
    highlights.sort(key=lambda h: (h["itemKey"], h["sortIndex"]))
    return {"made_at": R.now(), "decision": "D-069", "tag": TAG, "highlights": highlights,
            "remove": sorted(remove, key=lambda r: r["key"]), "skipped": skipped}


SYNC = """// Paideia D-069: {purpose}
// Plan: {plan_path}
// {count} highlights ({accepted} accepted, {candidate} not yet reviewed); {remove} to remove (rejected or superseded).
// Run it in Zotero: Tools > Developer > Run JavaScript, tick "Run as async function", paste all of this, Run.
// It changes only items with a planned key that carry the tag "{tag}", and creates one only where its key is free.
const TAG = {tag_json};
const plan = JSON.parse(await Zotero.File.getContentsAsync({plan_json}));
const library = Zotero.Libraries.userLibraryID;
let added = 0, updated = 0, same = 0, removed = 0;
const problems = [];
const tagsOf = item => item.getTags().map(t => t.tag).sort().join("|");
for (const h of {select}) {{
  const attachment = Zotero.Items.getByLibraryAndKey(library, h.attachmentKey);
  if (!attachment || !attachment.isPDFAttachment()) {{
    problems.push(h.key + ": no PDF attachment " + h.attachmentKey);
    continue;
  }}
  const json = {{
    key: h.key, type: "highlight", text: h.text, comment: h.comment, color: h.color, pageLabel: h.pageLabel,
    sortIndex: h.sortIndex, position: h.position, tags: h.tags.map(name => ({{ name }}))
  }};
  const existing = Zotero.Items.getByLibraryAndKey(library, h.key);
  if (!existing) {{
    await Zotero.Annotations.saveFromJSON(attachment, json);
    added++;
  }} else if (!(existing.isAnnotation() && existing.parentKey === h.attachmentKey && existing.hasTag(TAG))) {{
    problems.push(h.key + ": key already used by another item; left alone");
  }} else if (existing.annotationColor !== h.color || existing.annotationComment !== h.comment
             || tagsOf(existing) !== h.tags.slice().sort().join("|")) {{
    await Zotero.Annotations.saveFromJSON(attachment, json);
    updated++;
  }} else {{
    same++;
  }}
}}
for (const r of {removals}) {{
  const item = Zotero.Items.getByLibraryAndKey(library, r.key);
  if (item && item.isAnnotation() && item.hasTag(TAG)) {{
    await item.eraseTx();
    removed++;
  }}
}}
return "Added " + added + ", updated " + updated + ", unchanged " + same + ", removed " + removed
  + ", problems " + problems.length + (problems.length ? "\\n" + problems.join("\\n") : "");
"""

REMOVE_ALL = """// Paideia D-069: remove every Paideia quote highlight named in this plan.
// Plan: {plan_path}
// Run it in Zotero: Tools > Developer > Run JavaScript, tick "Run as async function", paste all of this, Run.
// It removes an item only when its key is in the plan, it is an annotation and it carries the tag "{tag}".
const TAG = {tag_json};
const plan = JSON.parse(await Zotero.File.getContentsAsync({plan_json}));
const library = Zotero.Libraries.userLibraryID;
let removed = 0;
for (const key of plan.highlights.concat(plan.remove).map(h => h.key)) {{
  const item = Zotero.Items.getByLibraryAndKey(library, key);
  if (item && item.isAnnotation() && item.hasTag(TAG)) {{
    await item.eraseTx();
    removed++;
  }}
}}
return "Removed " + removed;
"""


def scripts(result: dict, plan_path: Path) -> tuple[str, str, str]:
    """The trial, sync and remove scripts. They read the plan file, so they stay short enough to paste. The trial
    adds the first three accepted highlights only, to check them in the PDF before the whole sync."""
    count = lambda state: sum(h["state"] == state for h in result["highlights"])
    fields = {"plan_path": plan_path, "plan_json": json.dumps(str(plan_path)), "tag": TAG, "tag_json": json.dumps(TAG),
              "count": len(result["highlights"]), "accepted": count("accepted"), "candidate": count("candidate"),
              "remove": len(result["remove"])}
    trial = SYNC.format(**fields, purpose="trial: add the first three accepted highlights of this plan, nothing else.",
                        select='plan.highlights.filter(h => h.state === "accepted").slice(0, 3)', removals="[]")
    sync = SYNC.format(**fields, purpose="bring the Paideia quote highlights in Zotero in line with this plan.",
                       select="plan.highlights", removals="plan.remove")
    return trial, sync, REMOVE_ALL.format(**fields)


# ---- reading highlights back -------------------------------------------------------------------------------------

class Readback:
    """The Paideia highlights in Zotero, per attachment, read through the local API and kept briefly, so that a
    page reload shortly after running the sync script shows the new links.

    One paged query fetches every annotation tagged ``paideia-quote``: the local API's ``/children`` of an
    attachment does not list its annotations.
    """

    def __init__(self, enabled: bool = True, ttl: float = 30.0, get=None):
        self.enabled, self.ttl = enabled, ttl
        self.cache: tuple[float, dict[str, dict[str, dict]]] | None = None
        self._get = get or (lambda url: urlopen(url, timeout=10).read())

    def _all(self) -> dict[str, dict[str, dict]] | None:
        """``{attachment key: {annotation key: data}}``; None when Zotero is unreachable."""
        if self.cache and time.monotonic() - self.cache[0] < self.ttl:
            return self.cache[1]
        found: dict[str, dict[str, dict]] = {}
        try:
            start = 0
            while True:
                page = json.loads(self._get(ZOTERO_TAGGED.format(tag=quote_url(TAG), start=start)))
                for item in page:
                    data = item.get("data", {})
                    if data.get("itemType") == "annotation" and TAG in {t.get("tag") for t in data.get("tags", [])}:
                        found.setdefault(data.get("parentItem"), {})[item.get("key") or data.get("key")] = data
                if len(page) < 100:
                    break
                start += 100
        except (OSError, ValueError):
            return None
        self.cache = (time.monotonic(), found)
        return found

    def annotations(self, attachment_key: str) -> dict[str, dict] | None:
        """``{key: data}`` of the attachment's highlights tagged ``paideia-quote``; None when Zotero is unreachable."""
        if not self.enabled:
            return None
        held = self._all()
        return None if held is None else held.get(attachment_key, {})

    def find(self, attachment_key: str, page_index: int, quote: str) -> str | None:
        """The key of the Paideia highlight of this quote: its planned key, or a highlight on the same page whose text
        holds the quote or is held by it (the graph page may show the other copy of a quote found twice)."""
        held = self.annotations(attachment_key)
        if not held:
            return None
        key = highlight_key(attachment_key, page_index, quote)
        if key in held:
            return key
        target = _norm(quote)
        for other, data in held.items():
            try:
                same_page = json.loads(data.get("annotationPosition") or "{}").get("pageIndex") == page_index
            except ValueError:
                continue
            text = _norm(data.get("annotationText") or "")
            if same_page and text and (target in text or text in target):
                return other
        return None


def open_link(attachment_key: str, pdf_page: int, annotation: str | None = None) -> str:
    """A ``zotero://open-pdf`` link to a page, or to a highlight on it."""
    link = f"zotero://open-pdf/library/items/{attachment_key}?page={pdf_page}"
    return f"{link}&annotation={annotation}" if annotation else link


def verify(result: dict, readback: Readback) -> dict:
    """Which planned highlights Zotero holds with the planned page, text, colour and tags; which removals are done."""
    present, missing, different = [], [], []
    for h in result["highlights"]:
        held = readback.annotations(h["attachmentKey"])
        if held is None:
            raise OSError("Zotero's local API cannot be reached; start Zotero and try again")
        data = held.get(h["key"])
        if data is None:
            missing.append(h["key"])
            continue
        try:
            page_index = json.loads(data.get("annotationPosition") or "{}").get("pageIndex")
        except ValueError:
            page_index = None
        tags = sorted(t.get("tag") for t in data.get("tags", []))
        same = (data.get("annotationType") == "highlight" and page_index == h["position"]["pageIndex"]
                and data.get("annotationText") == h["text"] and data.get("annotationColor") == h["color"]
                and tags == sorted(h["tags"]))
        (present if same else different).append(h["key"])
    still = [r["key"] for r in result["remove"] if r["key"] in (readback.annotations(r["attachmentKey"]) or {})]
    return {"planned": len(result["highlights"]), "present": len(present), "missing": missing,
            "different": different, "to_remove": len(result["remove"]), "not_yet_removed": still}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("plan", help="Plan the quote highlights and write the Zotero scripts")
    p.add_argument("--db", required=True, type=Path, help="Retrieval store with the concept quotes and decisions")
    p.add_argument("--out", required=True, type=Path, help="Git-ignored folder for the plan and scripts")
    v = sub.add_parser("verify", help="Read the planned highlights back from Zotero (read-only)")
    v.add_argument("--plan", required=True, type=Path)
    s = sub.add_parser("sync", help="Bring Zotero in line with a plan through the local API (D-073); a dry run "
                                    "unless --apply")
    s.add_argument("--plan", required=True, type=Path)
    s.add_argument("--apply", action="store_true", help="Write to Zotero; without it, only report what would change")
    mode = s.add_mutually_exclusive_group()
    mode.add_argument("--trial", action="store_true", help="Write only the three trial highlights again")
    mode.add_argument("--remove-all", action="store_true", help="Remove every highlight named in the plan")
    args = parser.parse_args(argv)
    if args.command == "sync":
        return _sync(args)
    if args.command == "plan":
        from .concept_review_server import Attachments

        with closing(sqlite3.connect(f"file:{args.db.as_posix()}?mode=ro", uri=True)) as db:
            db.row_factory = sqlite3.Row
            held = Readback(True)._all()
            if held is None:
                print("Zotero is not reachable: superseded highlights cannot be listed for removal this time.")
            result = plan(db, Attachments(True), held=held)
        args.out.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        paths = {"plan": (args.out / f"highlights-{stamp}.json").resolve(),
                 "trial": (args.out / f"zotero-trial-highlights-{stamp}.js").resolve(),
                 "sync": (args.out / f"zotero-sync-highlights-{stamp}.js").resolve(),
                 "remove": (args.out / f"zotero-remove-highlights-{stamp}.js").resolve()}
        trial, sync, remove = scripts(result, paths["plan"])
        paths["plan"].write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8", newline="\n")
        paths["trial"].write_text(trial, encoding="utf-8", newline="\n")
        paths["sync"].write_text(sync, encoding="utf-8", newline="\n")
        paths["remove"].write_text(remove, encoding="utf-8", newline="\n")
        by_state = {s: sum(h["state"] == s for h in result["highlights"]) for s in STATES}
        why = {r: sum(x["reason"] == r for x in result["remove"]) for r in ("rejected", "superseded")}
        print(f"{len(result['highlights'])} highlights planned {by_state}, {len(result['remove'])} to remove "
              f"{why}, {len(result['skipped'])} quotes skipped")
        reasons: dict[str, int] = {}
        for s in result["skipped"]:
            reasons[s["reason"]] = reasons.get(s["reason"], 0) + 1
        for reason, count in sorted(reasons.items(), key=lambda x: -x[1]):
            print(f"  skipped: {reason}: {count}")
        for name, path in paths.items():
            print(f"{name}: {path}")
    else:
        result = json.loads(args.plan.read_text(encoding="utf-8"))
        print(json.dumps(verify(result, Readback(True, ttl=3600)), indent=1))  # one fetch serves every check


def _sync(args):
    """``sync``: report, or with --apply write, then read back (D-073)."""
    from book_chapters.pipeline import Zotero

    from . import highlight_sync as S

    result = json.loads(args.plan.read_text(encoding="utf-8"))
    client = Zotero()
    client.connect()
    held = Readback(True, ttl=3600)._all()
    if held is None:
        raise SystemExit("Zotero's local API cannot be reached; start Zotero and try again")

    def lookup(key):
        found = client.item(key)
        return found.get("data") if isinstance(found, dict) else None

    mode = "trial" if args.trial else "remove-all" if args.remove_all else "sync"
    if mode == "sync":
        actions = S.compare(result, held, lookup)
        print(("Writing: " if args.apply else "Dry run, nothing written: ") + S.summary(actions))
        for problem in actions["problems"]:
            print("  problem:", problem)
    elif mode == "trial":
        keys = [h["key"] for h in S.trial_highlights(result)]
        print(("Writing" if args.apply else "Dry run, nothing written:") + f" trial highlights {keys}")
    else:
        print(("Writing" if args.apply else "Dry run, nothing written:")
              + f" remove the Paideia highlights named in the plan")
    if not args.apply:
        return
    try:
        client.authorize()  # the D-036 grant: no dialog, or it stops here before any write
    except (OSError, RuntimeError) as error:  # a timeout is an OSError: Zotero showed a dialog nobody answered
        raise SystemExit(f"Zotero did not grant write access ({type(error).__name__}: {error}). Nothing was "
                         "written. If Zotero shows a dialog for \"Paideia reviewed paper additions\", choose "
                         "Always Allow and run this again.") from None
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    record = S.Record(args.plan.parent / f"sync-{stamp}.json", args.plan.resolve(), mode)
    try:
        if mode == "sync":
            done = S.apply(client, actions, record)
        elif mode == "trial":
            done = {"trial": S.trial(client, result, held, lookup, record)}
        else:
            done = {"removed": S.remove_all(client, result, held, record)}
    except Exception as error:
        record.finish(error=str(error)[:500])
        print(f"Stopped: {error}\nRecord: {record.path}")
        raise SystemExit(1)
    readback = Readback(True, ttl=3600)
    check = verify(result, readback)
    if mode == "trial":
        tagged = {k: d for by_key in readback._all().values() for k, d in by_key.items()}
        check["trial"] = {h["key"]: tagged.get(h["key"]) is not None
                          and json.loads(tagged[h["key"]].get("annotationPosition") or "{}") == h["position"]
                          and tagged[h["key"]].get("annotationSortIndex") == h["sortIndex"]
                          and tagged[h["key"]].get("annotationPageLabel") == h["pageLabel"]
                          and tagged[h["key"]].get("annotationComment") == h["comment"]
                          for h in S.trial_highlights(result)}
    record.finish(result=done, readback=check)
    print(json.dumps({"done": done, "readback": check}, indent=1))
    print(f"Record: {record.path}")


if __name__ == "__main__":
    main()
