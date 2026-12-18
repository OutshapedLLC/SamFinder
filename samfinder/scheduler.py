"""Daily automation that runs without the web app (or any AI desktop app) being open.

Windows Task Scheduler starts `scripts\\daily.cmd` once a day. That runs `python -m samfinder daily`:
  1. refresh the bulk extract, 2. sweep newly posted notices via the official API (if a key is set),
  3. index attachments of thin-description notices (no AI), 4. run every saved search set to Daily,
  5. re-screen tracked notices that changed significantly, 6. write the daily summary (and email it if set up),
  7. back up the database.
"""
from __future__ import annotations

import html
import logging
import shutil
import smtplib
import sqlite3
import subprocess
from datetime import date, datetime, timedelta
from email.message import EmailMessage
from pathlib import Path

from . import db, evaluation, indexer, paths, pipeline, planner, services, settings
from .sam import api as samapi
from .sam import bulk

log = logging.getLogger(__name__)

TASK_NAME = "SamFinder Daily"


def daily(conn=None) -> dict:
    conn = conn or db.get_conn()
    report: dict = {"started": db.now_iso(), "steps": []}

    def step(name, fn):
        try:
            res = fn()
            report["steps"].append({"step": name, "ok": True, "result": res})
        except Exception as e:  # each step is independent; failures are reported, not hidden
            log.exception("daily step %s failed", name)
            report["steps"].append({"step": name, "ok": False, "error": str(e)})

    step("bulk extract", lambda: _short(bulk.refresh_if_stale(conn, force=True)))
    if settings.get("api_enabled") and settings.get_secret("sam_api_key"):
        step("API sweep", lambda: {k: v for k, v in samapi.sweep_recent(conn, settings.get("api_sweep_days")).items() if k != "ids"})
    step("attachment indexing", lambda: {k: v for k, v in indexer.run(conn).items() if k != "limitations"})
    for p in services.list_profiles(conn):
        if p["schedule"] == "daily":
            step(f"saved search: {p['name']}", lambda p=p: _run_profile(conn, p))
    step("re-screen changed", lambda: _rescreen_changed(conn))
    step("summary", lambda: build_summary(conn))
    step("backup", lambda: str(backup(conn)))
    report["finished"] = db.now_iso()
    return report


def _short(r):
    return {k: v for k, v in (r or {}).items() if k != "skipped"} if r else "up to date"


def _run_profile(conn, p) -> dict:
    plan = p["plan"] or planner.make_plan(p["description"])
    if not p["plan"]:
        services.save_profile(conn, pid=p["id"], name=p["name"], description=p["description"], plan=plan,
                              filters=p["filters"], schedule=p["schedule"])
    rid = pipeline.execute(conn, description=p["description"], plan=plan, filters=p["filters"], profile_id=p["id"], trigger="scheduled")
    return {"run_id": rid, "metrics": db.jload(db.row(conn, "SELECT metrics_json FROM runs WHERE id=?", (rid,))["metrics_json"], {})}


def _rescreen_changed(conn) -> dict:
    from . import ai
    if not settings.get("reanalyze_on_change") or not ai.available():
        return {"skipped": "AI not configured or re-analysis off"}
    ids = services.opportunities_needing_reanalysis(conn)[:20]
    done = 0
    for nid in ids:
        a = evaluation.latest_deep(conn, nid)
        if a:
            evaluation.deep(conn, nid, plan_terms=[], run_id=None, profile_id=None, limitations=[], force=True)
            done += 1
    return {"changed": len(ids), "reanalyzed": done}


# ---------------------------------------------------------------- summary

def summary_items(conn) -> dict:
    since = (datetime.utcnow() - timedelta(days=1, hours=2)).isoformat()
    base = {"synthetic": False, "hide_expired": True}
    out = {}
    if settings.get("summary_include_new"):
        rs, _ = services.query_results(conn, {**base, "seen": "new", "min_score": settings.get("summary_min_score")}, limit=40)
        out["New opportunities scoring %.0f+" % settings.get("summary_min_score")] = rs
    if settings.get("summary_include_deadlines"):
        rs, _ = services.query_results(conn, {**base, "deadline_within": settings.get("summary_deadline_days"), "sort": "deadline"}, limit=40)
        out["Pursue / Investigate with deadlines soon"] = [r for r in rs if r["decision"] in ("pursue", "investigate")]
    if settings.get("summary_include_changes"):
        out["Significant changes (tracked opportunities)"] = db.rows(conn, """
            SELECT DISTINCT o.notice_id, o.title, o.response_deadline, o.department, o.subtier FROM revisions r JOIN opportunities o USING(notice_id)
            WHERE r.significant=1 AND r.detected_at >= ? AND o.is_synthetic=0 AND (
              o.notice_id IN (SELECT notice_id FROM decisions WHERE decision IN ('pursue','investigate') OR saved=1)
              OR o.notice_id IN (SELECT notice_id FROM analyses WHERE level='deep'))""", (since,))
    return out


