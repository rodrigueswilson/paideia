"""Graph view of R3 concept candidates: code-made label hierarchy and a safe, self-contained page."""

from __future__ import annotations

import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest

from corpus import concept_graph as G
from corpus import concept_review as R
from tests.test_corpus_concept_review import make_store


class ConceptGraphTest(unittest.TestCase):
    def test_label_hierarchy_links_the_nearest_whole_label_head(self):
        nodes = [{"id": i, "label": label} for i, label in
                 enumerate(["transfer", "semantic transfer", "reverse semantic transfer", "transferability", "vowel"])]
        edges = {(e["source"], e["target"]) for e in G.label_hierarchy(nodes)}
        self.assertEqual(edges, {(1, 0), (2, 1)})  # nearest head only; "transferability" is not "transfer"

    def test_page_is_self_contained_and_escapes_script_ends(self):
        graph = {"concepts": [{"id": "c", "label": "x</script><b>", "status": "candidate", "sources": 1,
                               "definitions": []}], "sources": [], "edges": []}
        page = G.render_page(graph)
        self.assertNotIn("x</script>", page)
        self.assertNotIn("https://cdn", page)
        start = page.index('type="application/json">') + len('type="application/json">')
        data = json.loads(page[start:page.index("</script>", start)].replace("<\\/", "</"))
        self.assertEqual(data["concepts"][0]["label"], "x</script><b>")

    def test_same_quote_from_two_finders_is_one_definition(self):
        quote = "An assumed similarity is a hypothesis that a form in the source language has a counterpart."
        defs = [{"source": "S1", "page": "179", "quote": quote, "strength": "defines", "origin": "local"},
                {"source": "S1", "page": "179", "quote": quote, "strength": "defines", "origin": "agent"},
                {"source": "S1", "page": "179", "quote": quote[:60], "strength": "partial", "origin": "agent"},
                {"source": "S2", "page": "4", "quote": quote, "strength": "partial", "origin": "agent"}]
        merged = G.merge_same_quotes(defs)
        self.assertEqual([(d["source"], d["origin"], d["found_by"]) for d in merged],
                         [("S1", "local", ["local", "agent"]), ("S2", "agent", ["agent"])])
        self.assertEqual(merged[0]["quote"], quote)

    def test_page_offers_reference_and_author_views(self):
        page = G.render_page({"concepts": [], "sources": [], "edges": []})
        for marker in ('id="bySource"', 'id="byAuthor"', "function chosen()", "Show only this reference"):
            self.assertIn(marker, page)


    def test_merged_quote_keeps_the_span_of_the_quote_it_shows(self):
        quote = "An assumed similarity is a hypothesis that a form in the source language has a counterpart."
        defs = [{"source": "S1", "page": "179", "quote": quote[:60], "strength": "partial", "origin": "agent",
                 "_span": ("u1", 0, 60)},
                {"source": "S1", "page": "179", "quote": quote, "strength": "defines", "origin": "local",
                 "_span": ("u1", 0, len(quote))}]
        self.assertEqual(G.merge_same_quotes(defs)[0]["_span"], ("u1", 0, len(quote)))

    def test_quote_links_open_at_the_highlight_or_the_page(self):
        page = G.render_page({"concepts": [], "sources": [], "edges": []})
        for marker in ("x.zotero||", "Open at the quote in Zotero", "Open the page in Zotero"):
            self.assertIn(marker, page)

    def test_an_accepted_quote_is_shown_before_a_longer_one_that_is_not(self):
        quote = "An assumed similarity is a hypothesis that a form in the source language has a counterpart."
        base = {"source": "S1", "page": "179", "origin": "agent"}
        defs = [{**base, "quote": quote, "strength": "defines", "status": "rejected"},
                {**base, "quote": quote[:60], "strength": "partial", "status": "accepted"}]
        for order in (defs, defs[::-1]):
            (kept,) = G.merge_same_quotes(order)
            self.assertEqual((kept["quote"], kept["status"]), (quote[:60], "accepted"))

    def test_page_filters_by_review_status(self):
        page = G.render_page({"concepts": [], "sources": [], "edges": []})
        for marker in ('id="showOpen" checked', 'id="showRejected">', "Merged into this concept"):
            self.assertIn(marker, page)


