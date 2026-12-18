"""Records, revisions, bulk import, documents, scoring, services, learning, API parsing."""
import csv
import io

import pytest

from samfinder import db, documents, evaluation, learning, lexicon, planner, scoring, services, settings, store, synthetic
from samfinder.sam import api as samapi
from samfinder.sam import bulk


def test_upsert_dedup_and_revisions(conn):
    rec = {"notice_id": "N1", "title": "A", "response_deadline": "2030-01-01", "description": "hello"}
    assert store.upsert(conn, rec, "bulk") == "inserted"
    assert store.upsert(conn, rec, "bulk") == "unchanged"
    assert store.upsert(conn, rec, "website_search") in ("unchanged", "updated")  # new source only
    rec2 = {**rec, "response_deadline": "2030-02-01"}
    assert store.upsert(conn, rec2, "bulk") == "changed"
    o = store.get(conn, "N1")
    assert o["change_flag"] == 1
    revs = db.rows(conn, "SELECT * FROM revisions WHERE notice_id='N1'")
    assert len(revs) == 1 and revs[0]["significant"] == 1
    assert "response_deadline" in db.jload(revs[0]["changes"])
    assert conn.execute("SELECT COUNT(*) FROM opportunities").fetchone()[0] == 1


def test_lower_quality_description_does_not_overwrite(conn):
    store.upsert(conn, {"notice_id": "N2", "title": "T", "description": "full text from bulk"}, "bulk")
    store.upsert(conn, {"notice_id": "N2", "title": "T", "description": "truncated"}, "website_search")
    assert store.get(conn, "N2")["description"] == "full text from bulk"
    # Empty values never erase known values.
    store.upsert(conn, {"notice_id": "N2", "title": "", "description": ""}, "api")
    assert store.get(conn, "N2")["title"] == "T"


def test_synthetic_revision(synth):
    assert synthetic.revise(synth) == "changed"
    assert store.get(synth, "SYN-001")["change_flag"] == 1


def test_bulk_import_counts_and_skips(conn, tmp_path):
    cols = ["NoticeId", "Title", "Sol#", "Department/Ind.Agency", "Sub-Tier", "Office", "PostedDate", "Type", "BaseType",
            "ArchiveDate", "SetASideCode", "SetASide", "ResponseDeadLine", "NaicsCode", "ClassificationCode", "PopCity",
            "PopState", "PopZip", "PopCountry", "Active", "Award$", "State", "AdditionalInfoLink", "Description"]
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=cols)
    w.writeheader()
    w.writerow({"NoticeId": "a1", "Title": "Fiberglass dome", "Type": "Solicitation", "Active": "Yes", "Description": "<p>Make a dome ’</p>"})
    w.writerow({"NoticeId": "a2", "Title": "Award", "Type": "Award Notice", "Active": "Yes"})
    w.writerow({"NoticeId": "a3", "Title": "Old", "Type": "Solicitation", "Active": "No"})
    p = tmp_path / "x.csv"
    p.write_bytes(buf.getvalue().encode("cp1252"))
    r = bulk.import_csv(p, conn)
    assert r["read"] == 3 and r["inserted"] == 1
    assert r["skipped"] == {"type: Award Notice": 1, "inactive": 1}
    assert store.get(conn, "a1")["description"] == "Make a dome ’"
    r2 = bulk.import_csv(p, conn)
    assert r2.get("unchanged") == 1


def test_extract_docx_pdf_xlsx_zip():
    st, tx = documents.extract_text("a.docx", synthetic._docx_bytes("Line one\nfiberglass shell"))
    assert st == "ok" and "fiberglass shell" in tx
    st, tx = documents.extract_text("a.pdf", synthetic._pdf_bytes("The contractor shall fabricate twelve fiberglass kiosk shells " * 20))
    assert st == "ok" and "kiosk" in tx
    import openpyxl
    wb = openpyxl.Workbook()
    wb.active.append(["Item", "Qty"])
    wb.active.append(["Dome cover 72 in", 3])
    b = io.BytesIO()
    wb.save(b)
    st, tx = documents.extract_text("s.xlsx", b.getvalue())
    assert st == "ok" and "Dome cover" in tx
    import zipfile
    zb = io.BytesIO()
    with zipfile.ZipFile(zb, "w") as z:
        z.writestr("inner.txt", "polyurea coated foam")
    st, tx = documents.extract_text("pkg.zip", zb.getvalue())
    assert st == "ok" and "polyurea" in tx
    assert documents.extract_text("img.jpg", b"\xff\xd8\xff")[0] == "unsupported"


def test_relevant_excerpts_keeps_signal():
    filler = "Administrative requirement text. " * 40
    text = "===== SOW.pdf =====\n" + "\n\n".join([filler] * 30 + ["Fabricate a 6 ft fiberglass dome cover."] + [filler] * 30)
    ex = documents.relevant_excerpts(text, ["fiberglass", "dome"], 4000)
    assert "fiberglass dome" in ex and len(ex) <= 4500


