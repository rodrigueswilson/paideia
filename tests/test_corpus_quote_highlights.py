"""Zotero highlights for concept quotes (D-069): placing quotes on PDF pages, the plan, the scripts and readback."""

from __future__ import annotations

from contextlib import closing
from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import sqlite3
import sys
from tempfile import TemporaryDirectory
import threading
import unittest

sys.path.insert(0, str(Path(__file__).parent))
from test_corpus_concept_review import QUOTE, TEXT, make_store  # noqa: E402

from corpus import concept_review as R  # noqa: E402
from corpus import concept_review_server as S  # noqa: E402
from corpus import quote_highlights as Q  # noqa: E402

try:
    import pypdfium2
except ImportError:  # the retrieval environment does not have it; the Docling environment does
    pypdfium2 = None


def chars(lines, x0=72.0, top=700.0, size=10.0, width=5.0, gap=14.0):
    """Fake pdfium characters: one box per character, a generated line break with an empty box between lines."""
    out = []
    for n, line in enumerate(lines):
        y = top - n * gap
        for i, char in enumerate(line):
            out.append((char, (x0 + i * width, y - size, x0 + (i + 1) * width, y)))
        out.append(("\n", (0.0, 0.0, 0.0, 0.0)))
    return out


PAGE = chars(["Some opening words on this page.", "Negative transfer is the use of a first-",
              "language pattern where the second", "language differs. More text here."])


class FakePdf:
    def __init__(self, pages):
        self.pages = pages

    def __len__(self):
        return len(self.pages)

    def __getitem__(self, i):
        return FakePage(self.pages[i])

    def close(self):
        pass


class FakePage:
    def __init__(self, chars):
        self.chars = chars

    def get_size(self):
        return (612.0, 792.0)


class FakeAttachments:
    enabled = True
    keys = {"AAAA0001": "ATTACH01", "BBBB0002": "ATTACH02"}

    def pdf(self, item_key, document_id, page_count=None):
        return (self.keys[item_key], True, Path(f"{document_id}.pdf")) if item_key in self.keys else None


class LocateTest(unittest.TestCase):
    def test_keys_are_stable_zotero_keys(self):
        key = Q.highlight_key("ATTACH01", 0, QUOTE)
        self.assertEqual(key, Q.highlight_key("ATTACH01", 0, QUOTE))
        self.assertEqual(len(key), 8)
        self.assertTrue(set(key) <= set(Q.KEY_ALPHABET))
        self.assertNotEqual(key, Q.highlight_key("ATTACH01", 1, QUOTE))

    def test_normalising_ignores_spacing_hyphens_ligatures_and_glyph_names(self):
        self.assertEqual(Q._norm("ﬁrst-\nlanguage “pattern”"), Q._norm("first language pattern"))
        self.assertEqual(Q._norm("a /lozenge4 segment GLYPH<12>x"), "asegmentx")
        self.assertEqual(Q._norm("and/or"), "andor")

    def test_a_quote_across_lines_gets_one_box_per_line(self):
        indices, reason = Q.find([PAGE], QUOTE)  # QUOTE ends one character into "More"
        self.assertEqual(reason, "")
        rects = Q.line_rects(PAGE, indices[0])
        self.assertEqual(len(rects), 3)
        self.assertEqual(rects[0][0], 72.0)  # the quote opens its line
        self.assertEqual(rects[2][2], 72.0 + len(QUOTE.split("second ")[1]) * 5.0)

    def test_a_quote_found_twice_or_not_at_all_is_not_placed(self):
        twice = chars(["Negative transfer is the use of a first-language pattern",
                       "Negative transfer is the use of a first-language pattern"])
        self.assertEqual(Q.find([twice], "Negative transfer is the use of a first-language pattern")[1],
                         "quote found more than once on the page")
        self.assertEqual(Q.find([PAGE], "A sentence that is nowhere on this page at all.")[1],
                         "quote not found on its page")
        self.assertEqual(Q.find([PAGE], "Negative")[1], "quote too short to place")
        self.assertEqual(Q.find([chars(["12"])], QUOTE)[1], "no text layer on the Zotero PDF page (scanned page)")

    def test_a_quote_continues_on_the_next_page_after_its_running_header(self):
        first = chars(["Some opening words on this page and more of them here.", "Negative transfer is the use"])
        second = chars(["28 Crosslinguistic Influence", "of a first-language pattern where the second", "language differs. More."])
        indices, reason = Q.find([first, second], QUOTE)
        self.assertEqual(reason, "")
        self.assertEqual("".join(first[i][0] for i in indices[0]), "Negative transfer is the use")
        self.assertTrue("".join(second[i][0] for i in indices[1]).startswith("of a first"))
        # a short rest must still open the next page once
        indices, reason = Q.find([chars(["Some opening words on this page and more of them here.",
                                          "Negative transfer is the use of a first-language pattern where the "
                                          "second language"]), chars(["28 Header", "differs. More of this."])], QUOTE)
        self.assertEqual(reason, "")

    def test_superscripts_join_their_line_and_columns_stay_apart(self):
        line = chars(["Transfer is common"])
        superscript = [("2", (72 + 18 * 5.0, 694.0, 72 + 19 * 5.0, 702.0))]
        other_column = [(c, (400 + i * 5.0, 690.0, 405 + i * 5.0, 700.0)) for i, c in enumerate("right")]
        page = line + superscript + other_column
        self.assertEqual(len(Q.line_rects(page, list(range(len(line) + 1)))), 1)
        self.assertEqual(len(Q.line_rects(page, list(range(len(page))))), 2)


