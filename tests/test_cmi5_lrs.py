"""Paideia's local LRS and cmi5 launch rules (D-058), with a synthetic learner and a synthetic package."""

from __future__ import annotations

import io
import json
import tempfile
import unittest
import uuid
import zipfile
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from paideia_pilot.cmi5 import CMI5_CATEGORY, MOVEON_CATEGORY, SESSION_EXT, Cmi5, Cmi5Error, handle

ORIGIN = "http://127.0.0.1:9"
CMI5_XML = """<?xml version="1.0" encoding="utf-8"?>
<courseStructure xmlns="https://w3id.org/xapi/profiles/cmi5/v1/CourseStructure.xsd">
  <course id="https://example.test/course/synthetic"><title><langstring lang="en-US">Synthetic</langstring></title></course>
  <au id="https://example.test/au/1" moveOn="Completed"><title><langstring lang="en-US">AU one</langstring></title>
    <url>index.html</url></au>
</courseStructure>"""
LEARNER = {"objectType": "Agent", "name": "Synthetic learner",
           "account": {"homePage": "http://127.0.0.1/paideia", "name": "synthetic-learner"}}


def package(xml: str = CMI5_XML, files: dict | None = None) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("cmi5.xml", xml)
        for name, data in (files or {"index.html": "<!doctype html><p>AU</p>"}).items():
            zf.writestr(name, data)
    return buf.getvalue()


class Headers(dict):
    def get(self, k, d=None):
        return super().get(k, d)