def test_dimensions():
    d = lexicon.parse_dimensions("a 72-inch diameter shell, 1.8 m wide, 14 in tall, in the room")
    vals = sorted(x["inches"] for x in d)
    assert 72 in vals and 14 in vals and any(abs(v - 70.87) < 0.1 for v in vals)
    assert lexicon.dimension_match(d, 48, 96)
    assert "6 ft" in lexicon.dimension_terms(48, 96)


def test_lexicon_plan_never_drops_sources_sought():
    p = planner.lexicon_plan("fiberglass covers")
    assert "r" in p["notice_types"]
    assert p["planner"] == "lexicon"
    assert any(q["source"] == "lexicon" and q["why"] for q in p["queries"])


def test_overall_score_uses_weights(conn):
    a = {k: {"score": 100} for k in scoring.SUBSCORES}
    assert scoring.overall_score(a) == 100
    a["capability_fit"]["score"] = 10  # no fabrication: capped
    assert scoring.overall_score(a) <= 20
    settings.set_value("w_capability", 0.0, conn)
    a = {k: {"score": 50} for k in scoring.SUBSCORES}
    assert scoring.overall_score(a) == 50


def test_results_filters_local_only(synth, fake_ai):
    from samfinder import pipeline
    pipeline.execute(synth, description=synthetic.EXAMPLE_SEARCHES[0], filters={"synthetic": True})
    rs, n = services.query_results(synth, {"synthetic": True})
    assert n >= 1
    rs2, n2 = services.query_results(synth, {"synthetic": True, "min_score": 99})
    assert n2 <= n
    rs3, _ = services.query_results(synth, {"synthetic": False})
    assert all(not r["notice_id"].startswith("SYN-") for r in rs3)
    services.set_decision(synth, rs[0]["notice_id"], decision="pursue", reason="Great manufacturing fit")
    rs4, n4 = services.query_results(synth, {"synthetic": True, "decision": "pursue"})
    assert n4 == 1


def test_decisions_history_and_learning(synth):
    services.set_decision(synth, "SYN-008", decision="skip", reason="Not enough fabrication")
    services.set_decision(synth, "SYN-009", decision="skip", reason="Not enough fabrication")
    prefs = learning.list_preferences(synth)
    g = [p for p in prefs if p["kind"] == "guidance"]
    assert len(g) == 1 and g[0]["evidence_count"] == 2 and g[0]["weight"] == 1.5
    services.set_decision(synth, "SYN-008", note="checked with PM")
    h = db.rows(synth, "SELECT field FROM decision_history WHERE notice_id='SYN-008'")
    assert {x["field"] for x in h} >= {"decision", "reason", "note"}
    with pytest.raises(ValueError):
        services.set_decision(synth, "SYN-008", decision="maybe")


def test_saved_search_profiles(conn):
    plan = planner.lexicon_plan("foam sculpture")
    pid = services.save_profile(conn, pid=None, name="Sculptures", description="foam sculpture", plan=plan,
                                filters={"states": ["MN"]}, schedule="daily")
    p = services.get_profile(conn, pid)
    assert p["plan"]["planner"] == "lexicon" and p["filters"]["states"] == ["MN"]
    services.save_profile(conn, pid=pid, name="Sculptures 2", description="foam sculpture", plan=plan, filters={}, schedule="manual")
    assert services.get_profile(conn, pid)["name"] == "Sculptures 2"
    with pytest.raises(ValueError):
        services.save_profile(conn, pid=None, name="x", description="y", plan=None, filters={}, schedule="hourly")


def test_api_record_mapping_and_pagination(conn, monkeypatch):
    pages = [
        {"totalRecords": 3, "opportunitiesData": [{"noticeId": "x1", "title": "Dome", "fullParentPathName": "DEPT.AGENCY.OFFICE",
                                                     "resourceLinks": ["https://sam.gov/api/prod/opps/v3/opportunities/resources/files/RID1/download?api_key="]},
                                                    {"noticeId": "x2", "title": "Shell"}]},
        {"totalRecords": 3, "opportunitiesData": [{"noticeId": "x3", "title": "Cap"}]},
    ]
    calls = []

    class R:
        status_code = 200

        def __init__(self, j):
            self._j = j

        def json(self):
            return self._j

    def fake_request(method, url, **kw):
        calls.append(dict(kw["params"]))
        return R(pages[len(calls) - 1])

    from samfinder.sam import http
    monkeypatch.setattr(http, "request", fake_request)
    monkeypatch.setattr(samapi, "_key", lambda: "k")
    from datetime import date, timedelta
    recs = list(samapi.search(posted_from=date.today() - timedelta(days=3), posted_to=date.today(), ptypes=["r", "o"], page_size=2))
    assert [r["noticeId"] for r in recs] == ["x1", "x2", "x3"]
    assert calls[1]["offset"] == 2
    c = samapi.save_records(conn, iter(recs))
    assert c["inserted"] == 3
    att = db.row(conn, "SELECT * FROM attachments WHERE notice_id='x1'")
    assert att["resource_id"] == "RID1"
    assert store.get(conn, "x1")["department"] == "DEPT"
    with pytest.raises(ValueError):
        list(samapi.search(posted_from=date(2020, 1, 1), posted_to=date(2022, 1, 1)))