def build_summary(conn, port: int | None = None) -> dict:
    paths.ensure_dirs()
    port = port or settings.get("web_port")
    sections = summary_items(conn)
    n = sum(len(v) for v in sections.values())
    parts = [f"<h1>SamFinder daily summary — {date.today().isoformat()}</h1>"]
    for title, items in sections.items():
        parts.append(f"<h2>{html.escape(title)} ({len(items)})</h2>")
        if not items:
            parts.append("<p>None.</p>")
            continue
        parts.append("<ul>")
        for r in items:
            score = f"{r['score']:.0f} " if r.get("score") is not None else ""
            dl = (r.get("response_deadline") or "")[:10]
            parts.append(f"<li><b>{score}</b><a href='http://127.0.0.1:{port}/opp/{r['notice_id']}'>{html.escape(r['title'] or '')}</a>"
                         f" — {html.escape(r.get('subtier') or r.get('department') or '')}"
                         + (f" — due {dl}" if dl else "") + f" — <a href='https://sam.gov/opp/{r['notice_id']}/view'>SAM.gov</a></li>")
        parts.append("</ul>")
    body = "<html><body style='font-family:Segoe UI,Arial,sans-serif'>" + "\n".join(parts) + "</body></html>"
    path = paths.REPORT_DIR / f"summary-{date.today().isoformat()}.html"
    path.write_text(body, encoding="utf-8")
    emailed, err = 0, None
    if settings.get("smtp_enabled"):
        try:
            _email(body, n)
            emailed = 1
        except Exception as e:
            err = str(e)
    with db.tx(conn):
        conn.execute("INSERT INTO summaries(created_at, path, items, emailed, error) VALUES (?,?,?,?,?)",
                     (db.now_iso(), str(path), n, emailed, err))
    return {"path": str(path), "items": n, "emailed": bool(emailed), "error": err}


def _email(body: str, n: int) -> None:
    msg = EmailMessage()
    msg["Subject"] = f"SamFinder: {n} items for {date.today().isoformat()}"
    msg["From"] = settings.get("smtp_user")
    msg["To"] = settings.get("smtp_to")
    msg.set_content("HTML summary attached.")
    msg.add_alternative(body, subtype="html")
    with smtplib.SMTP(settings.get("smtp_host"), settings.get("smtp_port"), timeout=60) as s:
        s.starttls()
        pw = settings.get_secret("smtp_password")
        if pw:
            s.login(settings.get("smtp_user"), pw)
        s.send_message(msg)


# ---------------------------------------------------------------- backups

def backup(conn=None) -> Path:
    """Consistent copy of the database using SQLite's online backup. Old backups are never deleted."""
    conn = conn or db.get_conn()
    paths.BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    target = paths.BACKUP_DIR / f"samfinder-{datetime.now():%Y%m%d-%H%M%S}.db"
    dest = sqlite3.connect(str(target))
    with dest:
        conn.backup(dest)
    dest.close()
    return target


# ---------------------------------------------------------------- Windows Task Scheduler

def daily_cmd_path() -> Path:
    return paths.APP_ROOT / "scripts" / "daily.cmd"


def install_task(time_hhmm: str | None = None) -> str:
    t = time_hhmm or settings.get("schedule_time")
    cmd = ["schtasks", "/Create", "/F", "/SC", "DAILY", "/ST", t, "/TN", TASK_NAME, "/TR", f'"{daily_cmd_path()}"']
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError((r.stderr or r.stdout).strip())
    return (r.stdout or "").strip()


def remove_task() -> str:
    r = subprocess.run(["schtasks", "/Delete", "/F", "/TN", TASK_NAME], capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError((r.stderr or r.stdout).strip())
    return (r.stdout or "").strip()


def task_status() -> str:
    if not shutil.which("schtasks"):
        return "Task Scheduler not available on this system."
    r = subprocess.run(["schtasks", "/Query", "/TN", TASK_NAME, "/FO", "LIST"], capture_output=True, text=True)
    if r.returncode != 0:
        return "Not installed."
    keep = [l for l in r.stdout.splitlines() if l.split(":")[0].strip() in ("Status", "Next Run Time", "Last Run Time", "Last Result")]
    return " | ".join(" ".join(l.split()) for l in keep) or "Installed."
