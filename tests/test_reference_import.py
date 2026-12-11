"""Offline checks for review-gated Zotero Web API reference imports."""

import json
import tempfile
import unittest
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from source_ingest.reference_import import ZoteroWeb, apply, is_duplicate, plan, validate


class FakeWeb:
    server_id = "web:fixture"

    def __init__(self, items=None):
        self.items = {k: {"key": k, "version": 1, "data": d} for k, d in (items or {}).items()}
        self.writes = 0

    def connect(self):
        pass

    def request(self, path):
        q = parse_qs(urlsplit(path).query).get("q", [""])[0].casefold()
        return 200, [i for i in self.items.values() if q in json.dumps(i["data"]).casefold()], {}

    def item(self, key):
        return self.items.get(key)

    def create(self, records):
        self.writes += 1
        assert all(r.get("version") == 0 for r in records), "new keyed items need version 0"
        for r in records:
            r = dict(r)
            self.items[r.pop("key")] = {"version": 2, "data": r, "key": "?"}


ARTICLE = {"itemType": "journalArticle", "title": "Linguistic interdependence", "date": "1979",
           "DOI": "10.3102/00346543049002222",
           "creators": [{"firstName": "Jim", "lastName": "Cummins", "creatorType": "author"}]}
BOOK = {"itemType": "book", "title": "The foundations of dual language instruction", "date": "2013",
        "edition": "6", "ISBN": "9780132685160",
        "creators": [{"firstName": "Judith", "lastName": "Lessow-Hurley", "creatorType": "author"}]}


