"""Local web interface (FastAPI + server-rendered Jinja templates). Presentation only: every rule,
score and query lives in the backend modules."""
from __future__ import annotations

import logging
import re
import threading
import webbrowser
from datetime import date
from pathlib import Path
from urllib.parse import urlencode

from fastapi import FastAPI, Form, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from .. import (ai, db, evaluation, export, fitmodel, indexer, learning, lexicon, paths, pipeline, planner, scheduler, services,
                reminders, settings, synthetic)
from ..sam import api as samapi
from ..sam import bulk, http
from . import jobs

log = logging.getLogger(__name__)
HERE = Path(__file__).resolve().parent
app = FastAPI(title="SamFinder", docs_url=None, redoc_url=None)
app.mount("/static", StaticFiles(directory=HERE / "static"), name="static")
tpl = Jinja2Templates(directory=HERE / "templates")

NOTICE_TYPES = samapi.NOTICE_TYPES
SEARCHABLE_TYPES = ["r", "p", "o", "k", "s", "i", "u", "g"]


def conn():
    return db.get_conn()


def d10(v):
    return (v or "")[:10]


def score_class(v):
    if v is None:
        return "s-none"
    return "s-high" if v >= 70 else "s-mid" if v >= 45 else "s-low"


def days_left(v):
    if not v:
        return None
    try:
        return (date.fromisoformat(v[:10]) - date.today()).days
    except ValueError:
        return None


def linkify(text: str):
    """Escape, then turn http(s) links into clickable links (reminder steps)."""
    from markupsafe import Markup, escape
    s = str(escape(text or ""))
    return Markup(re.sub(r"(https?://[^\s<]+[^\s<.,;:)])", r'<a href="\1" target="_blank" rel="noopener">\1</a>', s))


tpl.env.filters.update(d10=d10, score_class=score_class, days_left=days_left, linkify=linkify)
tpl.env.globals.update(NOTICE_TYPES=NOTICE_TYPES, CATEGORIES=evaluation.CATEGORIES, SET_ASIDES=samapi.SET_ASIDES,
                       REASONS=learning.DEFAULT_REASONS, urlencode=urlencode,
                       fit_label=fitmodel.label)


def render(request: Request, name: str, **ctx):
    ctx.setdefault("ai_on", ai.available())
    ctx.setdefault("synthetic_mode", False)
    return tpl.TemplateResponse(request, name, ctx)


# ---------------------------------------------------------------- dashboard

@app.get("/", response_class=HTMLResponse)
def dashboard(request: Request):
    data = services.dashboard(conn())
    return render(request, "dashboard.html", d=data, profiles=services.list_profiles(conn()),
                  secrets=settings.secret_status(), running=jobs.running(), reminders_due=reminders.due(conn()),
                  fit_ready=fitmodel.train(conn()).ready)


# ---------------------------------------------------------------- AI search

@app.get("/search", response_class=HTMLResponse)
def search_page(request: Request, profile: int | None = None):
    p = services.get_profile(conn(), profile) if profile else None
    runs = db.rows(conn(), """SELECT ru.id, ru.started_at, ru.status, ru.description, ru.trigger, ru.metrics_json, p.name profile_name
                              FROM runs ru LEFT JOIN profiles p ON p.id=ru.profile_id ORDER BY ru.id DESC LIMIT 25""")
    for r in runs:
        r["metrics"] = db.jload(r["metrics_json"], {})
    return render(request, "search.html", profile=p, profiles=services.list_profiles(conn()), runs=runs,
                  examples=synthetic.EXAMPLE_SEARCHES)


@app.post("/search/plan", response_class=HTMLResponse)
def search_plan(request: Request, description: str = Form(...), profile_id: str = Form("")):
    try:
        plan = planner.make_plan(description)
    except ValueError as e:
        return render(request, "message.html", title="Search", message=str(e))
    planner.annotate_codes(plan, conn())
    p = services.get_profile(conn(), int(profile_id)) if profile_id else None
    return render(request, "plan.html", plan=plan, description=description, profile=p,
                  filters=(p or {}).get("filters") or {}, today=date.today().isoformat())


