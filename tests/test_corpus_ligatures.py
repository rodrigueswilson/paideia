"""Ligature glyphs mapped to their last letter only (D-072): the check, the repair and the span migration."""

from __future__ import annotations

import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest

from pypdf import PdfReader

from corpus import concept_review as R
from corpus import concept_verify as V
from corpus import ligature_migration as M
from corpus import page_breaks as P
from corpus import retrieval, store
from corpus.unit_migration import verify
from source_ingest import ligatures as L
from source_ingest import pipeline


def ligature_pdf(path: Path, *, tounicode: bool = True) -> Path:
    """A one-page PDF whose font draws "Th" and "fi" as glyphs ``T_h`` (code 31) and ``f_i`` (code 30), and whose
    map gives them "h" and "i", as in the PDF of the D-072 source."""
    cmap = (b"/CIDInit /ProcSet findresource begin 12 dict begin begincmap /CMapType 2 def\n"
            b"1 begincodespacerange <00> <ff> endcodespacerange\n"
            b"2 beginbfchar <1e> <0069> <1f> <0068> endbfchar\n"
            b"1 beginbfrange <20> <7e> <0020> endbfrange\n"
            b"endcmap CMapName currentdict /CMap defineresource pop end end\n")
    content = b"BT /F1 12 Tf 20 50 Td (\x1fe \x1enal) Tj ET"  # draws "The final"
    objects = [b"<< /Type /Catalog /Pages 2 0 R >>",
               b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
               b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 200 100] /Contents 4 0 R "
               b"/Resources << /Font << /F1 5 0 R >> >> >>",
               b"<< /Length %d >>\nstream\n" % len(content) + content + b"\nendstream",
               b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding 6 0 R"
               + (b" /ToUnicode 7 0 R" if tounicode else b"") + b" >>",
               b"<< /Type /Encoding /BaseEncoding /WinAnsiEncoding /Differences [30 /f_i /T_h] >>",
               b"<< /Length %d >>\nstream\n" % len(cmap) + cmap + b"\nendstream"]
    out, offsets = bytearray(b"%PDF-1.4\n"), []
    for number, body in enumerate(objects, 1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % number + body + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    out += b"".join(b"%010d 00000 n \n" % o for o in offsets)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, xref)
    path.write_bytes(bytes(out))
    return path


