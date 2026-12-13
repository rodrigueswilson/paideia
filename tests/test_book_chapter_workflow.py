import hashlib
import json
from pathlib import Path
import tempfile
import unittest

from book_chapters.workflow import bibliography_candidates, chapter_source


class ChapterWorkflowTests(unittest.TestCase):
    def test_reviewable_bibliography_candidate_from_checked_intake(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            pdf = root / "chapter.pdf"
            pdf.write_bytes(b"synthetic chapter identity")
            source_hash = hashlib.sha256(pdf.read_bytes()).hexdigest()
            book_pdf = root / "book.pdf"
            book_pdf.write_bytes(b"synthetic parent identity")
            book = {"approved": True, "zotero_book_key": "BOOK", "source_pdf": str(book_pdf),
                    "source_sha256": hashlib.sha256(book_pdf.read_bytes()).hexdigest(), "chapters": [{
                "include": True, "resolved_item_key": "CHAPTER", "attachment_key": "PDF",
                "start_page": 22, "title": "Synthetic chapter", "printed_pages": "1-5",
                "authors": [{"firstName": "Ada", "lastName": "Scholar"}],
            }]}
            intake = {"approved_local_only": True, "sources": [{
                "zotero_item_key": "CHAPTER", "zotero_attachment_key": "PDF",
                "item_type": "bookSection",
                "original_book_item_key": "BOOK", "original_pdf_start": 22,
                "printed_page_start": 1, "title": "Synthetic chapter", "pages": "1-5",
                "source_pdf": str(pdf), "source_sha256": source_hash, "date": "2009",
                "citation_status": "verified_original_pdf_title_contents_and_mapping",
            }]}
            book_file, intake_file, bibliography = [root / name for name in
                                                   ("book.json", "intake.json", "bibliography.json")]
            book_file.write_text(json.dumps(book))
            intake_file.write_text(json.dumps(intake))
            bibliography.write_text("[]")
            result = bibliography_candidates(book_file, [intake_file], bibliography)
            self.assertEqual(result["review_status"], "pending")
            self.assertEqual(result["entries"][0]["authors"], ["Ada Scholar"])
            self.assertEqual(result["entries"][0]["document_sha256"], source_hash)
            self.assertEqual(bibliography.read_text(), "[]")
            intake["sources"][0]["original_pdf_start"] = 23
            with self.assertRaisesRegex(ValueError, "mapping changed"):
                chapter_source(book, book["chapters"][0], intake)


if __name__ == "__main__":
    unittest.main()