def test_http_budget(conn, monkeypatch):
    from samfinder.sam import http
    settings.set_value("api_daily_limit", 1, conn)
    with db.tx(conn):
        conn.execute("INSERT INTO api_usage(day, channel, calls) VALUES (date('now','localtime'), 'sam_api', 1)")
    from datetime import date
    with db.tx(conn):
        conn.execute("UPDATE api_usage SET day=?", (date.today().isoformat(),))
    with pytest.raises(http.RateLimited):
        http.request("GET", "https://example.invalid", channel="sam_api", budget=1)


def test_redaction():
    from samfinder import ai
    t = ai.redact("Contact jane.doe@navy.mil or (757) 555-1234 for details")
    assert "jane" not in t and "555" not in t


def test_screen_cache_key_changes_with_content(synth, fake_ai):
    o = store.get(synth, "SYN-001")
    errors = []
    evaluation.screen(synth, [o], "domes", None, None, errors)
    n = len(fake_ai.calls)
    evaluation.screen(synth, [o], "domes", None, None, errors)
    assert len(fake_ai.calls) == n  # cached
    synthetic.revise(synth)
    evaluation.screen(synth, [store.get(synth, "SYN-001")], "domes", None, None, errors)
    assert len(fake_ai.calls) == n + 1  # content changed -> re-screened


def test_format_only_differences_are_not_changes(conn):
    from samfinder import store
    base = {"notice_id": "FMT-1", "title": "Radome  cover", "response_deadline": "2026-12-30T16:00:00-06:00",
            "posted_date": "2026-12-15 15:59:59", "subtier": "US COAST GUARD"}
    store.upsert(conn, base, "bulk")
    again = {"notice_id": "FMT-1", "title": "Radome cover", "response_deadline": "2026-12-30T22:00:00+00:00",
             "posted_date": "2026-12-15T20:59:59+00:00", "subtier": "U.S. COAST GUARD"}
    assert store.upsert(conn, again, "website_search") != "changed"
    assert conn.execute("SELECT COUNT(*) FROM revisions WHERE notice_id='FMT-1'").fetchone()[0] == 0
    assert conn.execute("SELECT change_flag FROM opportunities WHERE notice_id='FMT-1'").fetchone()[0] == 0
    # date-only vs timestamp on the same day is the same deadline; a real move is a change
    assert store.equivalent("response_deadline", "2026-12-21", "2026-12-21T00:00:00+00:00")
    assert store.upsert(conn, {"notice_id": "FMT-1", "response_deadline": "2027-01-05T16:00:00-06:00"}, "bulk") == "changed"
    # summer timestamps are EDT (-4)
    assert store.equivalent("posted_date", "2026-07-01 12:00:00", "2026-07-01T16:00:00+00:00")


def test_migration_repairs_format_only_revisions(conn):
    from samfinder import db
    conn.execute("INSERT INTO opportunities(notice_id, title, first_seen, last_seen, change_flag) VALUES ('R-1','x','t','t',1)")
    conn.execute("INSERT INTO revisions(notice_id, detected_at, source, significant, changes) VALUES ('R-1','t','w',1,?)",
                 ('{"response_deadline": ["2026-12-21T12:00:00-05:00", "2026-12-21T17:00:00+00:00"]}',))
    conn.execute("INSERT INTO opportunities(notice_id, title, first_seen, last_seen, change_flag) VALUES ('R-2','y','t','t',1)")
    conn.execute("INSERT INTO revisions(notice_id, detected_at, source, significant, changes) VALUES ('R-2','t','w',1,?)",
                 ('{"response_deadline": ["2026-12-21", "2027-01-30"]}',))
    db.repair_format_only_revisions(conn)
    flags = dict(conn.execute("SELECT notice_id, change_flag FROM opportunities WHERE notice_id LIKE 'R-%'").fetchall())
    assert flags == {"R-1": 0, "R-2": 1}
    assert conn.execute("SELECT COUNT(*) FROM revisions WHERE notice_id LIKE 'R-%'").fetchone()[0] == 2  # nothing deleted


def test_zone_appended_to_zoneless_time_is_same(conn):
    from samfinder import store
    assert store.equivalent("response_deadline", "2026-10-16T10:30:00", "2026-10-16T10:30:00+00:00")
    assert not store.equivalent("response_deadline", "2026-10-16T10:30:00", "2026-10-16T12:30:00+00:00")
