"""Page of a quote inside a unit: the page where the quote starts, not the unit's last page (synthetic store)."""

from __future__ import annotations

import json
import sqlite3
import unittest

from corpus import quote_pages as Q

FIRST = "Transfer is the influence of one language on another. It shows up"
SECOND = " in errors and in avoidance across the board."
NODE = FIRST + SECOND


class QuotePagesTest(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.db.row_factory = sqlite3.Row
        self.db.executescript("""
            CREATE TABLE extractions (extraction_id TEXT PRIMARY KEY, document_id TEXT);
            CREATE TABLE units (unit_id TEXT PRIMARY KEY, extraction_id TEXT, text TEXT, node_ids_json TEXT,
                                locators_json TEXT);
            CREATE TABLE nodes (node_id TEXT PRIMARY KEY, text TEXT, pages_json TEXT, boxes_json TEXT);
            CREATE TABLE pages (document_id TEXT, local_page INTEGER, printed_page_label TEXT, reviewed_folio TEXT,
                                pdf_text TEXT);
            INSERT INTO extractions VALUES ('x', 'd');
        """)
        self.db.executemany("INSERT INTO pages VALUES ('d', ?, ?, NULL, ?)",
                            [(8, "8", "Header. " + FIRST), (9, "9", SECOND + " Then more text.")])
        locators = json.dumps([{"page": 8, "charspan": None}, {"page": 9, "charspan": None}])
        self.db.execute("INSERT INTO units VALUES ('u', 'x', ?, ?, ?)",
                        (NODE, json.dumps([{"node_id": "n", "start": 0, "end": len(NODE)}]), locators))

    def node(self, spans):
        self.db.execute("INSERT INTO nodes VALUES ('n', ?, '[8, 9]', ?)",
                        (NODE, json.dumps([{"page": p, "charspan": s} for p, s in spans])))

    def test_quote_on_the_first_page_of_a_two_page_unit_gets_that_page(self):
        self.node([(8, [0, len(FIRST)]), (9, [len(FIRST), len(NODE)])])
        self.assertEqual(Q.page_label(self.db, "u", 0), "8")
        self.assertEqual(Q.page_label(self.db, "u", NODE.index("errors")), "9")

    def test_overrun_charspans_fall_back_to_the_pages_own_text(self):
        self.node([(8, [0, len(FIRST) + 900]), (9, [len(FIRST) + 901, len(NODE) + 1000])])
        self.assertEqual(Q.page_label(self.db, "u", NODE.index("Transfer")), "8")

    def test_no_evidence_gives_the_range_not_a_guess(self):
        self.db.execute("UPDATE units SET node_ids_json='[]'")
        self.db.execute("UPDATE pages SET pdf_text=''")
        self.assertEqual(Q.page_label(self.db, "u", 0), "8–9")

    def test_unknown_unit(self):
        self.assertIsNone(Q.page_label(self.db, "missing", 0))


if __name__ == "__main__":
    unittest.main()
