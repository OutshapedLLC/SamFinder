"""Runs a search end to end and records everything needed to explain it.

Stage A  retrieval (remote + local, cheap)       -> candidates with channels
Stage B1 deterministic pre-score (free)          -> ranked; poor matches stop here
Stage B2 AI screening (cheap model, top N)       -> screen score
Stage C  attachments (only deep candidates)      -> document text
Stage D  deep evaluation (strong model, top K)   -> overall score + full assessment

Every candidate gets a run_results row saying how far it got and why it was or was not included.
"""
from __future__ import annotations

import logging
import traceback
from collections import Counter

from . import ai, db, evaluation, planner, profile, retrieval, scoring, settings, store, fitmodel
from .sam import bulk

log = logging.getLogger(__name__)


class Run:
    def __init__(self, conn, *, profile_id: int | None, trigger: str, description: str, plan: dict, filters: dict,
                 progress=None):
        self.conn = conn
        self.progress = progress
        self.profile_id = profile_id
        self.plan = plan
        self.filters = filters or {}
        self.description = description
        self.metrics: Counter = Counter()
        self.limitations: list[str] = []
        self.errors: list[str] = []
        self.log: list[str] = []
        with db.tx(conn):
            self.id = conn.execute(
                "INSERT INTO runs(profile_id, trigger, description, plan_json, filters_json, started_at) VALUES (?,?,?,?,?,?)",
                (profile_id, trigger, description, db.jdump(plan), db.jdump(filters), db.now_iso())).lastrowid

    def note(self, msg: str) -> None:
        log.info("run %s: %s", self.id, msg)
        self.log.append(f"{db.now_iso()[11:19]} {msg}")
        self.save()
        if self.progress:
            self.progress(msg)

    def log_query(self, channel, query, params, results, new, error):
        self.metrics["queries_" + channel] += 1
        if error:
            self.errors.append(f"{channel} '{query}': {error}")
        with db.tx(self.conn):
            self.conn.execute(
                "INSERT INTO run_queries(run_id, channel, query, params_json, results, new_records, error) VALUES (?,?,?,?,?,?,?)",
                (self.id, channel, query, db.jdump(params) if params else None, results, new, error))

    def save(self, status: str | None = None) -> None:
        with db.tx(self.conn):
            self.conn.execute(
                "UPDATE runs SET metrics_json=?, limitations_json=?, errors_json=?, log_json=?"
                + (", status=?, finished_at=?" if status else "") + " WHERE id=?",
                [db.jdump(dict(self.metrics)), db.jdump(self.limitations), db.jdump(self.errors), db.jdump(self.log)]
                + ([status, db.now_iso()] if status else []) + [self.id])


def execute(conn, *, description: str, plan: dict | None = None, filters: dict | None = None,
            profile_id: int | None = None, trigger: str = "manual", progress=None) -> int:
    """Run a search. Returns the run id. Never raises for partial failures; they are recorded."""
    filters = dict(filters or {})
    synthetic = bool(filters.get("synthetic"))
    if plan is None:
        plan = planner.make_plan(description)
    run = Run(conn, profile_id=profile_id, trigger=trigger, description=description, plan=plan, filters=filters,
              progress=progress)
    try:
        _execute(conn, run, synthetic)
        run.save("done" if not run.errors else "done_with_errors")
    except Exception as e:
        run.errors.append(f"Run failed: {e}")
        run.log.append(traceback.format_exc()[-2000:])
        run.save("failed")
    return run.id