@app.get("/profiles/{pid}/edit", response_class=HTMLResponse)
def profile_edit(request: Request, pid: int):
    p = services.get_profile(conn(), pid)
    if not p:
        raise HTTPException(404)
    plan = p["plan"] or planner.make_plan(p["description"])
    planner.annotate_codes(plan, conn())
    return render(request, "plan.html", plan=plan, description=p["description"], profile=p, filters=p["filters"],
                  today=date.today().isoformat())


def _lines(s: str) -> list[str]:
    return [x.strip() for x in (s or "").replace("\r", "").split("\n") if x.strip()]


def _pairs(s: str, keys: list[str]) -> list[dict]:
    out = []
    for line in _lines(s):
        parts = [p.strip() for p in line.split("|")]
        item = {k: (parts[i] if i < len(parts) else "") for i, k in enumerate(keys)}
        if not item.get("source"):
            item["source"] = "user"
        out.append(item)
    return out


def plan_from_form(form) -> dict:
    plan = planner.empty_plan(form.get("description", ""))
    plan.update(
        interpretation=form.get("interpretation", ""),
        object_types=_lines(form.get("object_types")),
        related_terms=_pairs(form.get("related_terms"), ["term", "why", "source"]),
        materials=_lines(form.get("materials")),
        processes=_lines(form.get("processes")),
        queries=_pairs(form.get("queries"), ["text", "why", "source"]),
        naics=_pairs(form.get("naics"), ["code", "title", "why", "source"]),
        psc=_pairs(form.get("psc"), ["code", "title", "why", "source"]),
        notice_types=form.getlist("notice_types") or ["r", "p", "o", "k", "s", "i"],
        include_broader=bool(form.get("include_broader")),
        broader_categories=_lines(form.get("broader_categories")),
        document_focus=_lines(form.get("document_focus")),
        exclude_terms=_lines(form.get("plan_exclude_terms")),
        assumptions=_lines(form.get("assumptions")),
        planner=form.get("planner", "user"),
        planner_notes=_lines(form.get("planner_notes")),
    )
    try:
        lo, hi = float(form.get("dim_min") or 0), float(form.get("dim_max") or 0)
    except ValueError:
        lo = hi = 0
    if lo or hi:
        plan["dimensions"] = {"min_in": lo or hi, "max_in": hi or lo, "notes": form.get("dim_notes", "")}
        plan["dimension_terms"] = lexicon.dimension_terms(lo or hi, hi or lo)
    return plan


def filters_from_form(form) -> dict:
    csv = lambda k: [x.strip() for x in (form.get(k) or "").replace(";", ",").split(",") if x.strip()]  # noqa: E731
    f = {
        "status": form.get("status", "active"),
        "posted_from": form.get("posted_from") or None, "posted_to": form.get("posted_to") or None,
        "deadline_from": form.get("deadline_from") or None, "deadline_to": form.get("deadline_to") or None,
        "department": form.get("department") or None, "agency": form.get("agency") or None,
        "naics": csv("f_naics"), "psc": csv("f_psc"), "states": [s.upper() for s in csv("states")],
        "set_aside": form.getlist("set_aside"),
        "include_terms": _lines(form.get("include_terms")), "exclude_terms": _lines(form.get("exclude_terms")),
        "synthetic": bool(form.get("synthetic")),
    }
    return {k: v for k, v in f.items() if v not in (None, [], "")} | {"status": f["status"]}


@app.post("/search/run")
async def search_run(request: Request):
    form = await request.form()
    plan = plan_from_form(form)
    filters = filters_from_form(form)
    description = form.get("description", "")
    action = form.get("action", "run")
    pid = int(form["profile_id"]) if form.get("profile_id") else None
    if action in ("save", "save_run"):
        name = (form.get("profile_name") or "").strip() or description[:60]
        pid = services.save_profile(conn(), pid=pid, name=name, description=description, plan=plan, filters=filters,
                                    schedule=form.get("schedule", "manual"))
        if action == "save":
            return RedirectResponse(f"/search?profile={pid}", status_code=303)
    jid = jobs.start("search", _run_search, description=description, plan=plan, filters=filters, profile_id=pid)
    return RedirectResponse(f"/jobs/{jid}", status_code=303)


