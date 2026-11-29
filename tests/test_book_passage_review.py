import copy
import unittest

from book_chapters import passage_review as review


def group():
    return {
        "id": "1.1/1", "heading": "Learning",
        "segments": [
            {"number": 3, "book_pdf_page": 25, "printed_page": 8,
             "excerpt": "Jones (2015) tested six-year-olds. One group heard twenty words."},
            {"number": 4, "book_pdf_page": 26, "printed_page": 9,
             "excerpt": "The children heard twenty words in the first session (Smith, 2017)."},
        ],
    }


class ScriptedModel:
    def __init__(self, drafts=(), choices=()):
        self.drafts = iter(drafts)
        self.choices = iter(choices)
        self.requests = []

    def draft(self, prompt, payload):
        self.requests.append((prompt, copy.deepcopy(payload)))
        return next(self.drafts), True

    def choose(self, prompt, payload, letters):
        self.requests.append((prompt, copy.deepcopy(payload)))
        answer = next(self.choices)
        if answer not in letters:
            raise AssertionError("The model may only return an offered decision")
        return answer


class PassageReviewTests(unittest.TestCase):
    def test_failed_draft_retries_and_materializes_only_offered_id(self):
        model = ScriptedModel(drafts=["[broken]", "Children heard twenty words in the first session."],
                              choices=["C"])
        attempts = []
        result = review.run_group(model, group(), None, lambda row: attempts.append(copy.deepcopy(row)))
        self.assertEqual([row["status"] for row in attempts], ["malformed_output", "drafted"])
        self.assertEqual(result["draft"]["passage_id"], 4)
        self.assertEqual(result["offered_ids"], [3, 4])
        self.assertNotIn("attribution", result["draft"])

    def test_no_claim_and_no_support_are_distinct_terminal_outcomes(self):
        for raw, choices, expected in (
            ("NONE", [], "no_claim"),
            ("The task measured improvement at age three.", ["A"], "missing_evidence"),
        ):
            with self.subTest(expected=expected):
                model = ScriptedModel(drafts=[raw], choices=choices)
                result = review.run_group(model, group(), None, lambda _: None)
                self.assertEqual(result["status"], expected)
                self.assertEqual(len(result["attempts"]), 1)
                self.assertEqual(review.run_group(model, group(), result, lambda _: None), result)

    def test_attribution_uses_fixed_wording_and_retains_citation_page(self):
        row = group()
        model = ScriptedModel(drafts=["Children heard twenty words in the first session."], choices=["C"])
        result = review.run_group(model, row, None, lambda _: None)
        audit_model = ScriptedModel(choices=["C", "A"])
        audit = review.evaluate_draft(audit_model, row, result)
        self.assertEqual(audit_model.requests[0][1]["claim"], result["draft"]["claim"])
        self.assertEqual(audit["attribution"]["references"], ["Smith, 2017"])
        self.assertEqual(audit["attribution"]["book_pdf_page"], 26)
        self.assertEqual(audit["status"], "pending_original_page_review")
        self.assertEqual(audit["draft_sha256"], result["draft_sha256"])
        result["draft"]["claim"] += " This changes the wording."
        with self.assertRaisesRegex(ValueError, "frozen draft changed"):
            review.evaluate_draft(audit_model, row, result)

    def test_context_preserves_pages_and_duplicate_passages_are_not_offered_twice(self):
        row = group()
        row["segments"].append({**row["segments"][0], "number": 5})
        menu = review.passage_menu(row)
        self.assertEqual(list(menu), [3, 4])
        context = review.context_for(menu, 4)
        self.assertEqual([passage["book_pdf_page"] for passage in context], [25, 26])
        citations = review.citation_menu(context, 4)
        self.assertEqual([item["references"] for item in citations], [["Smith, 2017"], ["Jones (2015)"]])

    def test_resume_keeps_prior_failed_attempt_and_only_runs_retry(self):
        previous = {"status": "malformed_output", "attempts": [
            {"raw": "bad", "status": "malformed_output", "stopped": True}]}
        model = ScriptedModel(drafts=["Children heard twenty words in the first session."], choices=["C"])
        result = review.run_group(model, group(), previous, lambda _: None)
        self.assertEqual(model.requests[0][0], review.RETRY)
        self.assertEqual(len(result["attempts"]), 2)
        self.assertEqual(previous["attempts"][0]["raw"], "bad")

    def test_worksheet_groups_original_context_by_page_and_escapes_source(self):
        from book_chapters.passage_review_view import render

        row = group()
        row["segments"][0]["excerpt"] += " <script> untrusted passage"
        model = ScriptedModel(drafts=["Children heard twenty words in the first session."], choices=["C"])
        result = review.run_group(model, row, None, lambda _: None)
        result["verification"] = review.evaluate_draft(ScriptedModel(choices=["C", "A"]), row, result)
        markup = render([row], {row["id"]: result})
        self.assertIn("Printed page 8", markup)
        self.assertIn("Printed page 9", markup)
        self.assertIn("Smith, 2017", markup)
        self.assertIn("&lt;script&gt; untrusted passage", markup)
        self.assertNotIn("<script>", markup)