def _execute(conn, run: Run, synthetic: bool) -> None:
    plan, filters = run.plan, run.filters
    names = retrieval.type_names_for(plan.get("notice_types"))
    if names:
        filters = dict(filters, notice_type_names=names)
    m = run.metrics
    queries = [q["text"] if isinstance(q, dict) else q for q in plan.get("queries", [])]
    m["queries_generated"] = len(queries)
    if plan.get("planner", "").startswith("lexicon"):
        run.limitations.append("Search plan built without AI (built-in lexicon only).")

    # ---------------- Stage A: retrieval
    candidates: dict[str, set] = {}
    if not synthetic:
        if settings.get("bulk_enabled"):
            run.note("Checking the SAM.gov bulk extract...")
            try:
                res = bulk.refresh_if_stale(conn)
                if res:
                    m["bulk_rows_imported"] = res.get("kept", 0)
                    m["bulk_new"] = res.get("inserted", 0)
                    m["bulk_changed"] = res.get("changed", 0)
            except Exception as e:
                run.errors.append(f"Bulk extract refresh failed: {e}")
                run.limitations.append("Bulk extract could not be refreshed; local search used the last good copy.")
            li = bulk.last_import(conn)
            if li:
                run.limitations.append(f"Local catalog from the SAM.gov extract imported {li['finished_at'] or li['started_at']} "
                                       f"({li['rows_kept']} notices; {li['rows_skipped']} skipped: award notices etc.).")
        else:
            run.limitations.append("Bulk extract switched off: descriptions are only available for notices fetched individually.")
        run.note("Searching SAM.gov (official API)...")
        for src in (retrieval.remote_api(conn, plan, settings.get("api_sweep_days"), settings.get("api_title_queries"),
                                         run.log_query, run.limitations)):
            for nid, ch in src.items():
                candidates.setdefault(nid, set()).update(ch)
    run.note("Searching the local catalog...")
    for src in (retrieval.local_fts(conn, queries + [t["term"] for t in plan.get("related_terms", [])[:40]],
                                    filters, 150, run.log_query),
                retrieval.local_codes(conn, plan, filters, 400, run.log_query)):
        for nid, ch in src.items():
            candidates.setdefault(nid, set()).update(ch)
    m["retrieved_total_hits"] = sum(len(v) for v in candidates.values())
    m["unique_candidates"] = len(candidates)
    m["duplicates_removed"] = m["retrieved_total_hits"] - m["unique_candidates"]

    # Remote hits must also pass the retrieval filters (they were fetched without them).
    where, params = retrieval.filter_sql(filters)
    allowed = set()
    ids = list(candidates)
    for i in range(0, len(ids), 500):
        chunk = ids[i:i + 500]
        allowed |= {r[0] for r in conn.execute(
            f"SELECT o.notice_id FROM opportunities o WHERE o.notice_id IN ({','.join('?' * len(chunk))}) AND {where}",
            [*chunk, *params])}
    m["filtered_out_by_search_filters"] = len(candidates) - len(allowed)

    # ---------------- Stage B1: deterministic pre-score
    run.note(f"Pre-scoring {len(allowed)} candidates...")
    terms = planner.plan_terms(plan)
    prefs = profile.active_preferences(conn)
    model = fitmodel.train(conn, synthetic=bool(filters.get("synthetic")))
    if model.ready and settings.get("fit_enabled"):
        run.note(f"Using what it learned from {model.n_good} Good and {model.n_bad} Bad marks...")
    excl = [t.strip() for t in (plan.get("exclude_terms") or []) + (filters.get("exclude_terms") or []) if t.strip()]
    incl = [t.strip() for t in (filters.get("include_terms") or []) if t.strip()]
    scored = []
    for nid in allowed:
        o = store.get(conn, nid)
        att = conn.execute("SELECT attachments FROM opp_fts WHERE rowid=(SELECT rowid FROM opportunities WHERE notice_id=?)", (nid,)).fetchone()
        att_text = att[0] if att else ""
        full = (o.get("title") or "") + "\n" + (o.get("description") or "") + "\n" + att_text
        hit_ex = scoring.text_has_any(full, excl)
        if hit_ex:
            _result(conn, run, nid, candidates[nid], None, None, "excluded", 0, f"Exclude term(s): {', '.join(hit_ex)}")
            m["excluded_by_terms"] += 1
            continue
        if incl and not scoring.text_has_any(full, incl):
            _result(conn, run, nid, candidates[nid], None, None, "excluded", 0, "None of the required include terms")
            m["excluded_by_terms"] += 1
            continue
        if not (o.get("description") or "").strip():
            m["incomplete_no_description"] += 1
        s, detail = scoring.prescore(o, plan, terms, prefs, att_text)
        delta, learned = fitmodel.adjustment(model, o)
        if learned:
            s = round(max(0.0, min(100.0, s + delta)), 1)
            detail["learned"] = learned
        scored.append((s, nid, o, detail))
    scored.sort(key=lambda x: -x[0])
    keep = scored[: settings.get("candidate_limit")]
    for s, nid, o, detail in scored[settings.get("candidate_limit"):]:
        _result(conn, run, nid, candidates[nid], s, detail, "prescore", 0, "Below the candidate limit after pre-scoring")
    m["prescored"] = len(scored)

    # ---------------- Stage B2: AI screening
    min_pre = settings.get("prescore_min")
    to_screen = [x for x in keep if x[0] >= min_pre][: settings.get("screen_limit")]
    screened: dict[str, dict] = {}
    if ai.available() and to_screen:
        run.note(f"AI screening {len(to_screen)} candidates...")
        screened = evaluation.screen(conn, [x[2] for x in to_screen], run.description or plan.get("description", ""),
                                     run.id, run.profile_id, run.errors)
        m["ai_screened"] = sum(1 for v in screened.values() if not v.get("cached"))
        m["ai_screen_cached"] = sum(1 for v in screened.values() if v.get("cached"))
        if len(keep) > len(to_screen):
            run.limitations.append(f"{len(keep) - len(to_screen)} lower pre-scored candidates were not AI-screened "
                                   f"(limit {settings.get('screen_limit')}, minimum pre-score {min_pre}).")
    elif not ai.available():
        run.limitations.append("No AI provider configured: results are ranked by the deterministic pre-score only (keyword/code evidence).")

    # ---------------- Stage C + D: documents and deep evaluation
    deep_ids: list[str] = []
    if ai.available():
        ranked = sorted(((v["score"], nid) for nid, v in screened.items()), reverse=True)
        deep_ids = [nid for sc, nid in ranked if sc >= settings.get("deep_threshold")][: settings.get("deep_limit")]
        skipped_deep = sum(1 for sc, _ in ranked if sc >= settings.get("deep_threshold")) - len(deep_ids)
        if skipped_deep > 0:
            run.limitations.append(f"{skipped_deep} promising candidates were not deep-analyzed this run (limit {settings.get('deep_limit')}). Use 'Reanalyze' on them.")
    deep_res: dict[str, dict] = {}
    for i, nid in enumerate(deep_ids):
        run.note(f"Deep analysis {i + 1}/{len(deep_ids)} (reading attachments)...")
        try:
            a = evaluation.deep(conn, nid, plan_terms=terms, run_id=run.id, profile_id=run.profile_id,
                                limitations=run.limitations)
            if a:
                deep_res[nid] = a
                m["deep_analyzed"] += 1
                if a["attachments_reviewed"]:
                    m["deep_with_attachments"] += 1
                else:
                    m["deep_description_only"] += 1
        except (ai.AIError, ai.AIUnavailable) as e:
            run.errors.append(f"Deep analysis of {nid} failed: {e}")
    if deep_ids:
        marks = ",".join("?" * len(deep_ids))
        for r in db.rows(conn, f"SELECT status, COUNT(*) n FROM attachments WHERE notice_id IN ({marks}) GROUP BY status", deep_ids):
            m[f"attachments_{r['status']}"] = r["n"]

    # ---------------- results
    inc_thr = settings.get("include_threshold")
    for s, nid, o, detail in keep:
        sc = screened.get(nid)
        dp = deep_res.get(nid)
        if dp:
            final, stage, why = dp["overall_score"], "deep", f"Deep analysis score {dp['overall_score']:.0f} ({dp['evidence_basis']})"
        elif sc:
            final, stage, why = sc["score"], "screened", f"AI screen {sc['score']:.0f}: {sc.get('reason') or ''}"
        else:
            final, stage = s, "prescore"
            why = (f"Pre-score {s:.0f} (not AI-screened)" if ai.available() else f"Pre-score {s:.0f} (no AI configured)")
            if s < min_pre:
                why = f"Pre-score {s:.0f} below minimum {min_pre:.0f}: weak keyword/code evidence"
        included = final >= inc_thr
        _result(conn, run, nid, candidates[nid], s, detail, stage, included, why, sc["score"] if sc else None)
        if included:
            m["included"] += 1
            if run.profile_id:
                _discover(conn, run, nid)
    from .sam import http
    m["sam_api_calls_today"] = http.usage_today("sam_api")
    run.note(f"Done: {m['included']} results from {m['unique_candidates']} candidates.")
    run.limitations.append("Coverage: the local catalog contains active notices from the SAM.gov extract plus anything fetched live. "
                           "Notices whose relevance is only visible in unread attachments can still be missed.")


def _result(conn, run, nid, channels, prescore, detail, stage, included, reason, screen_score=None):
    with db.tx(conn):
        conn.execute(
            "INSERT OR REPLACE INTO run_results(run_id, notice_id, channels, prescore, prescore_detail, screen_score, stage, included, reason) "
            "VALUES (?,?,?,?,?,?,?,?,?)",
            (run.id, nid, db.jdump(sorted(channels)), prescore, db.jdump(detail) if detail else None, screen_score,
             stage, 1 if included else 0, reason))


def _discover(conn, run, nid):
    with db.tx(conn):
        conn.execute(
            "INSERT INTO discoveries(profile_id, notice_id, first_run_id, first_seen, last_run_id) VALUES (?,?,?,?,?) "
            "ON CONFLICT(profile_id, notice_id) DO UPDATE SET last_run_id=excluded.last_run_id",
            (run.profile_id, nid, run.id, db.now_iso(), run.id))
