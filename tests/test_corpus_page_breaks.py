"""Quotes across a page break or a page join (D-070) and owner quotes, on a synthetic store."""

from __future__ import annotations

import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest

from corpus import concept_agent as A
from corpus import concept_review as R
from corpus import concept_verify as V
from corpus import owner_quotes as O
from corpus import page_breaks as P
from corpus import retrieval, store

HEADER = "ISSN: 1980-0614"
# Page 4 ends at "differ from"; page 5 opens with its running header, then the paragraph goes on.
BODY = [("Comprehensibility is defined as the perceived difficulty in understanding an utterance, and accentedness "
         "as how much a speaker's foreign accent is perceived to differ from", 4, "text"),
        (HEADER, 5, "text"),  # Docling read this running header as body text
        ('the variety "commonly spoken in the community" (MUNRO, DERWING, 1995, p. 385). Both dimensions matter.',
         5, "text")]
FULL = ("Comprehensibility is defined as the perceived difficulty in understanding an utterance, and accentedness as "
        "how much a speaker’s foreign accent is perceived to differ from the variety “commonly spoken in the "
        "community” (MUNRO, DERWING, 1995, p.  385).")  # the owner's copy: curly quotes, a double space
SHORT = "Comprehensibility is defined as the perceived difficulty in understanding an utterance"


def node(db, node_id, ordinal, text, page, label="text", extraction="x1"):
    db.execute("""INSERT INTO nodes (node_id, extraction_id, docling_ref, ordinal, depth, in_reading_order, kind, label,
                  content_layer, is_furniture, heading_path, text, page_first, page_last, pages_json, boxes_json,
                  detail_json) VALUES (?,?,?,?,1,1,'text',?,?,?,'[]',?,?,?,?,'[]','{}')""",
               (node_id, extraction, f"#/texts/{ordinal}", ordinal, label,
                "furniture" if label.startswith("page_") else "body", int(label.startswith("page_")), text, page, page,
                json.dumps([page])))


def unit(db, unit_id, pieces, ordinal=0, extraction="x1"):
    text = "\n".join(t for _, t in pieces)
    db.execute("""INSERT INTO units (unit_id, extraction_id, kind, ordinal, zone, lang, heading_path, text, search_text,
                  node_ids_json, locators_json, token_estimate, has_table)
                  VALUES (?,?,'chunk',?,'body','en','[]',?,?,?,'[]',10,0)""",
               (unit_id, extraction, ordinal, text, text,
                json.dumps([{"node_id": n, "start": 0, "end": len(t)} for n, t in pieces])))
    return text


