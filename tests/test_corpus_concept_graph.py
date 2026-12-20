"""Graph view of R3 concept candidates: code-made label hierarchy and a safe, self-contained page."""

from __future__ import annotations

import json
import unittest

from corpus import concept_graph as G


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

    def test_page_offers_reference_and_author_views(self):
        page = G.render_page({"concepts": [], "sources": [], "edges": []})
        for marker in ('id="bySource"', 'id="byAuthor"', "function chosen()", "Show only this reference"):
            self.assertIn(marker, page)


if __name__ == "__main__":
    unittest.main()