def _run_search(*, description, plan, filters, profile_id, progress):
    rid = pipeline.execute(db.get_conn(), description=description, plan=plan, filters=filters, profile_id=profile_id,
                           progress=progress)
    return {"redirect": f"/runs/{rid}"}


@app.post("/profiles/{pid}/run")
def profile_run(pid: int):
    p = services.get_profile(conn(), pid)
    if not p:
        raise HTTPException(404)
    plan = p["plan"] or planner.make_plan(p["description"])
    jid = jobs.start("search", _run_search, description=p["description"], plan=plan, filters=p["filters"], profile_id=pid)
    return RedirectResponse(f"/jobs/{jid}", status_code=303)


@app.post("/profiles/{pid}/archive")
def profile_archive(pid: int):
    services.archive_profile(conn(), pid, True)
    return RedirectResponse("/search", status_code=303)


# ---------------------------------------------------------------- jobs

@app.get("/jobs/{jid}", response_class=HTMLResponse)
def job_page(request: Request, jid: str):
    j = jobs.get(jid)
    if not j:
        return RedirectResponse("/", status_code=303)
    return render(request, "job.html", job=j)


@app.get("/api/jobs/{jid}")
def job_api(jid: str):
    j = jobs.get(jid)
    if not j:
        return JSONResponse({"status": "missing"})
    return JSONResponse({k: j.get(k) for k in ("status", "message", "result", "error")}, headers={"Cache-Control": "no-store"})


# ---------------------------------------------------------------- runs (transparency)

@app.get("/runs/{rid}", response_class=HTMLResponse)
def run_page(request: Request, rid: int, show: str = "included"):
    r = services.run_detail(conn(), rid)
    if not r:
        raise HTTPException(404)
    inc = 1 if show == "included" else 0 if show == "excluded" else None
    cands = services.run_candidates(conn(), rid, inc, limit=400)
    return render(request, "run.html", r=r, cands=cands, show=show)


# ---------------------------------------------------------------- results

RESULT_KEYS = ["q", "min_score", "min_confidence", "category", "material", "process", "object_type", "delivery", "prime",
               "subcontract", "min_value", "agency", "state", "deadline_within", "notice_type", "naics", "psc", "seen",
               "changed", "decision", "analysis", "profile_id", "run_id", "sort", "synthetic", "show_expired"]


def _result_filters(request: Request) -> dict:
    qp = request.query_params
    f = {k: qp.get(k) for k in RESULT_KEYS if qp.get(k) not in (None, "")}
    f["synthetic"] = qp.get("synthetic") == "1"
    f["hide_expired"] = qp.get("show_expired") != "1"
    return f


@app.get("/results", response_class=HTMLResponse)
def results(request: Request, page: int = 1):
    f = _result_filters(request)
    per = 100
    rs, total = services.query_results(conn(), f, limit=per, offset=(page - 1) * per)
    saved = db.rows(conn(), "SELECT * FROM saved_filters ORDER BY name")
    qs = {k: v for k, v in request.query_params.items() if k != "page"}
    return render(request, "results.html", rows=rs, total=total, f=f, qp=request.query_params, qs=urlencode(qs), page=page,
                  per=per, saved=saved, profiles=services.list_profiles(conn()), synthetic_mode=f["synthetic"])


@app.post("/results/save-filter")
async def save_filter(request: Request):
    form = await request.form()
    name = (form.get("name") or "").strip()
    if name:
        with db.tx(conn()):
            conn().execute("INSERT INTO saved_filters(name, filters_json, created_at) VALUES (?,?,?) "
                           "ON CONFLICT(name) DO UPDATE SET filters_json=excluded.filters_json",
                           (name, form.get("qs") or "", db.now_iso()))
    return RedirectResponse("/results?" + (form.get("qs") or ""), status_code=303)


