"""Opportunity records: upsert with de-duplication, change detection and revision history."""
from __future__ import annotations

import hashlib
import html
import re
from datetime import date, datetime, timedelta, timezone
from typing import Any

from . import db

FIELDS = [
    "title", "solicitation_number", "department", "subtier", "office", "notice_type", "base_type",
    "posted_date", "response_deadline", "archive_date", "active", "naics", "psc", "set_aside_code",
    "set_aside", "pop_city", "pop_state", "pop_zip", "pop_country", "office_state", "award_amount",
    "ui_link", "additional_info_link",
]

# Changes to these fields are "significant": they re-flag the record and can trigger re-screening.
SIGNIFICANT = {"title", "response_deadline", "notice_type", "set_aside_code", "naics", "psc", "description", "active"}

# How trustworthy each description source is (higher wins).
DESC_RANK = {"synthetic": 9, "detail": 8, "bulk": 7, "noticedesc": 7, "website_search": 3, "api": 1, "": 0, None: 0}

_TAG = re.compile(r"<[^>]+>")
_WS = re.compile(r"[ \t\r\f\v]+")


def html_to_text(s: str | None) -> str:
    if not s:
        return ""
    s = re.sub(r"(?i)<\s*(br|/p|/div|/li|/tr|/h\d)\s*/?>", "\n", s)
    s = _TAG.sub(" ", s)
    s = html.unescape(s)
    s = _WS.sub(" ", s)
    s = re.sub(r"\n\s*\n+", "\n\n", s)
    return s.strip()


def _norm_text(s: str | None) -> str:
    return re.sub(r"\s+", " ", (s or "")).strip().lower()


DATE_FIELDS = {"posted_date", "response_deadline", "archive_date"}
_ORG_FIELDS = {"department", "subtier", "office"}


def _us_eastern_offset(d: datetime) -> timedelta:
    """SAM.gov's bulk file gives naive timestamps in US Eastern time (EST -5, EDT -4)."""
    y = d.year
    march = datetime(y, 3, 8) + timedelta(days=(6 - datetime(y, 3, 8).weekday()) % 7)   # second Sunday in March
    nov = datetime(y, 11, 1) + timedelta(days=(6 - datetime(y, 11, 1).weekday()) % 7)   # first Sunday in November
    return timedelta(hours=-4) if march.replace(hour=2) <= d < nov.replace(hour=2) else timedelta(hours=-5)


def parse_when(v: Any) -> datetime | date | None:
    """A date-only value returns a date; a timestamp returns an aware UTC datetime."""
    s = str(v or "").strip()
    if not s:
        return None
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", s):
        return date.fromisoformat(s)
    try:
        d = datetime.fromisoformat(s.replace("Z", "+00:00").replace(" ", "T", 1))
    except ValueError:
        return None
    if d.tzinfo is None:
        d = d.replace(tzinfo=timezone(_us_eastern_offset(d)))
    return d.astimezone(timezone.utc)


def equivalent(field: str, old: Any, new: Any) -> bool:
    """True when two values only differ in format (time zone notation, spacing, 'U.S.' vs 'US')."""
    if field in DATE_FIELDS:
        so, sn = str(old or "").strip().replace(" ", "T", 1), str(new or "").strip().replace(" ", "T", 1)
        if len(so) >= 19 and len(sn) >= 19 and so[:19] == sn[:19] and (len(so) == 19 or len(sn) == 19):
            return True  # same clock time; one source just appended a zone to a zoneless value
        a, b = parse_when(old), parse_when(new)
        if a is not None and b is not None:
            if isinstance(a, datetime) and isinstance(b, datetime):
                return a == b
            da = a.date() if isinstance(a, datetime) else a
            db_ = b.date() if isinstance(b, datetime) else b
            return da == db_
    a, b = _norm_text(str(old or "")), _norm_text(str(new or ""))
    if field in _ORG_FIELDS:
        a, b = a.replace(".", ""), b.replace(".", "")
    return a == b


def desc_hash(s: str | None) -> str:
    return hashlib.sha1(_norm_text(s).encode("utf-8")).hexdigest()[:16]