class ReviewedGraphTest(unittest.TestCase):
    MERGE = "0123456789abcdef"  # c1 = c2

    def setUp(self):
        self.tmp = TemporaryDirectory()
        path = Path(self.tmp.name) / "store.sqlite"
        make_store(path)
        self.db = sqlite3.connect(path)
        self.db.row_factory = sqlite3.Row
        R.ensure_schema(self.db)

    def tearDown(self):
        self.db.close()
        self.tmp.cleanup()

    def review(self, concept_id, decision, quote="accept", reason=""):
        definitions = {d["definition_id"]: (quote, d["revision"])
                       for g in R.grouped_definitions(self.db, concept_id) for d in g["members"]}
        R.review_concept(self.db, concept_id=concept_id, revision=R.current_revision(self.db, "concept", concept_id),
                         decision=decision, definitions=definitions, reviewer="owner", reason=reason)

    def merge(self, decision, keep=""):
        R.review_merge(self.db, merge_id=self.MERGE, decision=decision, reviewer="owner", keep=keep, rationale="test",
                       revision=R.current_revision(self.db, "concept_merge", self.MERGE))

    def graph(self):
        graph = G.build_graph(self.db)
        return {c["id"]: c for c in graph["concepts"]}, graph["edges"]

    def between(self, edges):
        return [(e["source"], e["target"], e["kind"]) for e in edges if e["kind"] in ("same", "related", "broader")]

    def test_undecided_concepts_are_open_and_a_proposed_merge_is_a_same_link(self):
        concepts, edges = self.graph()
        self.assertEqual({c: (n["status"], n["reviewer"]) for c, n in concepts.items()},
                         {"c1": ("candidate", None), "c2": ("candidate", None)})
        self.assertEqual(self.between(edges), [("c1", "c2", "same")])

    def test_concepts_quotes_and_source_links_carry_their_decisions(self):
        self.review("c1", "accept")
        self.review("c2", "reject", quote="reject", reason="too_generic")
        concepts, edges = self.graph()
        self.assertEqual((concepts["c1"]["status"], concepts["c1"]["reviewer"]), ("accepted", "owner"))
        self.assertEqual({d["status"] for d in concepts["c1"]["definitions"]}, {"accepted"})
        self.assertEqual((concepts["c2"]["status"], [d["status"] for d in concepts["c2"]["definitions"]]),
                         ("rejected", ["rejected"]))
        self.assertEqual({(e["source"], e["status"]) for e in edges if e["kind"] == "defined_in"},
                         {("c1", "accepted"), ("c2", "rejected")})

    def test_a_merged_concept_is_folded_into_the_kept_one(self):
        label = self.db.execute("SELECT pref_label FROM concepts WHERE concept_id='c2'").fetchone()[0]
        before = len(self.graph()[0]["c1"]["definitions"])
        self.merge("merge", keep="c1")
        concepts, edges = self.graph()
        self.assertEqual((list(concepts), concepts["c1"]["merged"]), (["c1"], [label]))
        self.assertGreaterEqual(len(concepts["c1"]["definitions"]), before)
        self.assertEqual(self.between(edges), [])  # no link from a concept to itself
        self.assertTrue(all(e["source"] == "c1" for e in edges))

    def test_a_kept_concept_without_a_quote_of_its_own_still_shows_the_merged_quotes(self):
        self.merge("merge", keep="c1")
        self.db.execute("DELETE FROM concept_definitions WHERE concept_id='c1'")
        concepts, _ = self.graph()
        self.assertEqual({c: [d["from"] for d in n["definitions"]] for c, n in concepts.items()},
                         {"c1": ["interference"]})

    def test_a_rejected_merge_removes_the_same_link_and_a_deferred_one_keeps_it(self):
        self.merge("defer")
        self.assertEqual(self.between(self.graph()[1]), [("c1", "c2", "same")])
        self.merge("reject")
        concepts, edges = self.graph()
        self.assertEqual((set(concepts), self.between(edges)), ({"c1", "c2"}, []))


if __name__ == "__main__":
    unittest.main()
