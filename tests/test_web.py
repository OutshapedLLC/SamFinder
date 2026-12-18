"""Smoke tests for the local web interface: every screen renders, and the main flows work end to end."""
import time
from html.parser import HTMLParser

import pytest
from fastapi.testclient import TestClient


class FormGrab(HTMLParser):
    """Collects the fields of the form posting to `action`, the way a browser would submit it."""

    def __init__(self, action):
        super().__init__()
        self.action, self.inside, self.fields, self._ta, self._sel = action, False, [], None, None

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "form":
            self.inside = a.get("action") == self.action
        if not self.inside:
            return
        if tag == "input" and a.get("name"):
            t = a.get("type", "text")
            if t in ("checkbox", "radio") and "checked" not in a:
                return
            if t == "submit":
                return
            self.fields.append((a["name"], a.get("value", "")))
        elif tag == "textarea" and a.get("name"):
            self._ta = [a["name"], ""]
        elif tag == "select" and a.get("name"):
            self._sel = [a["name"], None, None, "multiple" in a, []]
        elif tag == "option" and self._sel is not None:
            v = a.get("value")
            if self._sel[2] is None:
                self._sel[2] = v
            if "selected" in a:
                self._sel[1] = v
                self._sel[4].append(v)

    def handle_data(self, data):
        if self._ta is not None:
            self._ta[1] += data

    def handle_endtag(self, tag):
        if tag == "form":
            self.inside = False
        elif tag == "textarea" and self._ta:
            self.fields.append(tuple(self._ta))
            self._ta = None
        elif tag == "select" and self._sel:
            if self._sel[3]:  # multi-select: only selected options are submitted
                self.fields.extend((self._sel[0], v) for v in self._sel[4])
            else:
                v = self._sel[1] if self._sel[1] is not None else self._sel[2]
                if v is not None:
                    self.fields.append((self._sel[0], v))
            self._sel = None


def form_fields(html, action):
    g = FormGrab(action)
    g.feed(html)
    return g.fields


@pytest.fixture()
def client(synth):
    from samfinder.web.app import app
    return TestClient(app)


def post_form(client, url, fields):
    """Posts repeated fields exactly as a browser does (httpx's data= wants a dict)."""
    from urllib.parse import urlencode
    return client.post(url, content=urlencode(fields), follow_redirects=False,
                       headers={"Content-Type": "application/x-www-form-urlencoded"})


def wait_job(client, location):
    jid = location.rstrip("/").split("/")[-1]
    for _ in range(300):
        j = client.get(f"/api/jobs/{jid}").json()
        if j["status"] != "running":
            return j
        time.sleep(0.1)
    raise AssertionError("job did not finish")


@pytest.mark.parametrize("path", ["/", "/search", "/results", "/results?synthetic=1", "/learning", "/settings",
                                  "/results?synthetic=1&min_score=10&sort=deadline", "/review", "/review?synthetic=1",
                                  "/reminders"])
def test_pages_render(client, path):
    r = client.get(path)
    assert r.status_code == 200, r.text[:2000]
    assert "Traceback" not in r.text


def test_detail_pages_render(client, synth):
    from samfinder import synthetic
    for rec in synthetic.RECORDS:
        r = client.get(f"/opp/{rec['notice_id']}")
        assert r.status_code == 200, r.text[:2000]
        assert rec["title"][:30] in r.text.replace("&#39;", "'").replace("&amp;", "&")
    assert client.get("/opp/NOPE").status_code == 404


def test_search_flow_without_ai(client, synth):
    r = client.post("/search/plan", data={"description": "Large fiberglass dome about 12 feet in diameter"})
    assert r.status_code == 200 and "fiberglass" in r.text.lower()
    fields = form_fields(r.text, "/search/run")
    assert fields, "plan page has no run form"
    fields = [f for f in fields if f[0] != "action"] + [("action", "run"), ("synthetic", "1")]
    r = post_form(client, "/search/run", fields)
    assert r.status_code == 303
    j = wait_job(client, r.headers["location"])
    assert j["status"] == "done", j
    run_url = j["result"]["redirect"]
    r = client.get(run_url)
    assert r.status_code == 200
    assert "SYN-001" in r.text or "dome" in r.text.lower()


def test_decision_notes_and_learning(client, synth):
    nid = "SYN-001"
    r = client.post(f"/opp/{nid}/decision", data={"decision": "skip", "reason": "Too much installation"}, follow_redirects=False)
    assert r.status_code == 303
    client.post(f"/opp/{nid}/decision", data={"note": "call the CO"})
    client.post(f"/opp/{nid}/decision", data={"saved": "1"})
    page = client.get(f"/opp/{nid}").text
    assert "call the CO" in page and "Unsave" in page
    lp = client.get("/learning").text
    assert "Too much installation" in lp
    client.post("/learning/save", data={"kind": "term_penalty", "text": "janitorial", "weight": "2", "active": "1"})
    assert "janitorial" in client.get("/learning").text


def test_reanalyze_with_fake_ai_shows_analysis(client, synth, fake_ai):
    r = client.post("/opp/SYN-010/reanalyze", follow_redirects=False)
    assert r.status_code == 303
    j = wait_job(client, r.headers["location"])
    assert j["status"] == "done", j
    page = client.get("/opp/SYN-010").text
    assert "AI analysis" in page and "fiberglass" in page


