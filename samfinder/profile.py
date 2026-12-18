"""The Outshaped company profile (authoritative, read-only) and learned preferences (editable).

The capabilities document is never modified by the app. Learned preferences live separately in the
database, are visible and editable on the Learning screen, and are passed to the AI as guidance.
"""
from __future__ import annotations

from functools import lru_cache

from . import db, paths


@lru_cache(maxsize=1)
def capabilities_text() -> str:
    return paths.PROFILE_PATH.read_text(encoding="utf-8")


def active_preferences(conn=None) -> list[dict]:
    conn = conn or db.get_conn()
    return db.rows(conn, "SELECT * FROM preferences WHERE active=1 ORDER BY weight DESC, id")


def preferences_text(conn=None) -> str:
    prefs = [p for p in active_preferences(conn) if p["kind"] == "guidance"]
    if not prefs:
        return "(none yet)"
    return "\n".join(f"- {p['text']} (based on {p['evidence_count']} decision(s), weight {p['weight']:.1f})" for p in prefs)


def recent_decisions_text(conn=None, limit: int = 25) -> str:
    """Recent Pursue/Investigate/Skip decisions with reasons: concrete examples for the AI."""
    conn = conn or db.get_conn()
    rs = db.rows(conn, """
        SELECT d.decision, d.reason, o.title, o.naics, o.psc FROM decisions d
        JOIN opportunities o ON o.notice_id = d.notice_id
        WHERE d.decision IN ('pursue','investigate','skip') ORDER BY d.updated_at DESC LIMIT ?""", (limit,))
    if not rs:
        return "(none yet)"
    return "\n".join(
        f"- {r['decision'].upper()}: \"{r['title']}\" (NAICS {r['naics'] or '?'}, PSC {r['psc'] or '?'})"
        + (f" — reason: {r['reason']}" if r["reason"] else "") for r in rs)
