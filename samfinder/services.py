"""Backend services used by the web UI and CLI: profiles, results (local filters), decisions,
dashboard data. The frontend only presents what these return.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

from . import db, evaluation, fitmodel, learning, lexicon, planner, profile, retrieval, scoring, settings, store

DECISIONS = ("pursue", "investigate", "skip")


# ---------------------------------------------------------------- profiles (saved searches)

def list_profiles(conn, include_archived=False) -> list[dict]:
    rs = db.rows(conn, "SELECT * FROM profiles " + ("" if include_archived else "WHERE archived=0 ") + "ORDER BY name")
    for r in rs:
        r["plan"] = db.jload(r["plan_json"], None)
        r["filters"] = db.jload(r["filters_json"], {})
        last = db.row(conn, "SELECT id, started_at, status, metrics_json FROM runs WHERE profile_id=? ORDER BY id DESC LIMIT 1", (r["id"],))
        r["last_run"] = last
        r["result_count"] = conn.execute("SELECT COUNT(*) FROM discoveries WHERE profile_id=?", (r["id"],)).fetchone()[0]
    return rs


def get_profile(conn, pid: int) -> dict | None:
    r = db.row(conn, "SELECT * FROM profiles WHERE id=?", (pid,))
    if r:
        r["plan"] = db.jload(r["plan_json"], None)
        r["filters"] = db.jload(r["filters_json"], {})
    return r


def save_profile(conn, *, pid: int | None, name: str, description: str, plan: dict | None, filters: dict,
                 schedule: str) -> int:
    if schedule not in ("manual", "daily"):
        raise ValueError("schedule must be manual or daily")
    now = db.now_iso()
    with db.tx(conn):
        if pid:
            conn.execute("UPDATE profiles SET name=?, description=?, plan_json=?, filters_json=?, schedule=?, updated_at=? WHERE id=?",
                         (name, description, db.jdump(plan) if plan else None, db.jdump(filters), schedule, now, pid))
            return pid
        return conn.execute(
            "INSERT INTO profiles(name, description, plan_json, filters_json, schedule, created_at, updated_at) VALUES (?,?,?,?,?,?,?)",
            (name, description, db.jdump(plan) if plan else None, db.jdump(filters), schedule, now, now)).lastrowid


def archive_profile(conn, pid: int, archived: bool = True) -> None:
    with db.tx(conn):
        conn.execute("UPDATE profiles SET archived=?, updated_at=? WHERE id=?", (1 if archived else 0, db.now_iso(), pid))


# ---------------------------------------------------------------- results

RESULT_SORTS = {
    "score": "score DESC", "deadline": "CASE WHEN o.response_deadline IS NULL OR o.response_deadline='' THEN 1 ELSE 0 END, o.response_deadline",
    "posted": "o.posted_date DESC", "title": "o.title", "agency": "o.department, o.subtier", "value": "est_value DESC",
}


def _best_analysis_sql() -> str:
    # Latest deep analysis, else latest screen. Pure lookups; scores were computed by the backend at analysis time.
    return """
    LEFT JOIN (SELECT a.* FROM analyses a JOIN (SELECT notice_id, MAX(id) mid FROM analyses WHERE level='deep' GROUP BY notice_id) x
               ON a.id = x.mid) dp ON dp.notice_id = o.notice_id
    LEFT JOIN (SELECT a.* FROM analyses a JOIN (SELECT notice_id, MAX(id) mid FROM analyses WHERE level='screen' GROUP BY notice_id) y
               ON a.id = y.mid) sc ON sc.notice_id = o.notice_id
    LEFT JOIN (SELECT rr.notice_id, rr.prescore FROM run_results rr
               JOIN (SELECT notice_id, MAX(run_id) mr FROM run_results GROUP BY notice_id) z
               ON rr.notice_id = z.notice_id AND rr.run_id = z.mr) pr ON pr.notice_id = o.notice_id
    LEFT JOIN decisions d ON d.notice_id = o.notice_id
    """


def query_results(conn, f: dict, limit: int = 500, offset: int = 0) -> tuple[list[dict], int]:
    """Results filters run on the local database only (no SAM.gov calls).

    Only opportunities that some search actually surfaced (a run result or an analysis) are listed.
    """
    where = ["(EXISTS (SELECT 1 FROM run_results r WHERE r.notice_id=o.notice_id AND r.included=1) OR dp.id IS NOT NULL OR d.notice_id IS NOT NULL)"]
    p: list = []
    where.append("o.is_synthetic = ?")
    p.append(1 if f.get("synthetic") else 0)
    if f.get("profile_id"):
        where.append("o.notice_id IN (SELECT notice_id FROM discoveries WHERE profile_id=?)")
        p.append(int(f["profile_id"]))
    if f.get("run_id"):
        where.append("o.notice_id IN (SELECT notice_id FROM run_results WHERE run_id=? AND included=1)")
        p.append(int(f["run_id"]))
    if f.get("q"):
        where.append("(LOWER(o.title) LIKE ? OR LOWER(o.description) LIKE ? OR o.solicitation_number LIKE ?)")
        q = f"%{f['q'].lower()}%"
        p += [q, q, f"%{f['q']}%"]
    if f.get("min_score") not in (None, ""):
        where.append("COALESCE(dp.overall_score, sc.overall_score, pr.prescore, 0) >= ?")
        p.append(float(f["min_score"]))
    if f.get("min_confidence") not in (None, ""):
        where.append("COALESCE(dp.confidence, 0) >= ?")
        p.append(float(f["min_confidence"]))
    if f.get("category"):
        where.append("COALESCE(json_extract(dp.result_json,'$.category'), json_extract(sc.result_json,'$.category')) = ?")
        p.append(f["category"])
    for key, path in (("material", "$.materials"), ("process", "$.processes"), ("object_type", "$.object_types")):
        if f.get(key):
            where.append(f"LOWER(COALESCE(json_extract(dp.result_json,'{path}'),'')) LIKE ?")
            p.append(f"%{f[key].lower()}%")
    if f.get("delivery"):
        where.append("json_extract(dp.result_json,'$.capability_classification') = ?")
        p.append(f["delivery"])
    if f.get("prime"):
        where.append("json_extract(dp.result_json,'$.prime_potential') = ?")
        p.append(f["prime"])
    if f.get("subcontract"):
        where.append("json_extract(dp.result_json,'$.subcontract_potential') = ?")
        p.append(f["subcontract"])
    if f.get("min_value") not in (None, ""):
        where.append("COALESCE(json_extract(dp.result_json,'$.estimated_value.high'),0) >= ?")
        p.append(float(f["min_value"]))
    if f.get("agency"):
        where.append("(LOWER(COALESCE(o.department,'')||' '||COALESCE(o.subtier,'')||' '||COALESCE(o.office,'')) LIKE ?)")
        p.append(f"%{f['agency'].lower()}%")
    if f.get("state"):
        where.append("UPPER(COALESCE(o.pop_state, o.office_state,'')) = ?")
        p.append(f["state"].upper())
    if f.get("deadline_within"):
        where.append("o.response_deadline <> '' AND substr(o.response_deadline,1,10) BETWEEN ? AND ?")
        p += [date.today().isoformat(), (date.today() + timedelta(days=int(f["deadline_within"]))).isoformat()]
    if f.get("hide_expired", True):
        where.append("(COALESCE(o.response_deadline,'')='' OR substr(o.response_deadline,1,10) >= ?)")
        p.append(date.today().isoformat())
    if f.get("notice_type"):
        where.append("o.notice_type = ?")
        p.append(f["notice_type"])
    if f.get("naics"):
        where.append("o.naics LIKE ?")
        p.append(f["naics"] + "%")
    if f.get("psc"):
        where.append("o.psc LIKE ?")
        p.append(f["psc"] + "%")
    if f.get("seen") == "new":
        where.append("o.user_seen = 0")
    elif f.get("seen") == "seen":
        where.append("o.user_seen = 1")
    if f.get("changed"):
        where.append("o.change_flag = 1")
    if f.get("decision"):
        if f["decision"] == "none":
            where.append("(d.decision IS NULL OR d.decision='')")
        elif f["decision"] == "saved":
            where.append("d.saved = 1")
        else:
            where.append("d.decision = ?")
            p.append(f["decision"])
    if f.get("analysis") == "deep_docs":
        where.append("dp.attachments_reviewed = 1")
    elif f.get("analysis") == "deep_desc":
        where.append("dp.id IS NOT NULL AND dp.attachments_reviewed = 0")
    elif f.get("analysis") == "screened":
        where.append("dp.id IS NULL AND sc.id IS NOT NULL")
    elif f.get("analysis") == "none":
        where.append("dp.id IS NULL AND sc.id IS NULL")
    sort = RESULT_SORTS.get(f.get("sort") or "score", RESULT_SORTS["score"])
    sql = f"""
    SELECT o.notice_id, o.title, o.department, o.subtier, o.office, o.notice_type, o.posted_date, o.response_deadline,
           o.naics, o.psc, o.set_aside, o.pop_state, o.pop_city, o.solicitation_number, o.user_seen, o.change_flag, o.is_synthetic,
           COALESCE(dp.overall_score, sc.overall_score, pr.prescore) AS score,
           CASE WHEN dp.id IS NOT NULL THEN 'deep' WHEN sc.id IS NOT NULL THEN 'screened' ELSE 'pre-score' END AS score_kind,
           dp.confidence, dp.attachments_reviewed,
           COALESCE(json_extract(dp.result_json,'$.category'), json_extract(sc.result_json,'$.category')) AS category,
           json_extract(dp.result_json,'$.prime_potential') AS prime,
           json_extract(dp.result_json,'$.subcontract_potential') AS subcontract,
           json_extract(dp.result_json,'$.capability_classification') AS delivery,
           json_extract(dp.result_json,'$.estimated_value.text') AS est_value_text,
           json_extract(dp.result_json,'$.estimated_value.basis') AS est_value_basis,
           COALESCE(json_extract(dp.result_json,'$.estimated_value.high'),0) AS est_value,
           d.decision, d.saved
    FROM opportunities o {_best_analysis_sql()}
    WHERE {' AND '.join(where)}
    """
    total = conn.execute(f"SELECT COUNT(*) FROM ({sql})", p).fetchone()[0]
    rs = db.rows(conn, sql + f" ORDER BY {sort} LIMIT ? OFFSET ?", p + [limit, offset])
    _group_related(rs)
    return rs, total


def _group_related(rs: list[dict]) -> None:
    """Mark notices that share a solicitation number (presolicitation + solicitation + amendments)."""
    by_sol: dict[str, list[dict]] = {}
    for r in rs:
        sol = (r.get("solicitation_number") or "").strip().upper()
        if sol:
            by_sol.setdefault(sol, []).append(r)
    for group in by_sol.values():
        for r in group:
            r["related_count"] = len(group) - 1


def opportunity_detail(conn, nid: str) -> dict | None:
    o = store.get(conn, nid)
    if not o:
        return None
    o["sources"] = db.jload(o["sources"], [])
    o["raw"] = db.jload(o.get("raw_json"), None)
    o["attachments"] = db.rows(conn, "SELECT * FROM attachments WHERE notice_id=? ORDER BY id", (nid,))
    o["revisions"] = [{**r, "changes": db.jload(r["changes"], {})} for r in
                      db.rows(conn, "SELECT * FROM revisions WHERE notice_id=? ORDER BY id DESC", (nid,))]
    deep = evaluation.latest_deep(conn, nid)
    o["deep"] = {**deep, "result": db.jload(deep["result_json"], {})} if deep else None
    scr = db.row(conn, "SELECT * FROM analyses WHERE notice_id=? AND level='screen' ORDER BY id DESC LIMIT 1", (nid,))
    o["screen"] = {**scr, "result": db.jload(scr["result_json"], {})} if scr else None
    o["decision"] = db.row(conn, "SELECT * FROM decisions WHERE notice_id=?", (nid,))
    o["decision_history"] = db.rows(conn, "SELECT * FROM decision_history WHERE notice_id=? ORDER BY id DESC", (nid,))
    o["found_by"] = db.rows(conn, """SELECT r.run_id, r.channels, r.prescore, r.prescore_detail, r.screen_score, r.stage, r.included, r.reason,
                                     ru.started_at, ru.profile_id, p.name profile_name
                                     FROM run_results r JOIN runs ru ON ru.id=r.run_id LEFT JOIN profiles p ON p.id=ru.profile_id
                                     WHERE r.notice_id=? ORDER BY r.run_id DESC LIMIT 20""", (nid,))
    for f in o["found_by"]:
        f["prescore_detail"] = db.jload(f["prescore_detail"], {})
        f["channels"] = db.jload(f["channels"], [])
    if o.get("solicitation_number"):
        o["related"] = db.rows(conn, "SELECT notice_id, title, notice_type, posted_date FROM opportunities WHERE solicitation_number=? AND notice_id<>?",
                               (o["solicitation_number"], nid))
    else:
        o["related"] = []
    return o


def mark_seen(conn, nid: str) -> None:
    with db.tx(conn):
        conn.execute("UPDATE opportunities SET user_seen=1, change_flag=0 WHERE notice_id=?", (nid,))


# ---------------------------------------------------------------- decisions

def set_decision(conn, nid: str, *, decision: str | None = None, reason: str | None = None, note: str | None = None,
                 saved: bool | None = None) -> None:
    if decision not in (None, "", *DECISIONS):
        raise ValueError("decision must be pursue, investigate or skip")
    cur = db.row(conn, "SELECT * FROM decisions WHERE notice_id=?", (nid,)) or {}
    new = {"decision": cur.get("decision"), "reason": cur.get("reason"), "note": cur.get("note"), "saved": cur.get("saved", 0)}
    if decision is not None:
        new["decision"] = decision or None
        new["reason"] = reason if reason is not None else (cur.get("reason") if decision == cur.get("decision") else None)
    elif reason is not None:
        new["reason"] = reason
    if note is not None:
        new["note"] = note
    if saved is not None:
        new["saved"] = 1 if saved else 0
    now = db.now_iso()
    with db.tx(conn):
        for k in ("decision", "reason", "note", "saved"):
            if str(cur.get(k) or "") != str(new[k] or ""):
                conn.execute("INSERT INTO decision_history(notice_id, field, old_value, new_value, changed_at) VALUES (?,?,?,?,?)",
                             (nid, k, cur.get(k), new[k], now))
        conn.execute("INSERT INTO decisions(notice_id, decision, reason, note, saved, updated_at) VALUES (?,?,?,?,?,?) "
                     "ON CONFLICT(notice_id) DO UPDATE SET decision=excluded.decision, reason=excluded.reason, note=excluded.note, "
                     "saved=excluded.saved, updated_at=excluded.updated_at",
                     (nid, new["decision"], new["reason"], new["note"], new["saved"], now))
    if decision in DECISIONS:
        learning.record_decision(conn, nid, decision, new["reason"])


# ---------------------------------------------------------------- review queue (BR-022)

def review_queue(conn, synthetic: bool = False, limit: int | None = None) -> dict:
    """The open notices most likely to be good fits that Karl hasn't marked yet.

    Pool: anything a search scored, plus catalog notices matching what Good marks have in common
    (or, before any marks, Outshaped's capability words). Each is ranked by its latest search pre-score
    (or a general capability pre-score) plus the learned-fit adjustment.
    """
    limit = limit or settings.get("review_batch")
    model = fitmodel.train(conn, synthetic=synthetic)
    today = date.today().isoformat()
    base_where = ("o.is_synthetic=? AND COALESCE(o.active,'Yes')='Yes' AND (COALESCE(o.response_deadline,'')='' "
                  "OR substr(o.response_deadline,1,10) >= ?) AND NOT EXISTS (SELECT 1 FROM decisions d "
                  "WHERE d.notice_id=o.notice_id AND d.decision IS NOT NULL)")
    bp = [1 if synthetic else 0, today]
    latest = {r[0]: r[1] for r in conn.execute(
        f"""SELECT rr.notice_id, rr.prescore FROM run_results rr
            JOIN (SELECT notice_id, MAX(run_id) mr FROM run_results GROUP BY notice_id) z
              ON rr.notice_id=z.notice_id AND rr.run_id=z.mr
            JOIN opportunities o ON o.notice_id=rr.notice_id
            WHERE rr.prescore IS NOT NULL AND {base_where}
            ORDER BY rr.prescore DESC LIMIT 300""", bp)}
    pool = set(latest)
    words = []
    if model.ready:
        pos, _ = fitmodel.top_signals(model, 40)
        words = [s["feature"].split(":", 1)[1] for s in pos if s["feature"][:2] in ("t:", "d:")][:15]
        codes = [s["feature"] for s in pos if s["feature"].startswith(("naics:", "psc:"))][:10]
        for c in codes:
            col, val = c.split(":", 1)
            pool |= {r[0] for r in conn.execute(f"SELECT o.notice_id FROM opportunities o WHERE o.{col}=? AND {base_where} "
                                                 "ORDER BY o.posted_date DESC LIMIT 60", [val, *bp])}
    if len(pool) < 100 or not words:
        words += [w for w in lexicon.CAPABILITY_TERMS if " " not in w and "-" not in w][:25]
    for w in dict.fromkeys(words):
        expr = retrieval.fts_expr(w)
        if not expr:
            continue
        try:
            pool |= {r[0] for r in conn.execute(
                f"SELECT o.notice_id FROM opp_fts JOIN opportunities o ON o.rowid=opp_fts.rowid WHERE opp_fts MATCH ? "
                f"AND {base_where} ORDER BY bm25(opp_fts, 0, 8.0, 1.0, 0.7) LIMIT 25", [expr, *bp])}
        except Exception:
            continue
    prefs = profile.active_preferences(conn)
    ranked = []
    for nid in pool:
        o = store.get(conn, nid)
        if not o:
            continue
        if nid in latest:
            base, why = latest[nid], "search pre-score"
            detail = {}
        else:
            base, detail = scoring.prescore(o, {}, lexicon.CAPABILITY_TERMS, prefs)
            why = "capability words"
        delta, learned = fitmodel.adjustment(model, o)
        ranked.append({"o": o, "score": round(max(0.0, min(100.0, base + delta)), 1), "base": base, "base_why": why,
                       "learned": learned, "terms": (detail.get("text_terms") or [])[:6], "poor": detail.get("poor_fit") or []})
    ranked.sort(key=lambda r: -r["score"])
    return {"items": ranked[:limit], "pool": len(pool), "model": model}


# ---------------------------------------------------------------- dashboard

def dashboard(conn) -> dict:
    base = {"synthetic": False, "hide_expired": True}
    days = settings.get("summary_deadline_days")
    new, n_new = query_results(conn, {**base, "seen": "new"}, limit=10)
    top, _ = query_results(conn, {**base, "min_score": 50}, limit=10)
    soon, _ = query_results(conn, {**base, "deadline_within": days, "sort": "deadline"}, limit=15)
    soon = [r for r in soon if (r["decision"] in ("pursue", "investigate")) or (r["score"] or 0) >= 50]
    pursue, _ = query_results(conn, {**base, "decision": "pursue", "sort": "deadline"}, limit=20)
    investigate, _ = query_results(conn, {**base, "decision": "investigate", "sort": "deadline"}, limit=20)
    changes = db.rows(conn, """SELECT r.notice_id, r.detected_at, r.changes, o.title FROM revisions r JOIN opportunities o USING(notice_id)
                               WHERE r.significant=1 AND o.is_synthetic=0 AND (
                                 r.notice_id IN (SELECT notice_id FROM decisions WHERE decision IN ('pursue','investigate') OR saved=1)
                                 OR r.notice_id IN (SELECT notice_id FROM analyses))
                               ORDER BY r.id DESC LIMIT 15""")
    for c in changes:
        c["changes"] = db.jload(c["changes"], {})
    runs = db.rows(conn, """SELECT ru.*, p.name profile_name FROM runs ru LEFT JOIN profiles p ON p.id=ru.profile_id
                            ORDER BY ru.id DESC LIMIT 8""")
    for r in runs:
        r["metrics"] = db.jload(r["metrics_json"], {})
    from .sam import bulk, http
    return {"new": new, "new_count": n_new, "top": top, "soon": soon, "pursue": pursue, "investigate": investigate,
            "changes": changes, "runs": runs, "bulk": bulk.last_import(conn),
            "api_today": http.usage_today("sam_api"), "api_limit": settings.get("api_daily_limit"),
            "deadline_days": days}


def run_detail(conn, rid: int) -> dict | None:
    r = db.row(conn, "SELECT ru.*, p.name profile_name FROM runs ru LEFT JOIN profiles p ON p.id=ru.profile_id WHERE ru.id=?", (rid,))
    if not r:
        return None
    r["metrics"] = db.jload(r["metrics_json"], {})
    r["limitations"] = db.jload(r["limitations_json"], [])
    r["errors"] = db.jload(r["errors_json"], [])
    r["log"] = db.jload(r["log_json"], [])
    r["plan"] = db.jload(r["plan_json"], {})
    r["filters"] = db.jload(r["filters_json"], {})
    r["queries"] = db.rows(conn, "SELECT * FROM run_queries WHERE run_id=? ORDER BY id", (rid,))
    r["stages"] = db.rows(conn, "SELECT stage, included, COUNT(*) n FROM run_results WHERE run_id=? GROUP BY stage, included", (rid,))
    r["ai_usage"] = db.row(conn, "SELECT COUNT(*) calls, SUM(input_tokens) inp, SUM(output_tokens) outp FROM ai_usage WHERE run_id=?", (rid,))
    return r


def run_candidates(conn, rid: int, included: int | None = None, limit: int = 300) -> list[dict]:
    """Every candidate in a run with how far it got and why (the 'why was/wasn't it included' view)."""
    where = "r.run_id=?"
    p: list = [rid]
    if included is not None:
        where += " AND r.included=?"
        p.append(included)
    rs = db.rows(conn, f"""SELECT r.*, o.title, o.naics, o.psc, o.notice_type FROM run_results r JOIN opportunities o USING(notice_id)
                          WHERE {where} ORDER BY COALESCE(r.screen_score, r.prescore) DESC LIMIT ?""", p + [limit])
    for x in rs:
        x["channels"] = db.jload(x["channels"], [])
        x["prescore_detail"] = db.jload(x["prescore_detail"], {})
    return rs


def opportunities_needing_reanalysis(conn) -> list[str]:
    """Significantly changed notices that were analyzed before the change."""
    return [r[0] for r in conn.execute("""SELECT o.notice_id FROM opportunities o JOIN analyses a ON a.notice_id=o.notice_id
                                          WHERE o.change_flag=1 GROUP BY o.notice_id HAVING MAX(a.created_at) < o.last_changed""")]


def describe_plan(plan: dict) -> dict:
    return planner.annotate_codes(plan)


def utcnow() -> datetime:
    return datetime.now(timezone.utc)