class EvidenceFirstTests(unittest.TestCase):
    def test_source_choice_precedes_draft_and_passes_literal_cues(self):
        from book_chapters import qualified_passages as qualified

        row = group()
        row["segments"][1]["excerpt"] = (
            "Only the live group learned words, whereas the comparison group showed no change "
            "(Smith, 2017)."
        )
        model = ScriptedModel(
            drafts=["[bad]", "Only the live group learned words; the comparison showed no change."],
            choices=["B"],
        )
        checkpoints = []
        result = qualified.run_group(model, row, None, lambda r: checkpoints.append(copy.deepcopy(r)))
        self.assertEqual(model.requests[0][0], qualified.SELECT_EVIDENCE)
        self.assertEqual(model.requests[1][1]["selected_original"], row["segments"][1]["excerpt"])
        self.assertIn("only the live group", result["qualifier_cues"][0].lower())
        self.assertEqual([r["status"] for r in checkpoints], ["malformed_output", "drafted"])
        self.assertEqual(result["draft_sha256"], review.digest_value(result["draft"]))

    def test_reference_choices_keep_full_author_lists_bundles_and_adjacent_sentences(self):
        from book_chapters.qualified_passages import reference_options

        row = group()
        row["segments"][0]["excerpt"] = (
            "Two groups completed the task (Jones, 2011). "
            "Similar patterns were found in Dixon (2011) and Dixon, Zhao, Quiroz, et al. (2012). "
            "Only the comparison group showed no change."
        )
        options = reference_options(row["segments"], 3)
        bundle, = [o for o in options if o["references"] ==
                   ["Dixon (2011)", "Dixon, Zhao, Quiroz, et al. (2012)"]]
        self.assertEqual(bundle["book_pdf_page"], 25)
        self.assertIn("Only the comparison group showed no change.", bundle["nearby_sentences"])
        self.assertTrue(all(ref in option["sentence"] for option in options for ref in option["references"]))

    def test_topic_ranking_brings_relevant_late_passage_into_the_menu(self):
        from book_chapters.qualified_passages import ranked_choices

        passages = [
            "Children learned to take turns in everyday talk.",
            "Recognition of categories varies with age.",
            "A phone interruption changed toddler word learning.",
        ]
        ranked = ranked_choices("Word learning with a parental phone interruption", passages, str)
        self.assertEqual(ranked[0], passages[2])
        self.assertEqual(ranked[1:], passages[:2])

class QualifierExtractionTests(unittest.TestCase):
    def test_accepts_only_source_spans_and_preserves_exact_offsets(self):
        from book_chapters.qualifier_extraction import parse_spans

        original = "Six-year-olds learned, but there was no convincing evidence of retention."
        result = parse_spans('["six-year-olds", "no convincing evidence", "clear long-term benefit"]', original)
        self.assertEqual(result["status"], "partial")
        self.assertEqual([s["text"] for s in result["spans"]], ["Six-year-olds", "no convincing evidence"])
        self.assertEqual([original[s["start"]:s["end"]] for s in result["spans"]],
                         ["Six-year-olds", "no convincing evidence"])
        self.assertEqual(result["rejected"][0]["reason"], "not_in_selected_source")
        self.assertEqual(parse_spans('{"scope": "six-year-olds"}', original)["status"], "malformed_output")

    def test_extraction_precedes_draft_and_draft_retry_reuses_same_spans(self):
        from book_chapters import qualifier_extraction as qualifiers

        source = group()
        model = ScriptedModel(drafts=['["six-year-olds", "a second group"]', "[bad]"],
                              choices=["B"])
        checkpoints = []
        with self.assertRaises(StopIteration):
            qualifiers.run_group(model, source, None, lambda row: checkpoints.append(copy.deepcopy(row)))
        self.assertEqual(model.requests[1][0], qualifiers.EXTRACT)
        self.assertEqual(model.requests[2][1]["exact_qualifier_spans"], ["six-year-olds"])
        previous, = checkpoints
        retry = ScriptedModel(drafts=["The research tested six-year-olds to assess learning."])
        result = qualifiers.run_group(retry, source, previous, lambda _: None)
        self.assertEqual(retry.requests[0][0], qualifiers.DRAFT_RETRY)
        self.assertEqual(result["qualifier_extraction"], previous["qualifier_extraction"])
        self.assertEqual(result["draft_sha256"], review.digest_value(result["draft"]))
