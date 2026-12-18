"""Good / Bad marks teach the ranking (BR-022), and reminders (BR-040, BR-041)."""
from datetime import date, timedelta

import pytest

from samfinder import fitmodel, reminders, services, settings, store

FUTURE = (date.today() + timedelta(days=30)).isoformat()


def _add(conn, nid, title, desc, naics):
    store.upsert(conn, {"notice_id": nid, "title": title, "description": desc, "naics": naics, "psc": "",
                        "is_synthetic": True, "active": "Yes", "notice_type": "Solicitation",
                        "response_deadline": FUTURE, "department": "TEST DEPT"}, "synthetic")


@pytest.fixture()
def marked(conn):
    for i in range(4):
        _add(conn, f"G{i}", f"Fiberglass radome cover {i}", "Fabricate a fiberglass composite radome shell.", "326199")
        _add(conn, f"B{i}", f"Software license renewal {i}", "Renew enterprise software licenses and support.", "541511")
        services.set_decision(conn, f"G{i}", decision="pursue", reason="Great manufacturing fit")
        services.set_decision(conn, f"B{i}", decision="skip", reason="Not enough fabrication")
    _add(conn, "U-FIT", "Fiberglass dome enclosure", "Fiberglass radome shell for a sensor.", "326199")
    _add(conn, "U-BAD", "Software maintenance", "Enterprise software support and licenses.", "541511")
    return conn


def test_not_ready_without_enough_marks(conn):
    m = fitmodel.train(conn, synthetic=True)
    assert not m.ready
    assert fitmodel.adjustment(m, {"title": "anything"}) == (0.0, {})


def test_marks_teach_good_and_bad(marked):
    m = fitmodel.train(marked, synthetic=True)
    assert m.ready and m.n_good == 4 and m.n_bad == 4
    p_fit, why = m.predict(store.get(marked, "U-FIT"))
    p_bad, _ = m.predict(store.get(marked, "U-BAD"))
    assert p_fit > 0.5 > p_bad
    assert any(f.startswith(("t:fiberglass", "naics:326199")) for f, _ in why)
    d_fit, info = fitmodel.adjustment(m, store.get(marked, "U-FIT"))
    assert 0 < d_fit <= settings.get("fit_weight") and info["chance"] > 50


def test_review_queue_ranks_learned_fit_first_and_hides_marked(marked):
    q = services.review_queue(marked, synthetic=True, limit=50)
    ids = [r["o"]["notice_id"] for r in q["items"]]
    assert not any(i.startswith(("G", "B")) for i in ids)  # already marked
    assert "U-FIT" in ids
    if "U-BAD" in ids:
        assert ids.index("U-FIT") < ids.index("U-BAD")


def test_ignored_feature_is_not_used(marked):
    from samfinder import learning
    learning.ignore_feature(marked, "naics:326199")
    m = fitmodel.train(marked, synthetic=True)
    assert "naics:326199" not in m.weights


def test_switch_off(marked):
    settings.set_value("fit_enabled", False, marked)
    m = fitmodel.train(marked, synthetic=True)
    assert fitmodel.adjustment(m, store.get(marked, "U-FIT")) == (0.0, {})


def test_pipeline_records_learned_adjustment(marked):
    from samfinder import db, pipeline, planner
    plan = planner.make_plan("fiberglass radome")
    rid = pipeline.execute(marked, description="fiberglass radome", plan=plan, filters={"synthetic": True})
    det = db.row(marked, "SELECT prescore_detail FROM run_results WHERE run_id=? AND notice_id='U-FIT'", (rid,))
    assert det and "learned" in db.jload(det["prescore_detail"], {})


# ---------------------------------------------------------------- reminders

def test_starting_reminders_and_done(conn):
    items = reminders.list_all(conn)
    titles = [r["title"] for r in items]
    assert any("API key" in t for t in titles) and any("Renew" in t for t in titles)
    key = next(r for r in items if r["auto_key"] == "sam_api_key")
    assert key["due_on"] is None and "https://sam.gov" in key["steps"]
    reminders.mark_done_by_key(conn, "sam_api_key")
    key = next(r for r in reminders.list_all(conn) if r["auto_key"] == "sam_api_key")
    assert key["due_on"] == (date.today() + timedelta(days=90)).isoformat() and key["state"] == "later"


def test_one_time_reminder_closes_and_due_list(conn):
    rid = reminders.save(conn, None, title="Test", steps="1. Do it", due_on=date.today().isoformat(),
                         repeat_days=None, lead_days=0)
    assert any(r["id"] == rid for r in reminders.due(conn))
    reminders.mark_done(conn, rid)
    assert not any(r["id"] == rid for r in reminders.list_all(conn))


def test_typed_reason_suggests_rule_phrases_found_in_notice(conn):
    from samfinder import learning
    _add(conn, "R1", "Anodized aluminum brackets", "Machine and anodize 6061 aluminum brackets per drawing.", "332999")
    services.set_decision(conn, "R1", decision="skip", reason="We don't do anodizing in-house, too much outside processing")
    s = learning.rule_suggestion(conn, "R1")
    assert s["kind"] == "term_penalty" and s["weight"] == settings.get("reason_rule_weight")
    assert s["candidates"][0] in s["in_notice"]          # phrases that would have matched come first
    assert "anodized" in s["in_notice"] and "anodizing" in s["candidates"]  # the notice's spelling is offered too
    assert not {"we", "dont", "too", "in-house"} & set(s["candidates"])  # tone words are dropped
    services.set_decision(conn, "R1", decision="skip", reason="Too small")  # stock reasons propose nothing
    assert learning.rule_suggestion(conn, "R1") is None
    services.set_decision(conn, "R1", decision="investigate", reason="anodizing question")  # Maybe never makes rules
    assert learning.rule_suggestion(conn, "R1") is None


def test_saved_reason_rule_changes_scores_and_existing_rule_is_not_offered_again(conn):
    from samfinder import learning, scoring
    _add(conn, "R2", "Radome repair", "Repair fiberglass radome, includes anodizing of mounts.", "336413")
    services.set_decision(conn, "R2", decision="skip", reason="anodizing of mounts")
    learning.save_preference(conn, None, "term_penalty", "anodizing", 5, True, source="reason")
    p = [x for x in learning.list_preferences(conn) if x["text"] == "anodizing"][0]
    assert p["source"] == "reason" and p["active"] == 1
    assert "anodizing" not in learning.rule_suggestion(conn, "R2")["candidates"]
    with pytest.raises(ValueError):
        learning.save_preference(conn, None, "term_penalty", "  ", 5, True)