class PlanTest(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.path = Path(self.tmp.name) / "store.sqlite"
        make_store(self.path)
        self.db = sqlite3.connect(self.path)
        self.db.row_factory = sqlite3.Row
        R.ensure_schema(self.db)

    def tearDown(self):
        self.db.close()
        self.tmp.cleanup()

    def decide(self, concept_id, revision, choice, index=0):
        group = R.grouped_definitions(self.db, concept_id)[index]
        R.review_concept(self.db, concept_id=concept_id, revision=revision, decision=None, reviewer="owner",
                         definitions={m["definition_id"]: (choice, m["revision"]) for m in group["members"]})

    def plan(self):
        return Q.plan(self.db, FakeAttachments(), open_pdf=lambda path: FakePdf([PAGE]), chars_of=lambda p: p.chars)

    def test_every_quote_gets_a_highlight_coloured_by_review_state(self):
        result = self.plan()
        self.assertEqual([(h["attachmentKey"], h["state"], h["color"]) for h in result["highlights"]],
                         [("ATTACH01", "candidate", "#aaaaaa"), ("ATTACH02", "candidate", "#aaaaaa"),
                          ("ATTACH02", "candidate", "#aaaaaa")])
        first = result["highlights"][0]
        self.assertEqual(first["key"], Q.highlight_key("ATTACH01", 0, QUOTE))
        self.assertEqual(first["tags"], ["paideia-quote", "paideia-candidate"])
        self.assertEqual(sorted(first["definitionIds"]), ["d1", "d2"])  # local and agent copies: one highlight
        self.assertEqual(first["pageLabel"], "12")
        self.assertEqual(first["position"]["pageIndex"], 0)
        self.assertEqual(len(first["position"]["rects"]), 3)
        self.assertIn("not yet reviewed", first["comment"])
        self.assertEqual(result["remove"], [])

    def test_highlight_whose_quote_changed_is_removed_as_superseded(self):
        planned = {h["key"] for h in self.plan()["highlights"]}
        held = {"ATTACH01": {k: {} for k in planned} | {"OLDKEY01": {}},  # an earlier, shorter quote on this PDF
                "OTHERPDF": {"OLDKEY02": {}}}  # a PDF this plan has no quote on: left alone
        result = Q.plan(self.db, FakeAttachments(), open_pdf=lambda path: FakePdf([PAGE]), chars_of=lambda p: p.chars,
                        held=held)
        self.assertEqual(result["remove"], [{"key": "OLDKEY01", "attachmentKey": "ATTACH01", "reason": "superseded"}])
        self.assertEqual({h["key"] for h in result["highlights"]}, planned)

    def test_accepted_quotes_turn_purple_and_rejected_ones_are_removed(self):
        self.decide("c1", "rev1", "accept")
        self.decide("c2", "rev2", "reject")
        result = self.plan()
        states = {h["key"]: (h["state"], h["color"], h["tags"][1]) for h in result["highlights"]}
        self.assertEqual(states[Q.highlight_key("ATTACH01", 0, QUOTE)],
                         ("accepted", "#a28ae5", "paideia-accepted"))
        self.assertEqual(result["remove"], [{"key": Q.highlight_key("ATTACH02", 0, TEXT[:40]), "reason": "rejected",
                                             "attachmentKey": "ATTACH02"}])
        self.assertEqual(len(result["highlights"]), 2)

    def test_quotes_without_an_attachment_or_text_are_reported(self):
        attachments = FakeAttachments()
        attachments.keys = {"AAAA0001": "ATTACH01"}
        result = Q.plan(self.db, attachments, open_pdf=lambda path: FakePdf([chars(["9"])]),
                        chars_of=lambda p: p.chars)
        self.assertEqual(sorted(s["reason"] for s in result["skipped"]),
                         ["no matching Zotero PDF attachment", "no matching Zotero PDF attachment",
                          "no text layer on the Zotero PDF page (scanned page)"])

    def test_scripts_read_the_plan_and_touch_only_tagged_items(self):
        trial, sync, remove = Q.scripts(self.plan(), Path(self.tmp.name) / "plan.json")
        self.assertIn('plan.highlights.filter(h => h.state === "accepted").slice(0, 3)', trial)
        self.assertIn("for (const r of []) {", trial)  # the trial removes nothing
        self.assertIn("for (const r of plan.remove) {", sync)
        self.assertIn(json.dumps(str(Path(self.tmp.name) / "plan.json")), sync)
        self.assertIn("existing.hasTag(TAG)", sync)
        self.assertIn("Zotero.Annotations.saveFromJSON", sync)
        self.assertIn('const TAG = "paideia-quote"', remove)
        self.assertIn("item.isAnnotation() && item.hasTag(TAG)", remove)
        self.assertIn("3 highlights (0 accepted, 3 not yet reviewed)", sync)


class ReadbackTest(unittest.TestCase):
    def zotero(self, children):
        return Q.Readback(True, get=lambda url: json.dumps(children).encode())

    def note(self, key, text, page=0, tags=("paideia-quote", "paideia-candidate"), kind="annotation", parent="ATTACH01"):
        return {"key": key, "data": {"key": key, "itemType": kind, "annotationType": "highlight", "parentItem": parent,
                                     "annotationText": text, "annotationColor": "#aaaaaa",
                                     "annotationPosition": json.dumps({"pageIndex": page, "rects": []}),
                                     "tags": [{"tag": t} for t in tags]}}

    def test_find_uses_the_planned_key_or_a_highlight_holding_the_quote(self):
        key = Q.highlight_key("ATTACH01", 0, QUOTE)
        readback = self.zotero([self.note(key, QUOTE), self.note("OWNNOTE1", QUOTE, tags=("mine",)),
                                self.note("OTHERKEY", TEXT[:60], page=3)])
        self.assertEqual(readback.find("ATTACH01", 0, QUOTE), key)
        self.assertIsNone(readback.find("ATTACH01", 1, "A quote nobody highlighted, long enough."))
        self.assertEqual(readback.find("ATTACH01", 3, TEXT[:40]), "OTHERKEY")  # the other copy of a quote
        self.assertNotIn("OWNNOTE1", readback.annotations("ATTACH01"))  # the owner's own highlights are not ours
        self.assertIsNone(Q.Readback(False).find("ATTACH01", 0, QUOTE))
        self.assertEqual(readback.annotations("OTHER001"), {})  # highlights are grouped by their attachment

    def test_one_tagged_query_pages_through_every_highlight(self):
        urls = []
        notes = [self.note(f"K{i:07d}", QUOTE, parent=f"A{i % 2}") for i in range(150)]

        def get(url):
            urls.append(url)
            start = int(url.rsplit("start=", 1)[1])
            return json.dumps(notes[start:start + 100]).encode()

        readback = Q.Readback(True, get=get)
        self.assertEqual(len(readback.annotations("A0")) + len(readback.annotations("A1")), 150)
        self.assertEqual(len(urls), 2)  # cached for the second attachment
        self.assertIn("itemType=annotation&tag=paideia-quote", urls[0])

    def test_unreachable_zotero_gives_page_links(self):
        def down(url):
            raise OSError("refused")

        self.assertIsNone(Q.Readback(True, get=down).find("ATTACH01", 0, QUOTE))
        self.assertEqual(Q.open_link("ATTACH01", 4), "zotero://open-pdf/library/items/ATTACH01?page=4")
        self.assertEqual(Q.open_link("ATTACH01", 4, "ABCD2345"),
                         "zotero://open-pdf/library/items/ATTACH01?page=4&annotation=ABCD2345")

    def test_verify_compares_page_text_colour_and_tags(self):
        plan = {"highlights": [{"key": "KEY00001", "attachmentKey": "ATTACH01", "text": QUOTE, "color": "#aaaaaa",
                                "tags": ["paideia-quote", "paideia-candidate"], "position": {"pageIndex": 0}},
                               {"key": "KEY00002", "attachmentKey": "ATTACH01", "text": QUOTE, "color": "#a28ae5",
                                "tags": ["paideia-quote", "paideia-accepted"], "position": {"pageIndex": 0}},
                               {"key": "KEY00003", "attachmentKey": "ATTACH01", "text": QUOTE, "color": "#aaaaaa",
                                "tags": ["paideia-quote", "paideia-candidate"], "position": {"pageIndex": 0}}],
                "remove": [{"key": "KEY00004", "attachmentKey": "ATTACH01"}]}
        readback = self.zotero([self.note("KEY00001", QUOTE), self.note("KEY00002", QUOTE),
                                self.note("KEY00004", QUOTE)])
        self.assertEqual(Q.verify(plan, readback), {"planned": 3, "present": 1, "missing": ["KEY00003"],
                                                    "different": ["KEY00002"], "to_remove": 1,
                                                    "not_yet_removed": ["KEY00004"]})


class ReviewLinkTest(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.path = Path(self.tmp.name) / "store.sqlite"
        make_store(self.path)
        attachments = S.Attachments(True)
        attachments.pdf = FakeAttachments().pdf

        def offline(url):
            raise OSError("no Zotero in tests")

        attachments._get = offline
        key = Q.highlight_key("ATTACH01", 0, QUOTE)
        held = [{"key": key, "data": {"itemType": "annotation", "tags": [{"tag": "paideia-quote"}],
                                      "parentItem": "ATTACH01", "annotationPosition": json.dumps({"pageIndex": 0})}}]
        readback = Q.Readback(True, get=lambda url: json.dumps(held).encode())
        self.key = key
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), BaseHTTPRequestHandler)
        self.port = self.server.server_port
        self.server.RequestHandlerClass = S.make_handler(self.path, self.port, "owner", attachments, readback)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.tmp.cleanup()

    def test_a_highlighted_quote_links_to_its_highlight_and_others_to_their_page(self):
        conn = HTTPConnection("127.0.0.1", self.port, timeout=10)
        conn.request("GET", "/concept/c1", headers={"Host": f"127.0.0.1:{self.port}"})
        page = conn.getresponse().read().decode()
        conn.close()
        self.assertIn(f"zotero://open-pdf/library/items/ATTACH01?page=1&amp;annotation={self.key}", page)
        self.assertIn("Open in Zotero at this quote", page)
        self.assertIn("zotero://open-pdf/library/items/ATTACH02?page=1", page)
        self.assertIn("Open in Zotero at this page", page)