class ReferenceImportTests(unittest.TestCase):
    def manifest(self, client, records):
        folder = Path(tempfile.mkdtemp())
        path = folder / "m.json"
        path.write_text(json.dumps(plan(records, client)), encoding="utf-8")
        return path

    def test_requires_identifier_and_rejects_book_doi_field(self):
        with self.assertRaises(ValueError):
            validate({**ARTICLE, "DOI": ""})
        with self.assertRaises(ValueError):
            validate({**BOOK, "DOI": "10.1/x"})
        validate({**BOOK, "ISBN": "", "extra": "DOI: 10.4324/x"})

    def test_oclc_identifier_for_books_and_chapters(self):
        chapter = {"itemType": "bookSection", "title": "Culture and language as factors in learning and education",
                   "date": "1974", "bookTitle": "Cultural factors in learning and education",
                   "extra": "OCLC: 2966647",
                   "creators": [{"firstName": "Wallace E.", "lastName": "Lambert", "creatorType": "author"}]}
        validate(chapter)
        for bad in ({**chapter, "extra": "OCLC: ocm2966647"}, {**ARTICLE, "DOI": "", "extra": "OCLC: 2966647"},
                    {**chapter, "extra": ""}):
            with self.assertRaises(ValueError):
                validate(bad)
        sibling = {**chapter, "title": "Another chapter in the same volume"}
        self.assertFalse(is_duplicate(sibling, chapter))  # shared volume OCLC is not a duplicate chapter
        self.assertTrue(is_duplicate({**chapter, "extra": ""}, chapter))  # same title and type
        volume = {"itemType": "book", "title": "Cultural factors", "date": "1974", "extra": "OCLC: 2966647",
                  "creators": [{"lastName": "Aboud", "creatorType": "editor"}]}
        self.assertTrue(is_duplicate({**volume, "title": "Other title"}, volume))
        client = FakeWeb()
        path = self.manifest(client, [chapter])
        data = json.loads(path.read_text(encoding="utf-8"))
        data["approved"] = True
        path.write_text(json.dumps(data), encoding="utf-8")
        self.assertEqual(apply(path, client, commit=True)[0]["status"], "created_verified")

    def test_case_citation_and_official_report_url(self):
        case = {"itemType": "case", "caseName": "Lau v. Nichols", "dateDecided": "1974-01-21",
                "court": "Supreme Court of the United States", "reporter": "U.S.",
                "reporterVolume": "414", "firstPage": "563"}
        validate(case)
        for bad in ({**case, "firstPage": ""}, {**case, "title": "Lau v. Nichols"}):
            with self.assertRaises(ValueError):
                validate(bad)
        self.assertTrue(is_duplicate({**case, "caseName": "Lau et al. v. Nichols et al.", "reporter": "U. S."}, case))
        self.assertFalse(is_duplicate({**case, "caseName": "Other v. Board", "firstPage": "1"}, case))
        report = {"itemType": "report", "title": "Federal Indian boarding school initiative investigative report",
                  "date": "2022-05", "institution": "U.S. Department of the Interior",
                  "url": "https://www.bia.gov/sites/default/files/report.pdf",
                  "creators": [{"firstName": "Bryan", "lastName": "Newland", "creatorType": "author"}]}
        validate(report)
        for bad in ({**report, "url": "https://example.org/report.pdf"}, {**report, "url": "http://www.bia.gov/r.pdf"},
                    {**report, "institution": ""}, {**report, "itemType": "book"}):
            with self.assertRaises(ValueError):
                validate(bad)
        self.assertTrue(is_duplicate({**report, "title": "Other title", "url": "https://WWW.BIA.GOV/sites/default/files/report.pdf/"}, report))
        client = FakeWeb()
        path = self.manifest(client, [case, report])
        data = json.loads(path.read_text(encoding="utf-8"))
        data["approved"] = True
        path.write_text(json.dumps(data), encoding="utf-8")
        self.assertEqual([r["status"] for r in apply(path, client, commit=True)], ["created_verified"] * 2)

    def test_organisation_author_uses_single_field_name(self):
        record = {"itemType": "book", "title": "Report", "date": "1997", "ISBN": "0-642-26954-8",
                  "creators": [{"name": "Human Rights and Equal Opportunity Commission", "creatorType": "author"}]}
        validate(record)
        mixed = dict(record, creators=[{"name": "Commission", "lastName": "X", "creatorType": "author"}])
        with self.assertRaises(ValueError):
            validate(mixed)

    def test_edition_aware_duplicates(self):
        sixth = {"itemType": "book", "title": "The Foundations of Dual Language Instruction",
                 "edition": "6th ed", "ISBN": "978-0-13-292968-4"}
        fifth = {**sixth, "edition": "5th ed", "ISBN": "978-0-205-59327-9"}
        self.assertTrue(is_duplicate(sixth, BOOK))       # same title, same edition number
        self.assertFalse(is_duplicate(fifth, BOOK))      # different edition is not a duplicate
        self.assertTrue(is_duplicate({"itemType": "book", "title": "Other", "ISBN": "9780132685160"}, BOOK))
        self.assertTrue(is_duplicate({"itemType": "journalArticle", "title": "x",
                                      "DOI": "https://doi.org/10.3102/00346543049002222"}, ARTICLE))

    def test_approval_gate_readback_and_idempotency(self):
        client = FakeWeb()
        path = self.manifest(client, [ARTICLE])
        self.assertEqual(apply(path, client)[0]["status"], "will_create")
        with self.assertRaises(ValueError):
            apply(path, client, commit=True)
        self.assertEqual(client.writes, 0)
        data = json.loads(path.read_text(encoding="utf-8"))
        data["approved"] = True
        path.write_text(json.dumps(data), encoding="utf-8")
        self.assertEqual(apply(path, client, commit=True)[0]["status"], "created_verified")
        self.assertEqual(apply(path, client, commit=True)[0]["status"], "already_written")
        self.assertEqual(client.writes, 1)

    def test_existing_record_is_skipped_and_changed_record_blocked(self):
        client = FakeWeb({"AAAA2222": {"itemType": "book", "title": BOOK["title"], "edition": "6th ed",
                                       "ISBN": "978-0-13-292968-4"}})
        path = self.manifest(client, [BOOK])
        data = json.loads(path.read_text(encoding="utf-8"))
        self.assertIsNone(data["entries"][0]["planned_key"])
        data["approved"] = True
        path.write_text(json.dumps(data), encoding="utf-8")
        self.assertEqual(apply(path, client, commit=True)[0]["status"], "duplicate_skipped")
        data["entries"][0]["record"]["title"] = "Changed"
        path.write_text(json.dumps(data), encoding="utf-8")
        with self.assertRaises(ValueError):
            apply(path, client, commit=True)
        self.assertEqual(client.writes, 0)

    def test_client_requires_key_and_hides_it(self):
        with self.assertRaises(ValueError):
            ZoteroWeb("")
        self.assertNotIn("secret-key", repr(ZoteroWeb("secret-key")))


if __name__ == "__main__":
    unittest.main()