@app.post("/results/delete-filter/{fid}")
def delete_filter(fid: int):
    with db.tx(conn()):
        conn().execute("DELETE FROM saved_filters WHERE id=?", (fid,))
    return RedirectResponse("/results", status_code=303)


@app.get("/results/export.csv")
def export_csv(request: Request):
    data = export.to_csv(conn(), _result_filters(request))
    return Response(data, media_type="text/csv",
                    headers={"Content-Disposition": f"attachment; filename=samfinder-{date.today()}.csv"})


@app.get("/results/export.xlsx")
def export_xlsx(request: Request):
    data = export.to_xlsx(conn(), _result_filters(request))
    return Response(data, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": f"attachment; filename=samfinder-{date.today()}.xlsx"})


# ---------------------------------------------------------------- opportunity detail

@app.get("/opp/{nid}", response_class=HTMLResponse)
def opp_page(request: Request, nid: str):
    o = services.opportunity_detail(conn(), nid)
    if not o:
        raise HTTPException(404)
    services.mark_seen(conn(), nid)
    return render(request, "opp.html", o=o, synthetic_mode=bool(o["is_synthetic"]))


@app.post("/opp/{nid}/decision")
async def opp_decision(request: Request, nid: str):
    form = await request.form()
    kw = {}
    if "decision" in form:
        kw["decision"] = form.get("decision") or ""
        kw["reason"] = form.get("reason") or None
    if "note" in form:
        kw["note"] = form.get("note")
    if "saved" in form:
        kw["saved"] = form.get("saved") == "1"
    services.set_decision(conn(), nid, **kw)
    return RedirectResponse(f"/opp/{nid}", status_code=303)


@app.post("/opp/{nid}/reanalyze")
def opp_reanalyze(nid: str):
    if not ai.available():
        raise HTTPException(400, "Configure an AI provider in Settings first.")
    jid = jobs.start("reanalyze", _reanalyze, nid=nid)
    return RedirectResponse(f"/jobs/{jid}", status_code=303)


def _reanalyze(*, nid, progress):
    progress("Reading attachments and analyzing...")
    c = db.get_conn()
    o = services.opportunity_detail(c, nid)
    last_run = next((f for f in o["found_by"]), None)
    terms = []
    if last_run:
        plan = db.jload(db.row(c, "SELECT plan_json FROM runs WHERE id=?", (last_run["run_id"],))["plan_json"], {})
        terms = planner.plan_terms(plan)
    lim: list = []
    evaluation.deep(c, nid, plan_terms=terms, run_id=None, profile_id=None, limitations=lim, force=True)
    return {"redirect": f"/opp/{nid}", "limitations": lim}


@app.get("/opp/{nid}/file/{att_id}")
def opp_file(nid: str, att_id: int):
    a = db.row(conn(), "SELECT * FROM attachments WHERE id=? AND notice_id=?", (att_id, nid))
    if not a or not a["text_path"]:
        raise HTTPException(404)
    original = Path(a["text_path"][:-4]) if a["text_path"].endswith(".txt") else None
    if original and original.exists() and paths.ATTACH_DIR in original.resolve().parents:
        return FileResponse(original, filename=original.name)
    raise HTTPException(404)


@app.get("/opp/{nid}/text/{att_id}", response_class=HTMLResponse)
def opp_text(request: Request, nid: str, att_id: int):
    a = db.row(conn(), "SELECT * FROM attachments WHERE id=? AND notice_id=?", (att_id, nid))
    if not a or not a["text_path"] or not Path(a["text_path"]).exists():
        raise HTTPException(404)
    return render(request, "text.html", a=a, text=Path(a["text_path"]).read_text(encoding="utf-8", errors="replace"), nid=nid)


# ---------------------------------------------------------------- learning

@app.get("/learning", response_class=HTMLResponse)
def learning_page(request: Request, msg: str = ""):
    decided = db.rows(conn(), """SELECT d.*, o.title FROM decisions d JOIN opportunities o USING(notice_id)
                                 WHERE d.decision IS NOT NULL ORDER BY d.updated_at DESC LIMIT 100""")
    model = fitmodel.train(conn())
    pos, neg = fitmodel.top_signals(model)
    return render(request, "learning.html", prefs=learning.list_preferences(conn()), decided=decided, msg=msg,
                  model=model, pos=pos, neg=neg, settings_need=settings.get("fit_min_marks_each"),
                  fit_weight=settings.get("fit_weight"))


@app.post("/learning/ignore")
async def learning_ignore(request: Request):
    form = await request.form()
    f = (form.get("feature") or "").strip()
    if f:
        learning.ignore_feature(conn(), f)
    return RedirectResponse(f"/learning?msg=Ignoring {fitmodel.label(f)} from now on (undo below)", status_code=303)


# ---------------------------------------------------------------- review (Good / Bad marks)

@app.get("/review", response_class=HTMLResponse)
def review_page(request: Request, synthetic: int = 0, msg: str = "", rule: str = ""):
    q = services.review_queue(conn(), synthetic=bool(synthetic))
    suggestion = learning.rule_suggestion(conn(), rule) if rule else None
    title = (db.row(conn(), "SELECT title FROM opportunities WHERE notice_id=?", (rule,)) or {}).get("title") if suggestion else None
    return render(request, "review.html", q=q, synthetic=synthetic, msg=msg, synthetic_mode=bool(synthetic),
                  need=settings.get("fit_min_marks_each"), settings_full=settings.get("fit_full_strength_marks"),
                  suggestion=suggestion, suggestion_title=title)


@app.post("/review/mark")
async def review_mark(request: Request):
    form = await request.form()
    nid, decision = form.get("notice_id"), form.get("decision")
    if decision not in services.DECISIONS:
        raise HTTPException(400)
    reason = (form.get("reason_other") or "").strip() or (form.get("reason") or "").strip() or None
    services.set_decision(conn(), nid, decision=decision, reason=reason)
    label = {"pursue": "Good", "investigate": "Maybe", "skip": "Bad"}[decision]
    params = {"msg": f"Marked {label}. Thanks: the list below already uses it."}
    if form.get("synthetic") == "1":
        params["synthetic"] = "1"
    if (form.get("reason_other") or "").strip() and learning.rule_suggestion(conn(), nid):
        params["rule"] = nid
    return RedirectResponse("/review?" + urlencode(params), status_code=303)


@app.post("/review/rule")
async def review_rule(request: Request):
    """Save the rule the user approved from a typed reason (BR-024). Nothing is saved without this click."""
    form = await request.form()
    kind = form.get("kind")
    if kind not in ("term_boost", "term_penalty"):
        raise HTTPException(400)
    text = (form.get("text_other") or "").strip() or (form.get("text") or "").strip()
    params = {"synthetic": "1"} if form.get("synthetic") == "1" else {}
    try:
        weight = abs(float(form.get("weight") or settings.get("reason_rule_weight")))
        learning.save_preference(conn(), None, kind, text, weight, True, source="reason")
    except ValueError as e:
        params["msg"] = f"Rule not saved: {e}"
        return RedirectResponse("/review?" + urlencode(params), status_code=303)
    word = "raises" if kind == "term_boost" else "lowers"
    params["msg"] = f'Rule saved: "{text}" {word} a notice by {weight:g} points. Change or switch it off on the Learning page.'
    return RedirectResponse("/review?" + urlencode(params), status_code=303)


# ---------------------------------------------------------------- reminders

@app.get("/reminders", response_class=HTMLResponse)
def reminders_page(request: Request, msg: str = ""):
    return render(request, "reminders.html", items=reminders.list_all(conn(), include_closed=True), msg=msg)


@app.post("/reminders/save")
async def reminders_save(request: Request):
    form = await request.form()
    try:
        reminders.save(conn(), int(form["id"]) if form.get("id") else None, title=form.get("title", ""),
                       steps=form.get("steps", ""), due_on=form.get("due_on") or None,
                       repeat_days=int(form["repeat_days"]) if form.get("repeat_days") else None,
                       lead_days=int(form.get("lead_days") or 0), active=form.get("active", "1") == "1")
    except ValueError as e:
        return RedirectResponse(f"/reminders?msg={e}", status_code=303)
    return RedirectResponse("/reminders?msg=Reminder saved", status_code=303)


@app.post("/reminders/{rid}/done")
def reminders_done(rid: int):
    reminders.mark_done(conn(), rid)
    return RedirectResponse("/reminders?msg=Marked done", status_code=303)


@app.post("/learning/save")
async def learning_save(request: Request):
    form = await request.form()
    pid = int(form["id"]) if form.get("id") else None
    learning.save_preference(conn(), pid, form.get("kind", "guidance"), form.get("text", "").strip(),
                             float(form.get("weight") or 1), form.get("active") == "1")
    return RedirectResponse("/learning", status_code=303)


@app.post("/learning/{pid}/toggle")
def learning_toggle(pid: int):
    p = db.row(conn(), "SELECT active FROM preferences WHERE id=?", (pid,))
    if p:
        learning.set_active(conn(), pid, not p["active"])
    return RedirectResponse("/learning", status_code=303)


@app.post("/learning/suggest")
def learning_suggest():
    s = learning.suggest_terms(conn())
    return RedirectResponse(f"/learning?msg={len(s)} new suggestion(s)", status_code=303)


# ---------------------------------------------------------------- settings & maintenance

@app.get("/settings", response_class=HTMLResponse)
def settings_page(request: Request, msg: str = ""):
    return render(request, "settings.html", s=settings.all_settings(conn()), defs=settings.DEFAULTS,
                  secrets=settings.secret_status(), task=scheduler.task_status(), bulk=bulk.last_import(conn()),
                  bulk_age=bulk.age_hours(), api_today=http.usage_today("sam_api"), msg=msg,
                  summaries=db.rows(conn(), "SELECT * FROM summaries ORDER BY id DESC LIMIT 5"),
                  ai_usage=db.rows(conn(), """SELECT substr(at,1,10) day, purpose, model, COUNT(*) calls, SUM(input_tokens) inp,
                                             SUM(output_tokens) outp FROM ai_usage GROUP BY day, purpose, model ORDER BY day DESC LIMIT 20"""),
                  counts=db.row(conn(), """SELECT COUNT(*) total, SUM(is_synthetic) synth,
                                           SUM(CASE WHEN docs_indexed_at IS NOT NULL THEN 1 ELSE 0 END) docs_indexed FROM opportunities"""))


@app.post("/settings")
async def settings_save(request: Request):
    form = await request.form()
    changed = 0
    for key, (default, typ, _) in settings.DEFAULTS.items():
        if typ == "bool":
            if f"has_{key}" in form:
                settings.set_value(key, form.get(key) == "1", conn())
                changed += 1
        elif key in form:
            try:
                settings.set_value(key, form.get(key), conn())
                changed += 1
            except (ValueError, TypeError):
                return RedirectResponse(f"/settings?msg=Invalid value for {key}", status_code=303)
    return RedirectResponse("/settings?msg=Settings saved", status_code=303)


@app.post("/settings/secret")
async def settings_secret(request: Request):
    form = await request.form()
    name = form.get("name")
    if name not in settings.SECRET_NAMES:
        raise HTTPException(400)
    try:
        settings.set_secret(name, form.get("value") or None)
    except RuntimeError as e:
        return RedirectResponse(f"/settings?msg={e}", status_code=303)
    if form.get("value"):
        reminders.mark_done_by_key(conn(), name)  # e.g. a new SAM.gov key restarts its 90-day reminder
    return RedirectResponse("/settings?msg=" + ("Key saved to Windows Credential Manager" if form.get("value") else "Key removed"),
                            status_code=303)


@app.post("/settings/test-ai")
def settings_test_ai():
    try:
        r = ai.complete_json(purpose="test", system="Reply with JSON.", user='Return {"ok": true}.',
                             schema={"type": "object", "additionalProperties": False, "required": ["ok"],
                                     "properties": {"ok": {"type": "boolean"}}},
                             model=settings.get("ai_screen_model"), effort="low", max_tokens=200, cache_system=False)
        msg = f"AI OK: {r.provider} / {r.model}"
    except Exception as e:
        msg = f"AI test failed: {e}"
    return RedirectResponse(f"/settings?msg={msg}", status_code=303)


@app.post("/settings/test-sam")
def settings_test_sam():
    from datetime import timedelta
    try:
        n = 0
        for _ in samapi.search(posted_from=date.today() - timedelta(days=1), posted_to=date.today(), max_records=1, page_size=1):
            n += 1
        msg = f"SAM.gov API key works ({http.usage_today('sam_api')} calls used today)."
    except Exception as e:
        msg = f"SAM.gov API test failed: {e}"
    return RedirectResponse(f"/settings?msg={msg}", status_code=303)


@app.post("/settings/task")
async def settings_task(request: Request):
    form = await request.form()
    try:
        out = scheduler.install_task() if form.get("op") == "install" else scheduler.remove_task()
        msg = out or "Done"
    except Exception as e:
        msg = f"Task Scheduler: {e}"
    return RedirectResponse(f"/settings?msg={msg}", status_code=303)


def _job_bulk(progress):
    progress("Downloading the SAM.gov extract (~230 MB)...")
    bulk.download(progress=lambda got, total: progress(f"Downloading... {got >> 20} / {total >> 20} MB"))
    progress("Importing...")
    r = bulk.import_csv(conn=db.get_conn(), progress=lambda n: progress(f"Importing... {n:,} rows read"))
    return {"redirect": "/settings?msg=" + f"Imported {r.get('kept', 0):,} notices ({r.get('inserted', 0):,} new, {r.get('changed', 0):,} changed)"}


def _job_index(progress):
    s = indexer.run(db.get_conn(), progress=lambda i, n: progress(f"Indexed {i}/{n} notices"))
    return {"redirect": "/settings?msg=" + f"Indexed attachments of {s['notices']} notices ({s['attachments_ok']} files read)"}


def _job_daily(progress):
    progress("Running the daily automation now...")
    r = scheduler.daily(db.get_conn())
    bad = [s["step"] for s in r["steps"] if not s["ok"]]
    return {"redirect": "/settings?msg=" + ("Daily run finished" + (f" with errors in: {', '.join(bad)}" if bad else ""))}


@app.post("/settings/job/{kind}")
def settings_job(kind: str):
    fn = {"bulk": _job_bulk, "index": _job_index, "daily": _job_daily}.get(kind)
    if not fn:
        raise HTTPException(404)
    return RedirectResponse(f"/jobs/{jobs.start(kind, fn)}", status_code=303)


@app.post("/settings/synthetic")
def settings_synthetic():
    n = synthetic.load(conn())
    indexer.run(conn(), synthetic=True)
    return RedirectResponse(f"/settings?msg=Loaded {n} synthetic test opportunities (view them with Results → Synthetic test data)",
                            status_code=303)


@app.post("/settings/backup")
def settings_backup():
    p = scheduler.backup(conn())
    return RedirectResponse(f"/settings?msg=Backup written: {p.name}", status_code=303)


@app.post("/settings/summary")
def settings_summary():
    r = scheduler.build_summary(conn())
    return RedirectResponse(f"/summary/{Path(r['path']).name}", status_code=303)


@app.get("/summary/{name}", response_class=HTMLResponse)
def summary_file(name: str):
    p = paths.REPORT_DIR / Path(name).name
    if not p.exists():
        raise HTTPException(404)
    return HTMLResponse(p.read_text(encoding="utf-8"))


def serve(port: int | None = None, open_browser: bool = True) -> None:
    import uvicorn
    port = port or settings.get("web_port")
    if open_browser:
        threading.Timer(1.5, lambda: webbrowser.open(f"http://127.0.0.1:{port}/")).start()
    uvicorn.run(app, host="127.0.0.1", port=port, log_level="warning")
