"""Syncing the D-069 highlights through a synthetic Zotero local API (D-073). No real Zotero is used."""

import json
import tempfile
import unittest
from pathlib import Path

from corpus import highlight_sync as S


def planned(key, attachment="ATTACH22", state="accepted", color="#a28ae5", comment="c"):
    return {"key": key, "attachmentKey": attachment, "itemKey": "PARENT22", "state": state, "text": f"quote {key}",
            "pageLabel": "4", "position": {"pageIndex": 3, "rects": [[1.0, 2.0, 3.0, 4.0]]},
            "sortIndex": "00003|000010|00100", "color": color, "comment": comment,
            "tags": ["paideia-quote", f"paideia-{state}"]}


def held_item(h, version=5, **over):
    data = {**S.item_json(h), "version": version, **over}
    return data


class FakeZotero:
    """Items by key; the library version rises with every write; writes check versions as Zotero does."""

    def __init__(self, items=None, rekey=False):
        self.items = dict(items or {})
        self.version = 10
        self.rekey = rekey
        self.calls = []

    def request(self, path, method="GET", body=None, headers=None, allow_404=False):
        self.calls.append((method, path, headers or {}))
        if method == "GET" and path.startswith("/users/0/items?limit=1"):
            return 200, [], {"Last-Modified-Version": str(self.version)}
        key = path.rsplit("/", 1)[-1]
        if method == "GET":
            return (200, {"data": self.items[key]}, {}) if key in self.items else (404, None, {})
        if method == "POST":
            if headers.get("If-Unmodified-Since-Version") != str(self.version):
                raise RuntimeError("HTTP 412")
            success = {}
            for i, obj in enumerate(json.loads(body)):
                k = "ZZZZZZZ2" if self.rekey else obj["key"]
                self.version += 1
                self.items[k] = {**obj, "key": k, "version": self.version}
                success[str(i)] = k
            return 200, {"success": success, "failed": {}}, {"Last-Modified-Version": str(self.version)}
        if headers.get("If-Unmodified-Since-Version") != str(self.items[key]["version"]):
            raise RuntimeError("HTTP 412")
        self.version += 1
        if method == "PATCH":
            self.items[key] = {**self.items[key], **json.loads(body), "version": self.version}
        elif method == "DELETE":
            del self.items[key]
        return 204, b"", {"Last-Modified-Version": str(self.version)}

    def held(self):
        out = {}
        for k, d in self.items.items():
            if d.get("itemType") == "annotation" and "paideia-quote" in {t["tag"] for t in d.get("tags", [])}:
                out.setdefault(d["parentItem"], {})[k] = d
        return out

    def lookup(self, key):
        return self.items.get(key)


PDF = {"ATTACH22": {"key": "ATTACH22", "itemType": "attachment", "contentType": "application/pdf", "version": 1}}


class SyncTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.record = S.Record(Path(self.tmp.name) / "sync.json", Path("plan.json"), "sync")

    def tearDown(self):
        self.tmp.cleanup()

    def test_dry_run_lists_adds_updates_removals_and_writes_nothing(self):
        new, changed, same, gone = planned("NEW22222"), planned("CHG22222"), planned("SAME2222"), planned("GONE2222")
        z = FakeZotero({**PDF, "CHG22222": held_item(changed, annotationColor="#aaaaaa",
                                                     tags=[{"tag": "paideia-quote"}, {"tag": "paideia-candidate"}]),
                        "SAME2222": held_item(same), "GONE2222": held_item(gone)})
        plan = {"highlights": [new, changed, same], "remove": [{"key": "GONE2222", "attachmentKey": "ATTACH22"}]}
        actions = S.compare(plan, z.held(), z.lookup)
        self.assertEqual([h["key"] for h in actions["add"]], ["NEW22222"])
        self.assertEqual(actions["update"][0]["changes"]["annotationColor"], "#a28ae5")
        self.assertIn("tags", actions["update"][0]["changes"])
        self.assertEqual(actions["unchanged"], 1)
        self.assertEqual([r["key"] for r in actions["remove"]], ["GONE2222"])
        self.assertFalse([c for c in z.calls if c[0] != "GET"])

    def test_apply_writes_and_records_every_change(self):
        new, changed, gone = planned("NEW22222"), planned("CHG22222"), planned("GONE2222")
        z = FakeZotero({**PDF, "CHG22222": held_item(changed, annotationComment="old"), "GONE2222": held_item(gone)})
        plan = {"highlights": [new, changed], "remove": [{"key": "GONE2222", "attachmentKey": "ATTACH22"}]}
        done = S.apply(z, S.compare(plan, z.held(), z.lookup), self.record)
        self.assertEqual((done["added"], done["updated"], done["removed"]), (1, 1, 1))
        self.assertEqual(z.items["NEW22222"]["annotationPosition"], json.dumps(new["position"], separators=(",", ":")))
        self.assertEqual(z.items["CHG22222"]["annotationComment"], "c")
        self.assertNotIn("GONE2222", z.items)
        self.assertEqual([w["action"] for w in self.record.data["writes"]], ["add", "update", "remove"])
        self.assertEqual(S.compare(plan, z.held(), z.lookup)["add"], [])

    def test_the_owners_annotations_and_foreign_keys_are_left_alone(self):
        mine = {"key": "MINE2222", "itemType": "annotation", "parentItem": "ATTACH22", "version": 3,
                "tags": [{"tag": "my-note"}]}
        clash = planned("MINE2222")
        elsewhere = planned("ELSE2222")
        z = FakeZotero({**PDF, "MINE2222": mine, "ELSE2222": held_item(elsewhere, parentItem="OTHER222")})
        plan = {"highlights": [clash, elsewhere], "remove": [{"key": "MINE2222", "attachmentKey": "ATTACH22"}]}
        actions = S.compare(plan, z.held(), z.lookup)
        self.assertEqual((actions["add"], actions["update"], actions["remove"]), ([], [], []))
        self.assertEqual(len(actions["problems"]), 2)

    def test_no_pdf_attachment_means_no_highlight(self):
        z = FakeZotero({"ATTACH22": {"itemType": "attachment", "contentType": "text/html", "version": 1}})
        actions = S.compare({"highlights": [planned("NEW22222")], "remove": []}, z.held(), z.lookup)
        self.assertEqual(actions["add"], [])
        self.assertIn("no PDF attachment", actions["problems"][0])

    def test_an_item_changed_since_it_was_read_is_refused(self):
        changed = planned("CHG22222")
        z = FakeZotero({**PDF, "CHG22222": held_item(changed, annotationComment="old")})
        actions = S.compare({"highlights": [changed], "remove": []}, z.held(), z.lookup)
        z.items["CHG22222"]["version"] = 99  # the owner edited it in Zotero meanwhile
        with self.assertRaises(RuntimeError):
            S.apply(z, actions, self.record)
        self.assertEqual(z.items["CHG22222"]["annotationComment"], "old")

    def test_a_create_that_comes_back_with_another_key_stops_the_run(self):
        z = FakeZotero(PDF, rekey=True)
        actions = S.compare({"highlights": [planned("NEW22222"), planned("NEW33333")], "remove": []},
                            z.held(), z.lookup)
        with self.assertRaises(RuntimeError):
            S.apply(z, actions, self.record)
        self.assertEqual(self.record.data["writes"][0]["zotero_key"], "ZZZZZZZ2")

    def test_creates_go_in_batches_of_fifty(self):
        z = FakeZotero(PDF)
        plan = {"highlights": [planned(f"K{i:07d}") for i in range(120)], "remove": []}
        S.apply(z, S.compare(plan, z.held(), z.lookup), self.record)
        self.assertEqual(sum(1 for c in z.calls if c[0] == "POST"), 3)
        self.assertEqual(len(z.held()["ATTACH22"]), 120)

    def test_trial_writes_three_accepted_highlights_again_with_the_same_keys(self):
        hs = [planned("CAND2222", state="candidate")] + [planned(f"ACC{i}2222") for i in range(4)]
        z = FakeZotero({**PDF, **{h["key"]: held_item(h) for h in hs}})
        keys = S.trial(z, {"highlights": hs, "remove": []}, z.held(), z.lookup, self.record)
        self.assertEqual(keys, ["ACC02222", "ACC12222", "ACC22222"])
        self.assertEqual([c[0] for c in z.calls if c[0] != "GET"], ["DELETE"] * 3 + ["POST"])
        for k in keys:
            self.assertEqual(z.items[k]["annotationText"], f"quote {k}")
        self.assertEqual(z.items["ACC32222"]["version"], 5)

    def test_remove_all_takes_only_tagged_planned_highlights(self):
        a, b = planned("AAAA2222"), planned("BBBB2222")
        mine = {"key": "MINE2222", "itemType": "annotation", "parentItem": "ATTACH22", "version": 3, "tags": []}
        z = FakeZotero({**PDF, "AAAA2222": held_item(a), "BBBB2222": held_item(b), "MINE2222": mine})
        removed = S.remove_all(z, {"highlights": [a], "remove": [{"key": "BBBB2222"}, {"key": "MINE2222"}]},
                               z.held(), self.record)
        self.assertEqual(removed, 2)
        self.assertEqual(set(z.items), {"ATTACH22", "MINE2222"})


if __name__ == "__main__":
    unittest.main()
