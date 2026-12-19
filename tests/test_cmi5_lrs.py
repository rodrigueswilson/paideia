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

    def test_kinds_feed_posts_and_return_pages(self):
        xml = CMI5_XML.replace("""  <au id="https://example.test/au/1" moveOn="Completed"><title><langstring lang="en-US">AU one</langstring></title>
    <url>index.html</url></au>""", """  <au id="https://example.test/s/1" moveOn="Completed"><title><langstring lang="en-US">Stage one</langstring><langstring lang="pt-BR">Fase um</langstring></title>
    <description><langstring lang="en-US">Find the whole.</langstring></description><url>index.html</url></au>
  <au id="https://example.test/s/2" moveOn="Completed"><title><langstring lang="en-US">Stage two</langstring></title><url>index.html</url></au>""")
        xml = xml.replace("course/synthetic", "course/stages")
        feed_key = self.app.import_package(package(xml=xml), "feed")["key"]
        self.assertEqual([c["key"] for c in self.app.courses("feed")], [feed_key])
        self.assertEqual(self.app.courses("game"), [])
        with self.assertRaises(Cmi5Error):
            self.app.import_package(package(), "poster")
        feed = self.app.feed_posts()
        self.assertEqual((feed["total"], feed["remaining"]), (2, 2))
        self.assertEqual(feed["next"]["title"]["pt-BR"], "Fase um")
        self.assertEqual(feed["next"]["text"]["en-US"], "Find the whole.")
        st, j = self.call("POST", "/api/cmi5/launch", {"course": feed_key, "au": 0, "return": "/feed"})
        self.assertEqual(st, 200)
        q = {k: v[0] for k, v in parse_qs(urlsplit(j["url"]).query).items()}
        auth = "Basic " + self.call("POST", urlsplit(q["fetch"]).path)[1]["auth-token"]
        ld_url = "/xapi/activities/state?" + "&".join(f"{k}={v}" for k, v in {
            "stateId": "LMS.LaunchData", "activityId": q["activityId"], "registration": q["registration"],
            "agent": json.dumps(json.loads(q["actor"]))}.items())
        ld = self.call("GET", ld_url, auth=auth)[1]
        self.assertEqual(ld["returnURL"], "/feed")
        V = "http://adlnet.gov/expapi/verbs/"
        for s in (self.stmt(q, ld, V + "initialized"),
                  self.stmt(q, ld, V + "scored", cmi5=False, object_id=q["activityId"] + "/stage/p01w1",
                            result={"score": {"raw": 7, "max": 8}}),
                  self.stmt(q, ld, V + "completed", moveon=True, result={"completion": True})):
            self.assertEqual(self.call("POST", "/xapi/statements", s, auth=auth)[0], 200)
        feed = self.app.feed_posts()
        self.assertEqual(feed["remaining"], 1)
        self.assertEqual(feed["next"]["au"], 1)
        self.assertEqual((feed["done"][0]["result"]["raw"], feed["done"][0]["result"]["max"]), (7, 8))
        res = self.app.courses("feed")[0]["results"]
        self.assertEqual((res[0]["part"], res[0]["raw"], res[0]["max"]), ("stage", 7, 8))
        self.assertEqual(self.call("POST", "/api/cmi5/launch", {"course": feed_key, "return": "https://x.test"})[0], 400)

    def test_solved_stages_are_shown_on_the_partner_course(self):
        game_xml = CMI5_XML.replace("course/synthetic", "course/game").replace("au/1", "game/au/all-stages")
        stages_xml = CMI5_XML.replace("course/synthetic", "course/game-stages").replace(
            """  <au id="https://example.test/au/1" moveOn="Completed"><title><langstring lang="en-US">AU one</langstring></title>
    <url>index.html</url></au>""",
            """  <au id="https://example.test/course/game-stages/stage/p01w1" moveOn="Completed"><title><langstring lang="en-US">Problem 1 · Way 1: The bar</langstring></title><url>index.html</url></au>
  <au id="https://example.test/course/game-stages/stage/p01w2" moveOn="Completed"><title><langstring lang="en-US">Problem 1 · Way 2: The rule</langstring></title><url>index.html</url></au>""")
        game_key = self.app.import_package(package(xml=game_xml), "game")["key"]
        stages_key = self.app.import_package(package(xml=stages_xml), "feed")["key"]
        by_key = {c["key"]: c for c in self.app.courses()}
        self.assertEqual([a["stage"] for a in by_key[stages_key]["aus"]], ["p01w1", "p01w2"])
        self.assertEqual(by_key[game_key]["related"]["key"], stages_key)
        self.assertEqual([s["stage"] for s in by_key[game_key]["related"]["stages"]], ["p01w1", "p01w2"])
        self.assertEqual(by_key[stages_key]["related"]["solved"], [])
        self.assertNotIn("related", by_key[self.key])
        # Solve stage p01w2 in the whole game: the stages course shows it as solved there; its own progress is unchanged.
        self.key = game_key
        q, auth, ld = self.launch()
        V = "http://adlnet.gov/expapi/verbs/"
        for s in (self.stmt(q, ld, V + "initialized"),
                  self.stmt(q, ld, V + "scored", cmi5=False, object_id=q["activityId"] + "/stage/p01w2",
                            result={"score": {"raw": 5, "max": 6}})):
            self.assertEqual(self.call("POST", "/xapi/statements", s, auth=auth)[0], 200)
        by_key = {c["key"]: c for c in self.app.courses()}
        self.assertEqual(by_key[game_key]["solved"], ["p01w2"])
        self.assertEqual(by_key[stages_key]["related"]["solved"], ["p01w2"])
        self.assertNotIn("registration", by_key[stages_key])
        self.assertEqual(self.app.feed_posts()["remaining"], 2)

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

    def test_stages_package_has_one_au_per_problem_and_way(self):
        from fraction_quest import build_cmi5 as b
        data = b.build_stages_zip()
        with zipfile.ZipFile(io.BytesIO(data)) as zf:
            names = zf.namelist()
            page = zf.read("stages/p03w2.html").decode("utf-8")
        self.assertEqual(len([n for n in names if n.startswith("stages/")]), 36)
        self.assertIn("cmi5 runtime (Paideia", page)
        self.assertIn("Problem 3 of 12 · Way 2 of 3", page)
        with tempfile.TemporaryDirectory() as d:
            app = Cmi5(Path(d) / "l.sqlite", Path(d) / "c")
            info = app.import_package(data, "feed")
            self.assertEqual((info["aus"], info["kind"]), (36, "feed"))
            feed = app.feed_posts()
            self.assertEqual(feed["next"]["title"]["en-US"], "Problem 1 · Way 1: The bar")
            self.assertIn("Marcus", feed["next"]["text"]["en-US"])


if __name__ == "__main__":
    unittest.main()