class PageBreakTest(unittest.TestCase):
    def setUp(self):
        P.clear_cache()
        self.tmp = TemporaryDirectory()
        self.db = store.connect(Path(self.tmp.name) / "s.sqlite")
        self.db.row_factory = sqlite3.Row
        retrieval.ensure_schema(self.db)
        V.ensure_schema(self.db)
        db = self.db
        db.execute("INSERT INTO documents VALUES ('doc1','pdf',1,9,NULL,NULL,'now')")
        db.execute("""INSERT INTO extractions (extraction_id, document_id, engine, origin, settings_json,
                      docling_json_sha256, created_at) VALUES ('x1','doc1','docling','converted','{}','h','now')""")
        db.execute("INSERT INTO source_meta (document_id, zotero_item_key, title, year) VALUES ('doc1','SRC00001','T',2021)")
        pieces = []
        for i, (text, page, label) in enumerate(BODY):
            node(db, f"n{i}", i, text, page, label)
            pieces.append((f"n{i}", text))
        for page in (2, 3, 6):  # the header recurs on other pages, so code can tell it is a running header
            node(db, f"h{page}", 10 + page, HEADER, page)
        self.text = unit(db, "u1", pieces)
        db.execute("""INSERT INTO concepts (concept_id, pref_label, norm_key, origin, status, revision, created_at)
                      VALUES ('c1','comprehensibility','comprehensibility','extracted','candidate','rev1','now'),
                             ('c2','accentedness','accentedness','agent','candidate','rev2','now')""")
        start = self.text.index(SHORT)
        db.execute("""INSERT INTO concept_definitions VALUES ('d1','c1','rev1','u1',?,?,?,'defines','agent',NULL,
                      'candidate','run')""", (start, start + len(SHORT), SHORT))
        db.commit()

    def tearDown(self):
        self.db.close()
        self.tmp.cleanup()

    def test_a_running_header_at_a_page_change_is_a_break_and_mid_page_text_is_not(self):
        cuts = P.breaks(self.db, "u1")
        self.assertEqual([(c["skipped"], c["joiner"]) for c in cuts], [([HEADER], " ")])
        self.assertEqual(self.text[cuts[0]["start"]:cuts[0]["end"]], "\n" + HEADER + "\n")
        # the same header text in the middle of a page is body, never skipped
        self.db.execute("UPDATE nodes SET page_first=5, page_last=5 WHERE node_id='n0'")
        self.assertEqual(P.breaks(self.db, "u1"), [])

    def test_header_that_does_not_recur_is_not_skipped_unless_docling_marked_it(self):
        self.db.execute("DELETE FROM nodes WHERE node_id LIKE 'h%'")
        self.assertEqual(P.breaks(self.db, "u1"), [])
        self.db.execute("UPDATE nodes SET label='page_header', content_layer='furniture', is_furniture=1 WHERE node_id='n1'")
        self.assertEqual(len(P.breaks(self.db, "u1")), 1)

    def test_quote_across_the_break_is_stored_as_the_reader_sees_it(self):
        start, end, quote, skipped = P.locate(self.db, "u1", FULL)
        self.assertEqual(skipped, [HEADER])
        self.assertNotIn(HEADER, quote)
        self.assertIn("differ from the variety", quote)
        self.assertTrue(quote.startswith("Comprehensibility") and quote.endswith("p. 385)."))
        self.assertIn(HEADER, self.text[start:end])  # the offsets still span the unit text, break included
        self.assertEqual(P.stored_quote(self.db, "u1", start, end), (quote, [HEADER]))
        # a quote that does not reach the break is the plain locator's business
        self.assertIsNone(P.locate(self.db, "u1", SHORT))

    def test_word_broken_by_a_hyphen_at_the_page_end_is_joined(self):
        db = self.db
        node(db, "m0", 20, "Learners show transfer from the first lan-", 7)
        node(db, "m1", 21, HEADER, 8)
        node(db, "m2", 22, "guage in their writing.", 8)
        unit(db, "u2", [("m0", "Learners show transfer from the first lan-"), ("m1", HEADER),
                        ("m2", "guage in their writing.")], ordinal=1)
        found = P.locate(db, "u2", "transfer from the first language in their writing")
        self.assertEqual(found[2], "transfer from the first language in their writing")

    def test_owner_quote_is_checked_stored_from_the_source_and_grouped_with_the_short_one(self):
        stored = O.add(self.db, "comprehensibility", "SRC00001", FULL)
        self.assertEqual(stored["skipped"], [HEADER])
        row = self.db.execute("SELECT * FROM concept_definitions WHERE origin='owner'").fetchone()
        self.assertEqual((row["status"], row["concept_id"], row["strength"]), ("candidate", "c1", "defines"))
        self.assertIn("speaker's foreign accent", row["quote"])  # the source's apostrophe, not the owner's copy
        self.assertIn('"commonly spoken', row["quote"])
        groups = R.grouped_definitions(self.db, "c1")
        self.assertEqual(len(groups), 1)  # the short quote sits inside the full one: one entry, the full quote shown
        self.assertEqual((groups[0]["quote"], sorted(groups[0]["found_by"]), groups[0]["skipped"]),
                         (row["quote"], ["agent", "owner"], [HEADER]))
        # adding it again changes nothing
        self.assertEqual(O.add(self.db, "comprehensibility", "SRC00001", FULL)["run"], "skipped")
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM concept_definitions").fetchone()[0], 2)

    def test_owner_quote_must_align_and_name_the_concept(self):
        with self.assertRaisesRegex(O.QuoteError, "not in the text"):
            O.add(self.db, "comprehensibility", "SRC00001", "Comprehensibility is the ease of understanding speech.")
        with self.assertRaisesRegex(O.QuoteError, "nor an alias"):
            O.add(self.db, "accentedness", "SRC00001", "the perceived difficulty in understanding an utterance")
        with self.assertRaisesRegex(O.QuoteError, "0 concepts"):
            O.add(self.db, "intelligibility", "SRC00001", FULL)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM concept_definitions WHERE origin='owner'").fetchone()[0], 0)

    def test_agent_import_accepts_a_quote_across_the_break_and_keeps_owner_quotes(self):
        quote = P.locate(self.db, "u1", FULL)[2]
        entry = {"label": "accentedness", "aliases": [], "unit_id": "u1", "char_start": 0, "char_end": 10,
                 "quote": "and accentedness as how much a speaker's foreign accent is perceived to differ from the "
                          'variety "commonly spoken in the community"', "strength": "defines", "note": "",
                 "source": "SRC00001", "batch": "t"}
        checked, reason = A.recheck(self.db, entry, A.PARAMS)
        self.assertIsNone(reason)
        self.assertIn("differ from the variety", checked["quote"])
        self.assertIn(checked["quote"], quote)
        O.add(self.db, "accentedness", "SRC00001", FULL)
        A.import_entries(self.db, [entry])  # the agent stage clears and rewrites its own rows only
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM concept_definitions WHERE origin='owner'").fetchone()[0], 1)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM concepts WHERE concept_id='c2'").fetchone()[0], 1)

    def test_old_store_gains_the_owner_origin(self):
        db = sqlite3.connect(":memory:")
        db.executescript(V.SCHEMA.replace("'agent','owner'", "'agent'"))
        db.execute("INSERT INTO concept_definitions VALUES ('d','c','r','u',0,1,'q','defines','agent',NULL,'candidate','x')")
        V.widen_check(db, "concept_definitions", "origin IN ('local','search','agent')",
                      "origin IN ('local','search','agent','owner')")
        db.execute("INSERT INTO concept_definitions VALUES ('e','c','r','u',0,1,'q','defines','owner',NULL,'candidate','x')")
        self.assertEqual(db.execute("SELECT COUNT(*) FROM concept_definitions").fetchone()[0], 2)