def upsert(conn, rec: dict[str, Any], source: str) -> str:
    """Insert or merge one opportunity. Returns 'inserted', 'updated', 'changed' or 'unchanged'.

    'changed' means a significant change (recorded in revisions and flagged for the user).
    Never overwrites a known value with an empty one; descriptions only get replaced by an
    equal-or-better source.
    """
    nid = (rec.get("notice_id") or "").strip()
    if not nid:
        raise ValueError("notice_id required")
    now = db.now_iso()
    cur = db.row(conn, "SELECT rowid AS rid, * FROM opportunities WHERE notice_id=?", (nid,))
    desc = rec.get("description")
    desc_src = source if desc else None

    if cur is None:
        values = {f: rec.get(f) for f in FIELDS}
        values.update(
            notice_id=nid, is_synthetic=1 if rec.get("is_synthetic") else 0,
            description=desc or "", description_source=desc_src or "",
            content_hash=desc_hash(desc), sources=db.jdump([source]),
            raw_json=rec.get("raw_json"), first_seen=now, last_seen=now, last_changed=now,
        )
        cols = ",".join(values)
        conn.execute(f"INSERT INTO opportunities({cols}) VALUES ({','.join('?' * len(values))})", list(values.values()))
        rid = conn.execute("SELECT rowid FROM opportunities WHERE notice_id=?", (nid,)).fetchone()[0]
        _fts_write(conn, rid, nid, values["title"], values["description"])
        return "inserted"

    updates: dict[str, Any] = {}
    changes: dict[str, list] = {}
    for f in FIELDS:
        new = rec.get(f)
        if new in (None, ""):
            continue
        old = cur.get(f)
        if str(new).strip() != str(old or "").strip() and not equivalent(f, old, new):
            updates[f] = new
            if old not in (None, ""):
                changes[f] = [old, new]

    if desc:
        old_rank = DESC_RANK.get(cur.get("description_source"), 0)
        new_rank = DESC_RANK.get(source, 0)
        new_hash = desc_hash(desc)
        if new_hash != cur.get("content_hash") and (new_rank >= old_rank or not cur.get("description")):
            updates["description"] = desc
            updates["description_source"] = source
            updates["content_hash"] = new_hash
            # Only a same-or-better source rewriting the text counts as a real change.
            if cur.get("description") and new_rank >= old_rank and old_rank >= DESC_RANK["bulk"]:
                changes["description"] = ["(previous text)", "(new text)"]

    srcs = db.jload(cur.get("sources"), [])
    if source not in srcs:
        srcs.append(source)
        updates["sources"] = db.jdump(srcs)
    if rec.get("raw_json") and source in ("api", "detail"):
        updates["raw_json"] = rec["raw_json"]
    updates["last_seen"] = now

    significant = sorted(k for k in changes if k in SIGNIFICANT)
    if significant:
        updates["last_changed"] = now
        updates["change_flag"] = 1
    sets = ",".join(f"{k}=?" for k in updates)
    conn.execute(f"UPDATE opportunities SET {sets} WHERE notice_id=?", [*updates.values(), nid])
    if changes:
        conn.execute(
            "INSERT INTO revisions(notice_id, detected_at, source, significant, changes) VALUES (?,?,?,?,?)",
            (nid, now, source, 1 if significant else 0, db.jdump(changes)),
        )
    if "title" in updates or "description" in updates:
        merged = {**cur, **updates}
        _fts_write(conn, cur["rid"], nid, merged.get("title"), merged.get("description"), replace=True)
    if significant:
        return "changed"
    return "updated" if len(updates) > 1 else "unchanged"


def _fts_write(conn, rid: int, nid: str, title: str | None, description: str | None, replace: bool = False) -> None:
    att = ""
    if replace:
        r = conn.execute("SELECT attachments FROM opp_fts WHERE rowid=?", (rid,)).fetchone()
        att = r[0] if r else ""
        conn.execute("DELETE FROM opp_fts WHERE rowid=?", (rid,))
    conn.execute(
        "INSERT INTO opp_fts(rowid, notice_id, title, description, attachments) VALUES (?,?,?,?,?)",
        (rid, nid, title or "", description or "", att or ""),
    )


def set_attachment_text(conn, notice_id: str, text: str) -> None:
    """Make extracted attachment text searchable by later local searches."""
    r = conn.execute("SELECT rowid, title, description FROM opportunities WHERE notice_id=?", (notice_id,)).fetchone()
    if not r:
        return
    conn.execute("DELETE FROM opp_fts WHERE rowid=?", (r[0],))
    conn.execute(
        "INSERT INTO opp_fts(rowid, notice_id, title, description, attachments) VALUES (?,?,?,?,?)",
        (r[0], notice_id, r[1] or "", r[2] or "", text[:400000]),
    )


def get(conn, notice_id: str) -> dict | None:
    return db.row(conn, "SELECT * FROM opportunities WHERE notice_id=?", (notice_id,))


def sam_url(notice_id: str) -> str:
    return f"https://sam.gov/opp/{notice_id}/view"
