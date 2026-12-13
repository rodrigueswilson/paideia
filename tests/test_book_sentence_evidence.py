import json
import unittest

from book_chapters.sentence_evidence import build_choices, parse_choices

KINDS = {"definition", "reported_finding"}


class SentenceEvidenceTest(unittest.TestCase):
    def test_citations_stay_with_sentences_and_unoffered_ids_are_rejected(self):
        choices = build_choices([
            ("paragraph", 7, "Gray et al. (2022) found gains after a week. "
             "King and Gold (2023) found little change (see Lee, 2024)."),
        ])
        self.assertEqual(choices["S1"]["citations"], {"S1.1": "Gray et al. (2022)"})
        self.assertEqual(list(choices["S2"]["citations"].values()), ["see Lee, 2024", "King and Gold (2023)"])
        source = {"zotero_item_key": "chapter", "source_sha256": "hash",
                  "original_pdf_start": 112, "printed_page_start": 95}
        entry = {"kind": "reported_finding", "claim": "Gains appeared after a week.",
                 "evidence": ["S1"], "citations": ["S1.1"]}
        valid, rejected = parse_choices(json.dumps([entry, entry | {"citations": ["S2.1"]}]),
                                        choices, source, "extraction", "Topic", KINDS)
        self.assertEqual(valid[0]["attribution"], ["Gray et al. (2022)"])
        self.assertEqual(valid[0]["sources"][0]["book_pdf_page"], 118)
        self.assertEqual(rejected[0]["reason"], "citation_outside_chosen_sentences")

    def test_multiple_selected_sentences_preserve_all_evidence(self):
        choices = build_choices([("a", 7, "A term is introduced."), ("b", 7, "It is later defined.")])
        source = {"zotero_item_key": "chapter", "source_sha256": "hash",
                  "original_pdf_start": 112, "printed_page_start": 95}
        entry = {"kind": "definition", "claim": "A proposed definition.", "evidence": ["S1", "S2"], "citations": []}
        fenced = "```json\n" + json.dumps([entry]) + "\n```"
        valid, rejected = parse_choices(fenced, choices, source, "extraction", "Topic", KINDS)
        self.assertFalse(rejected)
        self.assertEqual([row["element"] for row in valid[0]["sources"]], ["a", "b"])
        self.assertEqual(valid[0]["attribution_check"], "uncited_requires_review")