def test_settings_save_and_bool_handling(client, synth):
    from samfinder import settings
    html = client.get("/settings").text
    fields = form_fields(html, "/settings")
    assert ("has_reanalyze_on_change", "1") in fields and ("reanalyze_on_change", "1") in fields
    fields = [f for f in fields if f[0] not in ("deep_limit", "reanalyze_on_change")] + [("deep_limit", "5")]
    r = post_form(client, "/settings", fields)
    assert r.status_code == 303 and "saved" in r.headers["location"]
    assert settings.get("deep_limit") == 5
    assert settings.get("reanalyze_on_change") is False  # unchecked box stays off


def test_exports(client, synth):
    from samfinder import pipeline, planner
    desc = "Large fiberglass dome about 12 feet in diameter"
    pipeline.execute(synth, description=desc, plan=planner.lexicon_plan(desc), filters={"synthetic": True})
    page = client.get("/results?synthetic=1").text
    assert "SYN-001" in page
    r = client.get("/results/export.csv?synthetic=1")
    assert r.status_code == 200 and "SYN-" in r.text
    r = client.get("/results/export.xlsx?synthetic=1")
    assert r.status_code == 200 and r.content[:2] == b"PK"


def test_attachment_text_view(client, synth):
    from samfinder import db, indexer
    indexer.run(db.get_conn(), synthetic=True)
    a = db.row(db.get_conn(), "SELECT * FROM attachments WHERE notice_id='SYN-010' AND status='ok'")
    assert a
    r = client.get(f"/opp/SYN-010/text/{a['id']}")
    assert r.status_code == 200 and "kiosk" in r.text.lower()



def test_review_mark_and_reminder_done(client, synth):
    from samfinder import db, reminders
    page = client.get("/review?synthetic=1").text
    assert "Review suggestions" in page and "SYN-" in page
    r = client.post("/review/mark", data={"notice_id": "SYN-003", "decision": "pursue", "reason": "",
                                          "reason_other": "Sculpture work we love", "synthetic": "1"},
                    follow_redirects=False)
    assert r.status_code == 303 and "synthetic=1" in r.headers["location"]
    d = db.row(db.get_conn(), "SELECT decision, reason FROM decisions WHERE notice_id='SYN-003'")
    assert (d["decision"], d["reason"]) == ("pursue", "Sculpture work we love")
    assert "/opp/SYN-003" not in client.get("/review?synthetic=1").text  # marked ones leave the list
    rp = client.get("/reminders").text
    assert 'href="https://sam.gov/profile/details"' in rp  # links are clickable
    rid = reminders.list_all(db.get_conn())[0]["id"]
    assert client.post(f"/reminders/{rid}/done", follow_redirects=False).status_code == 303


def test_learning_page_shows_learned_signals_and_ignore(client, synth):
    from samfinder import db, services, store
    c = db.get_conn()
    for i in range(3):
        store.upsert(c, {"notice_id": f"RG{i}", "title": f"Fiberglass radome {i}", "description": "fiberglass radome shell",
                         "naics": "326199", "active": "Yes"}, "bulk")
        store.upsert(c, {"notice_id": f"RB{i}", "title": f"Software licenses {i}", "description": "software licenses",
                         "naics": "541511", "active": "Yes"}, "bulk")
        services.set_decision(c, f"RG{i}", decision="pursue")
        services.set_decision(c, f"RB{i}", decision="skip")
    page = client.get("/learning").text
    assert "Points toward Good" in page and "fiberglass" in page
    r = client.post("/learning/ignore", data={"feature": "t:fiberglass"}, follow_redirects=False)
    assert r.status_code == 303
    page = client.get("/learning").text
    assert "Ignored:" in page and "title word “fiberglass”" in page


def test_review_offers_rule_from_typed_reason_and_saves_only_on_click(client, synth):
    from samfinder import db
    c = db.get_conn()
    r = client.post("/review/mark", data={"notice_id": "SYN-003", "decision": "skip", "reason": "",
                                          "reason_other": "Bronze casting is not something we do", "synthetic": "1"},
                    follow_redirects=False)
    loc = r.headers["location"]
    assert "rule=SYN-003" in loc
    page = client.get(loc).text
    assert "Make this a rule?" in page and "bronze casting" in page
    assert not db.row(c, "SELECT id FROM preferences WHERE source='reason'")  # nothing saved yet
    r = client.post("/review/rule", data={"kind": "term_penalty", "text": "bronze casting", "text_other": "",
                                          "weight": "6", "synthetic": "1"}, follow_redirects=False)
    assert r.status_code == 303 and "Rule+saved" in r.headers["location"]
    p = db.row(c, "SELECT kind, text, weight, active FROM preferences WHERE source='reason'")
    assert (p["kind"], p["text"], p["weight"], p["active"]) == ("term_penalty", "bronze casting", 6, 1)
    assert client.post("/review/rule", data={"kind": "nonsense", "text": "x"}, follow_redirects=False).status_code == 400
    # a stock reason goes straight back to the list
    r = client.post("/review/mark", data={"notice_id": "SYN-004", "decision": "skip", "reason": "Too small",
                                          "reason_other": "", "synthetic": "1"}, follow_redirects=False)
    assert "rule=" not in r.headers["location"]
