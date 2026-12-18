"""Reminders with short how-to steps (SAM.gov API key every 90 days, yearly registration renewal, ...).

Shown on the Dashboard once due (within each reminder's lead days); everything is editable on the Reminders page.
A reminder with `repeat_days` moves its due date forward when marked done; a one-time reminder is closed.
`auto_key` ties a reminder to an event the app sees itself (saving a new SAM.gov API key marks the key reminder done).
"""
from __future__ import annotations

from datetime import date, timedelta

from . import db


def _today() -> date:
    return date.today()


def list_all(conn, include_closed: bool = False) -> list[dict]:
    rs = db.rows(conn, "SELECT * FROM reminders " + ("" if include_closed else "WHERE active=1 ")
                 + "ORDER BY active DESC, COALESCE(due_on, '9999') , id")
    for r in rs:
        _decorate(r)
    return rs


def _decorate(r: dict) -> None:
    r["steps_list"] = [s.strip() for s in (r.get("steps") or "").splitlines() if s.strip()]
    if not r.get("due_on"):
        r["state"], r["days_left"] = "no_date", None
        return
    left = (date.fromisoformat(r["due_on"]) - _today()).days
    r["days_left"] = left
    r["state"] = "overdue" if left < 0 else "due" if left <= (r.get("lead_days") or 0) else "later"


def due(conn) -> list[dict]:
    """Reminders to show on the Dashboard: overdue or within their lead days."""
    return [r for r in list_all(conn) if r["state"] in ("overdue", "due")]


def mark_done(conn, rid: int, on: date | None = None) -> None:
    r = db.row(conn, "SELECT * FROM reminders WHERE id=?", (rid,))
    if not r:
        raise KeyError(rid)
    on = on or _today()
    with db.tx(conn):
        if r["repeat_days"]:
            conn.execute("UPDATE reminders SET last_done_on=?, due_on=?, updated_at=? WHERE id=?",
                         (on.isoformat(), (on + timedelta(days=r["repeat_days"])).isoformat(), db.now_iso(), rid))
        else:
            conn.execute("UPDATE reminders SET last_done_on=?, active=0, updated_at=? WHERE id=?",
                         (on.isoformat(), db.now_iso(), rid))


def mark_done_by_key(conn, auto_key: str) -> None:
    for r in db.rows(conn, "SELECT id FROM reminders WHERE auto_key=? AND active=1", (auto_key,)):
        mark_done(conn, r["id"])


def save(conn, rid: int | None, *, title: str, steps: str, due_on: str | None, repeat_days: int | None,
         lead_days: int, active: bool = True) -> int:
    if not title.strip():
        raise ValueError("A reminder needs a title.")
    if due_on:
        date.fromisoformat(due_on)  # validates
    vals = (title.strip(), steps.strip(), due_on or None, repeat_days or None, max(0, lead_days), 1 if active else 0, db.now_iso())
    with db.tx(conn):
        if rid:
            conn.execute("UPDATE reminders SET title=?, steps=?, due_on=?, repeat_days=?, lead_days=?, active=?, updated_at=? "
                         "WHERE id=?", (*vals, rid))
            return rid
        return conn.execute("INSERT INTO reminders(title, steps, due_on, repeat_days, lead_days, active, updated_at, created_at) "
                            "VALUES (?,?,?,?,?,?,?,?)", (*vals, db.now_iso())).lastrowid