START = "Another group of words that are similar to their L1 equivalents are false cognates,"
REST = ("otherwise called interlingual homographs. In contrast to cognates, these words are only formally similar, "
        "but their L1 and L2 meanings differ.")
KEYWORDS = "Vocabulary acquisition; cognates; false cognates; orthographic similarity"
NOTES = ["CONTACT A. Author a.author@example.edu", "This is an Open Access article distributed under the terms of "
         "the Creative Commons Attribution License.", "KEYWORDS"]


def boxed(db, node_id, ordinal, text, spans, label="text"):
    """A node with Docling's per-page character spans: ``spans`` is ``[(page, start, end)]``."""
    node(db, node_id, ordinal, text, spans[0][0], label)
    db.execute("UPDATE nodes SET page_last=?, pages_json=?, boxes_json=? WHERE node_id=?",
               (spans[-1][0], json.dumps(sorted({p for p, _, _ in spans})),
                json.dumps([{"page": p, "bbox": {}, "charspan": [a, b]} for p, a, b in spans]), node_id))


class PageJoinTest(unittest.TestCase):
    """A first page: the sentence ends page 3, its footnotes and keyword box follow, and it goes on at page 4."""

    def setUp(self):
        P.clear_cache()
        self.tmp = TemporaryDirectory()
        self.db = store.connect(Path(self.tmp.name) / "s.sqlite")
        self.db.row_factory = sqlite3.Row
        retrieval.ensure_schema(self.db)
        V.ensure_schema(self.db)
        db = self.db
        db.execute("INSERT INTO documents VALUES ('doc1','pdf',1,9,NULL,NULL,'now')")
        db.execute("""INSERT INTO extractions (extraction_id, document_id, engine, origin, settings_json,
                      docling_json_sha256, created_at) VALUES ('x1','doc1','docling','converted','{}','h','now')""")
        db.execute("INSERT INTO source_meta (document_id, zotero_item_key, title, year) VALUES ('doc1','SRC00001','T',2017)")
        first = "One of the most salient similarities are cognates. " + START
        boxed(db, "a", 1, first, [(3, 0, len(first))])
        for i, text in enumerate(NOTES):
            boxed(db, f"f{i}", 2 + i, text, [(3, 0, len(text))], "section_header" if text == "KEYWORDS" else "text")
        fused = KEYWORDS + " " + REST  # Docling fused the keyword box with the page 4 continuation
        boxed(db, "k", 9, fused, [(3, 0, len(KEYWORDS)), (4, len(KEYWORDS) + 1, len(fused))])
        unit(db, "u1", [("a", first)], ordinal=0)
        unit(db, "u2", [(f"f{i}", t) for i, t in enumerate(NOTES[:2])], ordinal=1)
        unit(db, "u3", [("f2", NOTES[2]), ("k", fused)], ordinal=2)
        db.execute("""INSERT INTO concepts (concept_id, pref_label, norm_key, origin, status, revision, created_at)
                      VALUES ('c1','false cognates','false cognates','agent','candidate','rev1','now')""")
        text3 = db.execute("SELECT text FROM units WHERE unit_id='u3'").fetchone()[0]
        at = text3.index(REST)
        db.execute("""INSERT INTO concept_definitions VALUES ('d1','c1','rev1','u3',?,?,?,'defines','agent',NULL,
                      'candidate','run')""", (at, at + len(REST), REST))
        db.commit()

    def tearDown(self):
        self.db.close()
        self.tmp.cleanup()

    def test_join_skips_the_first_page_notes_and_keyword_box_across_units(self):
        found = [j for j in P.joins(self.db, "x1") if j["from_unit"] == "u1"]
        self.assertEqual(len(found), 1)
        self.assertEqual((found[0]["to_unit"], found[0]["page"], found[0]["joiner"]), ("u3", 3, " "))
        self.assertEqual(found[0]["skipped"], NOTES + [KEYWORDS])
        [match] = P.across(self.db, "x1", START + " " + REST)
        self.assertEqual((match["unit_id"], match["end_unit_id"], match["quote"]), ("u1", "u3", START + " " + REST))

    def test_no_join_when_the_sentence_ended_or_the_next_page_opens_a_new_one(self):
        self.db.execute("UPDATE nodes SET text=replace(text, 'cognates,', 'cognates.') WHERE node_id='a'")
        P.clear_cache()
        self.assertEqual([j for j in P.joins(self.db, "x1") if j["from_unit"] == "u1"], [])
        self.db.execute("UPDATE nodes SET text=replace(text, 'cognates.', 'cognates,') WHERE node_id='a'")
        self.db.execute("UPDATE nodes SET text=replace(text, 'otherwise', 'Otherwise') WHERE node_id='k'")
        P.clear_cache()
        self.assertEqual([j for j in P.joins(self.db, "x1") if j["from_unit"] == "u1"], [])

    def test_owner_quote_across_units_is_stored_with_its_end_and_grouped_with_the_agent_quote(self):
        stored = O.add(self.db, "false cognates", "SRC00001", START + " " + REST)
        self.assertEqual((stored["unit_id"], stored["end_unit_id"]), ("u1", "u3"))
        self.assertEqual(stored["skipped"], NOTES + [KEYWORDS])
        row = self.db.execute("SELECT * FROM concept_definitions WHERE origin='owner'").fetchone()
        u1 = self.db.execute("SELECT text FROM units WHERE unit_id='u1'").fetchone()[0]
        self.assertEqual(u1[row["char_start"]:row["char_end"]], START)  # the stored span is the first part
        end = P.definition_end(self.db, row["definition_id"])
        self.assertEqual(end[0], "u3")
        self.assertEqual(P.span_quote(self.db, "u1", row["char_start"], row["char_end"], end),
                         (START + " " + REST, NOTES + [KEYWORDS]))
        [group] = R.grouped_definitions(self.db, "c1")  # the agent's shorter quote sits inside it
        self.assertEqual((group["quote"], sorted(group["found_by"]), group["skipped"]),
                         (START + " " + REST, ["agent", "owner"], NOTES + [KEYWORDS]))
        owner = next(m for m in group["members"] if m["origin"] == "owner")
        self.assertEqual(owner["revision"], R.current_revision(self.db, "concept_definition", owner["definition_id"]))
        self.assertEqual(O.add(self.db, "false cognates", "SRC00001", START + " " + REST)["run"], "skipped")

    def test_join_inside_one_unit_skips_a_caption(self):
        db = self.db
        first, caption, rest = "Transfer appears when learners", "Figure 2. Mean scores by group", "rely on the L1."
        boxed(db, "g0", 30, first, [(7, 0, len(first))])
        boxed(db, "g1", 31, caption, [(7, 0, len(caption))], "caption")
        boxed(db, "g2", 32, rest, [(8, 0, len(rest))])
        text = unit(db, "u9", [("g0", first), ("g1", caption), ("g2", rest)], ordinal=9)
        P.clear_cache()
        [match] = P.across(db, "x1", "Transfer appears when learners rely on the L1.")
        self.assertIsNone(match["end_unit_id"])
        self.assertEqual(P.span_quote(db, "u9", match["char_start"], match["char_end"]),
                         ("Transfer appears when learners rely on the L1.", [caption]))
        self.assertIn(caption, text[match["char_start"]:match["char_end"]])

    def test_quote_that_keeps_the_text_of_a_join_inside_one_unit_reads_as_stored(self):
        db = self.db
        first, caption, rest = "Transfer appears when learners", "Figure 2. Mean scores by group", "rely on the L1."
        boxed(db, "g0", 30, first, [(7, 0, len(first))])
        boxed(db, "g1", 31, caption, [(7, 0, len(caption))], "caption")
        boxed(db, "g2", 32, rest, [(8, 0, len(rest))])
        text = unit(db, "u9", [("g0", first), ("g1", caption), ("g2", rest)], ordinal=9)
        P.clear_cache()
        start, end = text.index(first), text.index(rest) + len(rest)
        plain = text[start:end]  # a quote stored as the plain slice, caption included
        self.assertIn(caption, plain)
        self.assertEqual(P.span_quote(db, "u9", start, end, quote=plain), (plain, []))
        joined = "Transfer appears when learners rely on the L1."
        self.assertEqual(P.span_quote(db, "u9", start, end, quote=joined), (joined, [caption]))


if __name__ == "__main__":
    unittest.main()