class Cmi5Test(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.app = Cmi5(root / "lrs.sqlite", root / "courses", learner=LEARNER)
        self.key = self.app.import_package(package())["key"]

    def tearDown(self):
        self.tmp.cleanup()

    def call(self, method, url, body=None, auth=None, ctype="application/json"):
        parts = urlsplit(url)
        h = Headers({"X-Experience-API-Version": "1.0.3", "Content-Type": ctype})
        if auth:
            h["Authorization"] = auth
        data = body if isinstance(body, bytes) else (json.dumps(body).encode() if body is not None else b"")
        status, headers, out = handle(self.app, method, parts.path, parts.query, h, data, ORIGIN)
        try:
            return status, json.loads(out) if out else None
        except ValueError:
            return status, out

    def launch(self, new=False):
        st, j = self.call("POST", "/api/cmi5/launch", {"course": self.key, "au": 0, "new_registration": new})
        self.assertEqual(st, 200)
        q = {k: v[0] for k, v in parse_qs(urlsplit(j["url"]).query).items()}
        st, tok = self.call("POST", urlsplit(q["fetch"]).path)
        self.assertIn("auth-token", tok)
        auth = "Basic " + tok["auth-token"]
        agent = json.loads(q["actor"])
        st, ld = self.call("GET", "/xapi/activities/state?" + "&".join(
            f"{k}={v}" for k, v in {"stateId": "LMS.LaunchData", "activityId": q["activityId"], "registration": q["registration"],
                                    "agent": json.dumps(agent)}.items()), auth=auth)
        self.assertEqual(st, 200)
        return q, auth, ld

    def stmt(self, q, ld, verb, cmi5=True, moveon=False, result=None, object_id=None):
        ctx = json.loads(json.dumps(ld["contextTemplate"]))
        ctx["registration"] = q["registration"]
        if cmi5:
            ctx["contextActivities"]["category"] = [{"id": CMI5_CATEGORY}] + ([{"id": MOVEON_CATEGORY}] if moveon else [])
        s = {"id": str(uuid.uuid4()), "actor": json.loads(q["actor"]), "verb": {"id": verb},
             "object": {"id": object_id or q["activityId"]}, "context": ctx}
        if result:
            s["result"] = result
        return s

    def test_full_session_and_satisfaction(self):
        q, auth, ld = self.launch()
        self.assertEqual(ld["moveOn"], "Completed")
        self.assertIn(SESSION_EXT, ld["contextTemplate"]["extensions"])
        V = "http://adlnet.gov/expapi/verbs/"
        for s in (self.stmt(q, ld, V + "initialized"),
                  self.stmt(q, ld, V + "answered", cmi5=False, object_id=q["activityId"] + "/question/1",
                            result={"success": True}),
                  self.stmt(q, ld, V + "completed", moveon=True, result={"completion": True, "duration": "PT1M"}),
                  self.stmt(q, ld, V + "terminated", result={"duration": "PT2M"})):
            st, ids = self.call("POST", "/xapi/statements", s, auth=auth)
            self.assertEqual(st, 200, ids)
        course = self.app.courses()[0]
        self.assertTrue(course["satisfied"])
        verbs = [s["verb"]["id"].rsplit("/", 1)[-1] for s in
                 self.app.lrs.query_statements(registration=q["registration"], ascending=True)["statements"]]
        # The LMS records "satisfied" as soon as moveOn is met, so it comes before the AU's "terminated".
        self.assertEqual(verbs, ["launched", "initialized", "answered", "completed", "satisfied", "terminated"])
        # The session is over: the token no longer writes.
        st, _ = self.call("POST", "/xapi/statements", self.stmt(q, ld, V + "answered", cmi5=False), auth=auth)
        self.assertEqual(st, 403)

    def test_rules(self):
        q, auth, ld = self.launch()
        V = "http://adlnet.gov/expapi/verbs/"
        st, _ = self.call("POST", "/xapi/statements", self.stmt(q, ld, V + "answered", cmi5=False), auth=auth)
        self.assertEqual(st, 403, "nothing before initialized")
        self.assertEqual(self.call("POST", "/xapi/statements", self.stmt(q, ld, V + "initialized"))[0], 401, "no token")
        self.assertEqual(self.call("POST", "/xapi/statements", self.stmt(q, ld, V + "initialized"), auth=auth)[0], 200)
        bad = self.stmt(q, ld, V + "answered", cmi5=False)
        bad["context"]["registration"] = str(uuid.uuid4())
        self.assertEqual(self.call("POST", "/xapi/statements", bad, auth=auth)[0], 403, "other registration")
        nomove = self.stmt(q, ld, V + "completed", result={"completion": True})
        self.assertEqual(self.call("POST", "/xapi/statements", nomove, auth=auth)[0], 403, "moveOn category needed")
        done = self.stmt(q, ld, V + "completed", moveon=True, result={"completion": True})
        self.assertEqual(self.call("POST", "/xapi/statements", done, auth=auth)[0], 200)
        again = self.stmt(q, ld, V + "completed", moveon=True, result={"completion": True})
        self.assertEqual(self.call("POST", "/xapi/statements", again, auth=auth)[0], 403, "completed once")
        # Same id, same content: no-op; same id, other content: conflict.
        self.assertEqual(self.call("POST", "/xapi/statements", done, auth=auth)[0], 403)  # still "completed twice"
        ans = self.stmt(q, ld, V + "answered", cmi5=False)
        self.assertEqual(self.call("POST", "/xapi/statements", ans, auth=auth)[0], 200)
        self.assertEqual(self.call("POST", "/xapi/statements", ans, auth=auth)[0], 200)
        ans2 = dict(ans, result={"success": False})
        self.assertEqual(self.call("POST", "/xapi/statements", ans2, auth=auth)[0], 409)

    def test_fetch_is_one_time_and_state_round_trip(self):
        st, j = self.call("POST", "/api/cmi5/launch", {"course": self.key})
        q = {k: v[0] for k, v in parse_qs(urlsplit(j["url"]).query).items()}
        path = urlsplit(q["fetch"]).path
        self.assertIn("auth-token", self.call("POST", path)[1])
        self.assertEqual(self.call("POST", path)[1]["error-code"], "1")
        q2, auth, ld = self.launch()
        url = ("/xapi/activities/state?stateId=progress&activityId=" + q2["activityId"] + "&registration=" +
               q2["registration"] + "&agent=" + json.dumps(json.loads(q2["actor"])))
        self.assertEqual(self.call("PUT", url, {"li": 3}, auth=auth)[0], 204)
        self.assertEqual(self.call("GET", url, auth=auth)[1], {"li": 3})
        self.assertEqual(self.call("POST", url, {"pts": 9}, auth=auth)[0], 204)
        self.assertEqual(self.call("GET", url, auth=auth)[1], {"li": 3, "pts": 9})
        ld_url = url.replace("stateId=progress", "stateId=LMS.LaunchData")
        self.assertEqual(self.call("PUT", ld_url, {}, auth=auth)[0], 403, "launch data is read-only")
        other = url.replace(q2["activityId"], "urn:uuid:" + str(uuid.uuid4()))
        self.assertEqual(self.call("GET", other, auth=auth)[0], 403, "another activity's state")

    def test_resume_keeps_registration_and_abandons_open_session(self):
        q1, auth1, ld1 = self.launch()
        self.call("POST", "/xapi/statements", self.stmt(q1, ld1, "http://adlnet.gov/expapi/verbs/initialized"), auth=auth1)
        q2, auth2, ld2 = self.launch()
        self.assertEqual(q1["registration"], q2["registration"])
        self.assertNotEqual(ld1["contextTemplate"]["extensions"][SESSION_EXT], ld2["contextTemplate"]["extensions"][SESSION_EXT])
        verbs = [s["verb"]["id"].rsplit("/", 1)[-1] for s in
                 self.app.lrs.query_statements(registration=q1["registration"], ascending=True)["statements"]]
        self.assertEqual(verbs, ["launched", "initialized", "abandoned", "launched"])
        self.assertEqual(self.call("POST", "/xapi/statements",
                                   self.stmt(q1, ld1, "http://adlnet.gov/expapi/verbs/terminated"), auth=auth1)[0], 403)
        q3, _, _ = self.launch(new=True)
        self.assertNotEqual(q3["registration"], q1["registration"])

    def test_import_rejects_unsafe_packages(self):
        with self.assertRaises(Cmi5Error):
            self.app.import_package(package(files={"../evil.html": "x", "index.html": "x"}))
        with self.assertRaises(Cmi5Error):
            self.app.import_package(package(xml=CMI5_XML.replace("index.html", "https://example.test/x")))
        with self.assertRaises(Cmi5Error):
            self.app.import_package(package(xml='<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a "b">]><x/>'))
        with self.assertRaises(Cmi5Error):
            self.app.import_package(package(files={"other.html": "x"}))

    def test_content_is_confined_to_the_course(self):
        st, _ = self.call("GET", f"/cmi5/content/{self.key}/index.html")
        self.assertEqual(st, 200)
        self.assertEqual(self.call("GET", f"/cmi5/content/{self.key}/../lrs.sqlite")[0], 404)
        self.assertEqual(self.call("GET", f"/cmi5/content/{self.key}/cmi5.xml")[0], 200)

    def test_delete_records(self):
        q, auth, ld = self.launch()
        self.call("POST", "/xapi/statements", self.stmt(q, ld, "http://adlnet.gov/expapi/verbs/initialized"), auth=auth)
        out = self.app.delete_records(self.key)
        self.assertEqual(out["statements"], 2)
        self.assertEqual(self.app.lrs.query_statements()["statements"], [])
        self.assertNotIn("registration", self.app.courses()[0])


class FractionQuestBuildTest(unittest.TestCase):
    def test_package_reuses_lp2_and_swaps_only_the_runtime(self):
        from fraction_quest import build_cmi5 as b
        data = b.build_zip()
        with zipfile.ZipFile(io.BytesIO(data)) as zf:
            self.assertEqual(sorted(zf.namelist()), ["cmi5.xml", "index.html"])
            page = zf.read("index.html").decode("utf-8")
            xml = zf.read("cmi5.xml")
        self.assertIn("cmi5 runtime (Paideia", page)
        self.assertNotIn("API_1484_11", page)
        # The engine's parts the owner asked to keep: arcade, read-aloud, chiptune, the encoded problems, the score bar.
        for kept in ('id="arcade"', "speechSynthesis", "AudioContext", 'id="lp2-math-steps"', 'id="hud"', "pinned under the score bar"):
            self.assertIn(kept, page)
        self.assertEqual(b.build_zip(), data, "the build is reproducible")
        with tempfile.TemporaryDirectory() as d:
            app = Cmi5(Path(d) / "l.sqlite", Path(d) / "c")
            info = app.import_package(data)
            self.assertEqual(info["aus"], 1)
        s = b.game_set()
        self.assertEqual(len(s["lessons"]), 36)
        self.assertEqual(sum(len(st["questions"]) for l in s["lessons"] for st in l["steps"]), 262)
        self.assertIn(b"moveOn=\"Completed\"", xml)


if __name__ == "__main__":
    unittest.main()
