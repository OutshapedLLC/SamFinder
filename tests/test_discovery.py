"""Discovery quality on synthetic opportunities: does the right work surface, even when the title
doesn't contain matching keywords, and do poor fits stay down?"""
from samfinder import db, indexer, pipeline, planner, scoring, store, synthetic

SEARCHES = synthetic.EXAMPLE_SEARCHES


def _rank(conn, description):
    plan = planner.lexicon_plan(description)
    terms = planner.plan_terms(plan)
    out = []
    for r in synthetic.RECORDS:
        o = store.get(conn, r["notice_id"])
        att = conn.execute("SELECT attachments FROM opp_fts WHERE rowid=(SELECT rowid FROM opportunities WHERE notice_id=?)",
                           (r["notice_id"],)).fetchone()[0]
        s, _ = scoring.prescore(o, plan, terms, [], att)
        out.append((s, r["notice_id"]))
    return dict((nid, s) for s, nid in out)


def test_dome_search_finds_cover_without_keyword_title(synth):
    s = _rank(synth, SEARCHES[0])
    # SYN-001's title says "weather protection for antenna pedestals": no cover/dome/enclosure keyword.
    assert s["SYN-001"] > 40
    assert s["SYN-001"] > s["SYN-008"] + 20
    assert s["SYN-001"] > s["SYN-009"] + 20


def test_poor_fits_rank_below_relevant_for_every_example(synth):
    for q in SEARCHES:
        s = _rank(synth, q)
        relevant = [n for n in s if next(r for r in synthetic.RECORDS if r["notice_id"] == n)["expect"]["relevant"]]
        best_relevant = max(s[n] for n in relevant)
        assert best_relevant > s["SYN-008"], q
        assert best_relevant > s["SYN-009"], q


def test_family_examples_rank_high(synth):
    cases = {SEARCHES[1]: "SYN-003", SEARCHES[2]: "SYN-003", SEARCHES[3]: "SYN-005", SEARCHES[5]: "SYN-006"}
    for q, nid in cases.items():
        s = _rank(synth, q)
        ordered = sorted(s, key=lambda k: -s[k])
        assert nid in ordered[:4], (q, ordered)


def test_buried_attachment_requirement_found_after_indexing(synth):
    q = "Find projects that need custom fiberglass shells, mock-ups or training aids."
    before = _rank(synth, q)["SYN-010"]
    stats = indexer.run(synth, synthetic=True)
    assert stats["attachments_ok"] >= 2  # SYN-002 docx + SYN-010 pdf
    after = _rank(synth, q)["SYN-010"]
    assert after > before + 15
    # And plain full-text search now hits the attachment text.
    hit = synth.execute("SELECT notice_id FROM opp_fts WHERE opp_fts MATCH ?", ('NEAR("fiberglass" "kiosk", 12)',)).fetchall()
    assert ("SYN-010",) in [tuple(h) for h in hit]


def test_pipeline_on_synthetic_without_ai(synth):
    indexer.run(synth, synthetic=True)
    rid = pipeline.execute(synth, description=SEARCHES[0], filters={"synthetic": True})
    run = db.row(synth, "SELECT * FROM runs WHERE id=?", (rid,))
    assert run["status"] in ("done", "done_with_errors")
    inc = {r[0] for r in synth.execute("SELECT notice_id FROM run_results WHERE run_id=? AND included=1", (rid,))}
    assert "SYN-001" in inc
    assert "SYN-009" not in inc
    lim = db.jload(run["limitations_json"], [])
    assert any("No AI provider" in x for x in lim)
    # Real data never leaks into a synthetic run and vice versa.
    assert all(n.startswith("SYN-") for n in inc)


def test_pipeline_with_fake_ai_screens_cheaply_and_deep_analyzes_few(synth, fake_ai):
    from samfinder import settings
    settings.set_value("deep_limit", 2, synth)
    rid = pipeline.execute(synth, description=SEARCHES[4], filters={"synthetic": True})
    m = db.jload(db.row(synth, "SELECT metrics_json FROM runs WHERE id=?", (rid,))["metrics_json"], {})
    assert m["ai_screened"] >= 1
    assert m.get("deep_analyzed", 0) <= 2
    assert fake_ai.calls.count("screen") <= 2  # batched
    # Second identical run: everything comes from cache, no new AI calls.
    n_before = len([c for c in fake_ai.calls if c != "plan"])
    rid2 = pipeline.execute(synth, description=SEARCHES[4], filters={"synthetic": True})
    m2 = db.jload(db.row(synth, "SELECT metrics_json FROM runs WHERE id=?", (rid2,))["metrics_json"], {})
    assert m2.get("ai_screened", 0) == 0
    assert len([c for c in fake_ai.calls if c != "plan"]) == n_before