@unittest.skipIf(pypdfium2 is None, "pypdfium2 is in the Docling environment only")
class RealPdfTest(unittest.TestCase):
    def test_a_quote_is_placed_on_a_real_pdf_page(self):
        lines = ["Some opening words on this page.", "Negative transfer is the use of a first-",
                 "language pattern where the second", "language differs. More text here."]
        stream = "BT /F1 10 Tf 72 700 Td 14 TL " + " ".join(f"({line}) Tj T*" for line in lines) + " ET"
        objects = ["<< /Type /Catalog /Pages 2 0 R >>", "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
                   "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 5 0 R >> >> "
                   "/Contents 4 0 R >>", f"<< /Length {len(stream)} >>\nstream\n{stream}\nendstream",
                   "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
        body, offsets = "%PDF-1.4\n", []
        for n, obj in enumerate(objects, 1):
            offsets.append(len(body))
            body += f"{n} 0 obj\n{obj}\nendobj\n"
        xref = len(body)
        body += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n" + "".join(f"{o:010d} 00000 n \n" for o in offsets)
        body += f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n"
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "page.pdf"
            path.write_bytes(body.encode("latin-1"))
            pdf = pypdfium2.PdfDocument(str(path))
            try:
                page = Q.page_chars(pdf[0])
            finally:
                pdf.close()
        indices, reason = Q.find([page], QUOTE)
        self.assertEqual(reason, "")
        rects = Q.line_rects(page, indices[0])
        self.assertEqual(len(rects), 3)
        self.assertAlmostEqual(rects[0][0], 72, delta=1)  # the quote opens the second line, at the text's left edge
        self.assertTrue(686 - 3 < rects[0][1] < rects[0][3] < 686 + 12)  # on the second line's baseline


if __name__ == "__main__":
    unittest.main()