class LigatureCheckTest(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.dir = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_wrong_maps_are_found_and_the_repaired_copy_reads_all_letters(self):
        pdf = ligature_pdf(self.dir / "bad.pdf")
        rows = L.scan(pdf)
        self.assertEqual({(r["glyph"], r["mapped"], r["status"]) for r in rows},
                         {("f_i", "i", "wrong"), ("T_h", "h", "wrong")})
        self.assertIn("he inal", PdfReader(str(pdf)).pages[0].extract_text())
        record = L.repair(pdf, self.dir / "fixed.pdf")
        self.assertEqual(record["source_sha256"], L.digest(pdf))
        self.assertEqual([(f["glyph"], f["was"], f["now"]) for f in record["fixes"]],
                         [("f_i", "i", "fi"), ("T_h", "h", "Th")])
        self.assertEqual(L.summary(L.scan(self.dir / "fixed.pdf")), {"ok": 2, "unmapped": 0, "wrong": 0, "other": 0})
        self.assertIn("The final", PdfReader(str(self.dir / "fixed.pdf")).pages[0].extract_text())
        self.assertEqual(L.digest(pdf), record["source_sha256"])  # the original is untouched

    def test_a_glyph_with_no_map_entry_is_left_to_the_glyph_name(self):
        pdf = ligature_pdf(self.dir / "plain.pdf", tounicode=False)
        self.assertEqual(L.summary(L.scan(pdf))["unmapped"], 2)
        with self.assertRaises(ValueError):
            L.repair(pdf, self.dir / "fixed.pdf")

    def test_ingest_reads_a_repaired_copy_and_names_the_repair_in_its_settings(self):
        pdf = ligature_pdf(self.dir / "bad.pdf")
        read, settings = pipeline.ligature_repair(pdf, dict(pipeline.OPTIONS), self.dir)
        self.assertNotEqual(read, pdf)
        self.assertEqual([f["glyph"] for f in settings["ligature_repair"]["fixes"]], ["f_i", "T_h"])
        self.assertNotIn("repaired_sha256", settings["ligature_repair"])  # the extraction ID names only the fixes
        plain = ligature_pdf(self.dir / "plain.pdf", tounicode=False)
        self.assertEqual(pipeline.ligature_repair(plain, dict(pipeline.OPTIONS), self.dir),
                         (plain, dict(pipeline.OPTIONS)))

    def test_insertions_keep_the_lost_letters_with_the_character_after_them(self):
        points = M.insertions("he is diicult", "The is difficult", {"T", "ff"})
        self.assertEqual(points, [(0, 1), (8, 2)])
        self.assertEqual((M._shift(points, 0), M._shift(points, 2)), (0, 3))  # a span on "he" opens before "T"
        self.assertIsNone(M.insertions("he is", "She is", {"T"}))
        self.assertIsNone(M.insertions("the cat", "the dog", {"T"}))


OLD = ["he language that has a more restrictive grammar is the subset.", "It is diicult to learn."]
NEW = ["The language that has a more restrictive grammar is the subset.", "It is difficult to learn."]
FIXES = [{"font": "/F", "code": 30, "glyph": "f_f_i", "was": "i", "now": "ffi"},
         {"font": "/F", "code": 31, "glyph": "T_h", "was": "h", "now": "Th"}]


def add_extraction(db, extraction, texts, settings):
    db.execute("""INSERT INTO extractions (extraction_id, document_id, engine, origin, settings_json,
                  docling_json_sha256, created_at) VALUES (?, 'doc1', 'docling', 'ingest_export', ?, ?, ?)""",
               (extraction, json.dumps(settings), extraction, f"2026-12-2{len(extraction)}"))
    pieces = []
    for i, text in enumerate(texts):
        node_id = f"{extraction}-n{i}"
        db.execute("""INSERT INTO nodes (node_id, extraction_id, docling_ref, ordinal, depth, in_reading_order, kind,
                      label, content_layer, is_furniture, heading_path, text, page_first, page_last, pages_json,
                      boxes_json, detail_json) VALUES (?,?,?,?,1,1,'text','text','body',0,'[]',?,3,3,'[3]','[]','{}')""",
                   (node_id, extraction, f"#/texts/{i}", i, text))
        pieces.append((node_id, text))
    text = "\n".join(t for _, t in pieces)
    db.execute("""INSERT INTO units (unit_id, extraction_id, kind, ordinal, zone, lang, heading_path, text, search_text,
                  node_ids_json, locators_json, token_estimate, has_table)
                  VALUES (?,?,'chunk',0,'body','en','[]',?,?,?,'[]',10,0)""",
               (f"{extraction}-u", extraction, text, text,
                json.dumps([{"node_id": n, "start": 0, "end": len(t)} for n, t in pieces])))
    return text


class LigatureMigrationTest(unittest.TestCase):
    def setUp(self):
        P.clear_cache()
        self.tmp = TemporaryDirectory()
        self.db = store.connect(Path(self.tmp.name) / "s.sqlite")
        self.db.row_factory = sqlite3.Row
        retrieval.ensure_schema(self.db)
        V.ensure_schema(self.db)
        R.ensure_schema(self.db)
        db = self.db
        db.execute("INSERT INTO documents VALUES ('doc1','pdf',1,9,1,'SRC00001','now')")
        db.execute("INSERT INTO source_meta (document_id, zotero_item_key, title, year) VALUES ('doc1','SRC00001','T',2019)")
        self.old = add_extraction(db, "x1", OLD, {})
        self.new = add_extraction(db, "x22", NEW, {"ligature_repair": {"method": "ligature_tounicode/1",
                                                                       "fixes": FIXES}})
        db.execute("""INSERT INTO concepts (concept_id, pref_label, norm_key, origin, status, revision, created_at)
                      VALUES ('c1','subset','subset','agent','candidate','rev1','now')""")
        db.execute("""INSERT INTO concept_definitions VALUES ('d1','c1','rev1','x1-u',0,?,?,'defines','agent',NULL,
                      'candidate','run')""", (len(OLD[0]), OLD[0]))
        at = self.old.index("diicult")
        db.execute("INSERT INTO concept_evidence VALUES ('e1','c1','x1-u',?,?,'diicult','mentions',NULL)",
                   (at, at + len("diicult")))
        db.execute("""INSERT INTO concept_proposals (proposal_id, run_id, unit_id, ordinal, term, term_start, term_end,
                      definition, def_start, def_end, norm_key, status, reason)
                      VALUES ('p1','run','x1-u',0,'diicult',?,?,?,?,?,'diicult','aligned',NULL)""",
                   (at, at + 7, OLD[1], self.old.index(OLD[1]), len(self.old)))
        db.commit()

    def tearDown(self):
        self.db.close()
        self.tmp.cleanup()

    def _move(self):
        db = self.db
        db.isolation_level = None
        db.execute("BEGIN IMMEDIATE")
        db.execute("PRAGMA defer_foreign_keys=ON")
        try:
            report = M.move(db, "SRC00001")
        except M.MigrationRefused:
            db.execute("ROLLBACK")
            raise
        db.execute("COMMIT")
        P.clear_cache()
        return report

    def test_spans_move_to_the_repaired_text_with_the_letters_restored(self):
        report = self._move()
        db = self.db
        self.assertEqual((report["definitions"]["moved"], report["evidence"]["moved"], report["proposals"]["moved"]),
                         (1, 1, 1))
        self.assertEqual(report["inserted_letters"], ["T", "ff"])
        d = db.execute("SELECT unit_id, char_start, char_end, quote FROM concept_definitions").fetchone()
        self.assertEqual(tuple(d), ("x22-u", 0, len(NEW[0]), NEW[0]))
        e = db.execute("SELECT unit_id, char_start, char_end, quote FROM concept_evidence").fetchone()
        self.assertEqual(e["quote"], "difficult")
        self.assertEqual(self.new[e["char_start"]:e["char_end"]], "difficult")
        p = db.execute("SELECT term, norm_key, definition, def_start, def_end FROM concept_proposals").fetchone()
        self.assertEqual((p["term"], p["norm_key"], p["definition"]), ("difficult", "difficult", NEW[1]))
        self.assertEqual(self.new[p["def_start"]:p["def_end"]], NEW[1])
        self.assertEqual(db.execute("SELECT COUNT(*) FROM units WHERE extraction_id='x1'").fetchone()[0], 0)
        self.assertEqual(db.execute("SELECT COUNT(*) FROM nodes WHERE extraction_id='x1'").fetchone()[0], 2)
        result = verify(db)
        self.assertEqual((result["mismatched"], result["foreign_key_violations"]),
                         ({"definitions": 0, "evidence": 0, "proposals": 0}, 0))

    def test_a_table_row_moves_to_the_new_row_with_its_text_and_the_repair_is_found_for_highlights(self):
        from corpus import quote_highlights as Q

        db = self.db
        rows = {"x1": "Theme | diicult | he book", "x22": "Theme | difficult | The book"}
        with db:
            for extraction, text in rows.items():
                db.execute("""INSERT INTO units (unit_id, extraction_id, kind, ordinal, zone, lang, heading_path, text,
                              search_text, node_ids_json, locators_json, token_estimate, has_table)
                              VALUES (?,?,'table_row',1,'body','en','[]',?,?,'[]','[]',5,1)""",
                           (f"{extraction}-t", extraction, text, text))
            at = rows["x1"].index("he book")
            db.execute("INSERT INTO concept_evidence VALUES ('e2','c1','x1-t',?,?,'he book','mentions',NULL)",
                       (at, at + 7))
        self.assertEqual(Q.ligature_fixes(db, "doc1"), FIXES)
        report = self._move()
        self.assertEqual(report["evidence"]["moved"], 2)
        e = db.execute("SELECT unit_id, char_start, char_end, quote FROM concept_evidence WHERE evidence_id='e2'").fetchone()
        self.assertEqual((e["unit_id"], e["quote"], rows["x22"][e["char_start"]:e["char_end"]]),
                         ("x22-t", "The book", "The book"))
        self.assertEqual(Q.ligature_fixes(db, "doc1"), FIXES)

    def test_a_decision_on_a_corrected_quote_is_reported_and_never_rewritten(self):
        db = self.db
        with db:
            R.decide(db, kind="concept_definition", target_id="d1", revision=R.current_revision(
                db, "concept_definition", "d1"), decision="accept", reviewer="owner", at="2026-12-20T00:00:00+00:00")
        report = self._move()
        self.assertEqual([x["status"] for x in report["decisions"]], ["no longer matches: shows as candidate again"])
        self.assertEqual(db.execute("SELECT COUNT(*) FROM decisions").fetchone()[0], 1)

    def test_text_that_differs_by_more_than_the_repair_moves_nothing(self):
        db = self.db
        with db:
            db.execute("UPDATE nodes SET text='It is hard to learn.' WHERE node_id='x22-n1'")
            db.execute("UPDATE units SET text=replace(text, 'difficult', 'hard'), "
                       "node_ids_json=replace(node_ids_json, '\"end\": 25', '\"end\": 20') WHERE unit_id='x22-u'")
        with self.assertRaises(M.MigrationRefused) as caught:
            self._move()
        self.assertEqual(caught.exception.report["nodes"]["unpaired"][0]["node_id"], "x1-n1")
        self.assertEqual(db.execute("SELECT unit_id, quote FROM concept_definitions").fetchone()[:], ("x1-u", OLD[0]))
        self.assertEqual(db.execute("SELECT COUNT(*) FROM units WHERE extraction_id='x1'").fetchone()[0], 1)


if __name__ == "__main__":
    unittest.main()
