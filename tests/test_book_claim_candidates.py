import json
import unittest

from book_chapters.claim_candidates import read_candidates, sections_from_rows


class ClaimCandidatesTest(unittest.TestCase):
    def test_keeps_section_continuation_and_rejects_misattributed_evidence(self):
        sections = sections_from_rows([
            ("heading", 7, "section_header", "Vocabulary"),
            ("left", 7, "text", "The first page discusses a different population."),
            ("header", 8, "page_header", "Running header"),
            ("right", 8, "text", "The study enrolled\nchildren aged four to six."),
            ("next", 8, "section_header", "Other topic"),
        ])
        entry = {"block": 2, "kind": "reported_finding", "claim": "The study enrolled children aged four to six.",
                 "quote": "The study enrolled children aged four to six.", "attribution": "A reported study"}
        source = {"zotero_item_key": "chapter", "source_sha256": "hash",
                  "original_pdf_start": 112, "printed_page_start": 95}
        pending, rejected = read_candidates(json.dumps([entry, entry | {"block": 1}]),
                                            sections[0]["blocks"], source, "extraction", "Vocabulary")
        self.assertEqual(len(pending), 1)
        self.assertEqual((pending[0]["element"], pending[0]["book_pdf_page"], pending[0]["printed_page"]),
                         ("right", 119, 102))
        self.assertEqual(pending[0]["status"], "pending_original_page_review")
        self.assertEqual([row["reason"] for row in rejected], ["no_exact_extraction_span"])

    def test_does_not_silently_accept_truncated_model_output(self):
        self.assertEqual(read_candidates('[{"block": 1', [], {}, "extraction", "Vocabulary"),
                         ([], [{"reason": "invalid_json"}]))

    def test_selected_block_uses_source_text_for_the_evidence(self):
        entry = {"block": 1, "kind": "definition", "claim": "A model paraphrase.", "attribution": "The chapter"}
        source = {"zotero_item_key": "chapter", "source_sha256": "hash",
                  "original_pdf_start": 112, "printed_page_start": 95}
        pending, rejected = read_candidates(
            json.dumps([entry]), [("span", 7, "This text came from the extraction.")],
            source, "extraction", "Vocabulary", use_block_evidence=True)
        self.assertFalse(rejected)
        self.assertEqual((pending[0]["quote"], pending[0]["evidence_kind"]),
                         ("This text came from the extraction.", "selected_docling_block"))

    def test_focused_mode_requires_attribution_in_the_selected_block(self):
        entry = {"block": 1, "kind": "reported_finding", "claim": "Results varied across the studies."}
        source = {"zotero_item_key": "chapter", "source_sha256": "hash",
                  "original_pdf_start": 112, "printed_page_start": 95}
        blocks = [("first", 7, "Authors found mixed results (Gray, 2022; King, 2023)."),
                  ("second", 7, "A separate finding was attributed to Gold, 2024.")]
        entries = [entry | {"attribution": attribution} for attribution in
                   ("Gray, 2022 | King, 2023", "Gold, 2024", "U.S. Department of Education", "chapter")]
        pending, rejected = read_candidates(json.dumps(entries), blocks, source, "extraction", "Vocabulary",
                                            use_block_evidence=True, check_attribution=True)
        self.assertEqual([row["attribution_check"] for row in pending],
                         ["citation_text_found_in_selected_block", "chapter_attribution_requires_review"])
        self.assertEqual([row["reason"] for row in rejected],
                         ["citation_text_missing_from_selected_block"] * 2)
