import json
import tempfile
import unittest
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from scholarly_discovery.pipeline import (
    ProviderError, discover, merge_candidates, normalize_doi, zotero_matches,
)


class ScholarlyDiscoveryTest(unittest.TestCase):
    def test_doi_deduplication_keeps_both_provider_ids(self):
        records = [
            {"provider": "openalex", "provider_id": "W1", "title": "Synthetic study",
             "doi": "10.1000/ABC", "year": 2020, "authors": [],
             "landing_url": None, "open_access_url": None},
            {"provider": "core", "provider_id": "42", "title": "Synthetic study!",
             "doi": "10.1000/abc", "year": 2020, "authors": [],
             "landing_url": None, "open_access_url": "https://example.org/oa"},
        ]
        merged = merge_candidates(records)
        self.assertEqual(len(merged), 1)
        self.assertEqual(merged[0]["found_by"], ["openalex", "core"])
        self.assertEqual(merged[0]["open_access_url"], "https://example.org/oa")
        self.assertEqual(normalize_doi("https://doi.org/10.1000/ABC"), "10.1000/abc")

    def test_discovery_uses_named_keys_and_excludes_full_text(self):
        with tempfile.TemporaryDirectory() as folder:
            env = Path(folder) / ".env"
            env.write_text("CORE_API_KEY=private-test-core\nZOTERO_WEB_API_KEY=private-test-zotero\n",
                           encoding="utf-8")
            calls = []

            def fake_fetch(url, *, headers=None, body=None, method=None, timeout=20):
                calls.append((url, headers or {}, body))
                if "api.openalex.org" in url:
                    return {"results": [{"id": "https://openalex.org/W1", "title": "Synthetic study",
                                         "doi": "https://doi.org/10.1000/ABC", "publication_year": 2020,
                                         "authorships": [{"author": {"display_name": "A. Author"}}],
                                         "best_oa_location": {"landing_page_url": "https://example.org/oa"},
                                         "abstract": "PRIVATE FULL TEXT MUST NOT LEAK"}]}
                if "api.core.ac.uk" in url:
                    self.assertEqual((headers or {}).get("Authorization"), "Bearer private-test-core")
                    return {"results": [{"id": 42, "title": "Synthetic study", "doi": "10.1000/abc",
                                         "yearPublished": 2020, "authors": [{"name": "A. Author"}],
                                         "downloadUrl": "https://example.org/paper.pdf",
                                         "fullText": "PRIVATE FULL TEXT MUST NOT LEAK"}]}
                if url.endswith("/keys/current"):
                    self.assertEqual((headers or {}).get("Zotero-API-Key"), "private-test-zotero")
                    return {"userID": 1}
                if "api.zotero.org" in url:
                    self.assertEqual(parse_qs(urlparse(url).query)["q"], ["Synthetic study"])
                    return [{"key": "ITEM1", "data": {"itemType": "journalArticle",
                             "title": "Synthetic study", "DOI": "10.1000/abc"}}]
                if "api.crossref.org" in url:
                    return {"message": {"DOI": "10.1000/abc", "title": ["Synthetic study"],
                                        "type": "journal-article", "abstract": "DO NOT KEEP"}}
                raise AssertionError(url)

            result = discover("public study topic", env_file=env, check_zotero=True,
                              verify_crossref=True, fetch=fake_fetch)
            self.assertEqual(len(result["candidates"]), 1)
            self.assertEqual(result["candidates"][0]["zotero_matches"],
                             [{"item_key": "ITEM1", "match_method": "doi"}])
            serialized = json.dumps(result)
            self.assertNotIn("private-test-core", serialized)
            self.assertNotIn("private-test-zotero", serialized)
            self.assertNotIn("PRIVATE FULL TEXT", serialized)
            self.assertNotIn("DO NOT KEEP", serialized)
            self.assertEqual(sum("api.core.ac.uk" in url for url, _, _ in calls), 1)

    def test_zotero_title_comparison_rejects_near_match(self):
        candidate = {"title": "Funds of Knowledge in Schools", "doi": None}

        def fake_fetch(url, *, headers=None, body=None):
            return [{"key": "WRONG", "data": {"itemType": "journalArticle",
                    "title": "Funds of Knowledge in School", "DOI": ""}}]

        self.assertEqual(zotero_matches(candidate, "test-key", fake_fetch, user_id=1), [])

    def test_local_zotero_configuration_uses_loopback_without_web_key(self):
        with tempfile.TemporaryDirectory() as folder:
            env = Path(folder) / ".env"
            env.write_text("ZOTERO_API_BASE_URL=http://127.0.0.1:23119/api\n"
                           "ZOTERO_LIBRARY_PATH=users/0\n"
                           "ZOTERO_WEB_API_KEY=private-test-zotero\n", encoding="utf-8")

            def fake_fetch(url, *, headers=None, body=None, method=None, timeout=20):
                if "api.openalex.org" in url:
                    return {"results": [{"id": "W1", "title": "Synthetic study",
                                         "doi": None, "publication_year": 2020,
                                         "authorships": []}]}
                self.assertTrue(url.startswith("http://127.0.0.1:23119/api/users/0/items?"))
                self.assertNotIn("Zotero-API-Key", headers or {})
                return [{"key": "LOCAL1", "data": {"itemType": "journalArticle",
                         "title": "Synthetic study", "DOI": ""}}]

            result = discover("public topic", env_file=env, providers=("openalex",),
                              check_zotero=True, fetch=fake_fetch)
            self.assertEqual(result["candidates"][0]["zotero_matches"],
                             [{"item_key": "LOCAL1", "match_method": "title"}])

    def test_crossref_404_is_a_record_level_result(self):
        def fake_fetch(url, *, headers=None, body=None, method=None, timeout=20):
            if "api.openalex.org" in url:
                return {"results": [{"id": "W1", "title": "Synthetic study",
                                     "doi": "10.1000/missing", "publication_year": 2020,
                                     "authorships": []}]}
            raise ProviderError("HTTP 404")

        result = discover("public topic", providers=("openalex",),
                          verify_crossref=True, fetch=fake_fetch)
        self.assertEqual(result["errors"], {})
        self.assertEqual(result["candidates"][0]["crossref"],
                         {"status": "doi_not_found"})


if __name__ == "__main__":
    unittest.main()
