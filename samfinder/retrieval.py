"""Stage A: broad, inexpensive retrieval.

Channels (each logged as run queries with counts, so coverage is inspectable):
  * remote: the official SAM.gov API only (SAM.gov terms: no bots on the website)
    (recent-notice sweep plus a few title queries, within the daily budget).
  * local_fts: full-text search over every stored notice (title + description + attachment text).
  * local_codes: notices whose NAICS/PSC matches the plan (pull-in only, never a filter).
"""
from __future__ import annotations

import logging
import re
from datetime import date, timedelta

from . import db, store
from .sam import api as samapi
from .sam import http

log = logging.getLogger(__name__)

# SAM.gov ptype letters -> notice type names as they appear in stored records.
TYPE_NAMES = {
    "r": ["Sources Sought"], "p": ["Presolicitation"], "o": ["Solicitation", "Modification/Amendment/Cancel"],
    "k": ["Combined Synopsis/Solicitation"], "s": ["Special Notice"],
    "i": ["Intent to Bundle Requirements (DoD-Funded)", "Consolidate/(Substantially) Bundle"],
    "u": ["Justification", "Justification and Approval (J&A)", "Justification (J&A)"], "g": ["Sale of Surplus Property"],
}
DEFAULT_TYPES = {"r", "p", "o", "k", "s", "i"}


def type_names_for(letters: list[str]) -> list[str]:
    """Local notice-type filter for a plan; empty list = no filter (the default broad set or more)."""
    sel = set(letters or [])
    if not sel or DEFAULT_TYPES <= sel:
        return []
    return [n for l in sorted(sel) for n in TYPE_NAMES.get(l, [])]


STOP = {"a", "an", "the", "of", "for", "and", "or", "to", "in", "on", "with", "by", "at", "from", "as", "is", "be",
        "any", "some", "kind", "type", "etc", "approximately", "about"}


def fts_expr(q: str) -> str | None:
    words = [w for w in re.findall(r"[a-z0-9]+", q.lower()) if w not in STOP]
    if not words:
        return None
    words = words[:5]
    quoted = " ".join(f'"{w}"' for w in words)
    if len(words) == 1:
        return quoted
    return f"NEAR({quoted}, {8 + 4 * len(words)})"


def filter_sql(filters: dict, alias: str = "o") -> tuple[str, list]:
    """Retrieval filters (what to pull in). All optional; defaults are broad."""
    f = filters or {}
    where = [f"{alias}.is_synthetic = ?"]
    params: list = [1 if f.get("synthetic") else 0]
    status = f.get("status", "active")
    if status == "active":
        where.append(f"COALESCE({alias}.active,'Yes') = 'Yes'")
    elif status == "inactive":
        where.append(f"{alias}.active = 'No'")
    types = f.get("notice_type_names") or []
    if types:
        where.append(f"{alias}.notice_type IN ({','.join('?' * len(types))})")
        params += types
    if f.get("posted_from"):
        where.append(f"substr({alias}.posted_date,1,10) >= ?")
        params.append(f["posted_from"])
    if f.get("posted_to"):
        where.append(f"substr({alias}.posted_date,1,10) <= ?")
        params.append(f["posted_to"])
    if f.get("deadline_from"):
        where.append(f"(COALESCE({alias}.response_deadline,'') = '' OR substr({alias}.response_deadline,1,10) >= ?)")
        params.append(f["deadline_from"])
    if f.get("deadline_to"):
        where.append(f"substr({alias}.response_deadline,1,10) <= ?")
        params.append(f["deadline_to"])
    for key, col in (("department", "department"), ("agency", "subtier"), ("office", "office")):
        if f.get(key):
            where.append(f"LOWER(COALESCE({alias}.{col},'')) LIKE ?")
            params.append(f"%{f[key].lower()}%")
    for key, col in (("naics", "naics"), ("psc", "psc")):
        codes = [c.strip() for c in (f.get(key) or []) if c.strip()]
        if codes:
            where.append("(" + " OR ".join(f"{alias}.{col} LIKE ?" for _ in codes) + ")")
            params += [c + "%" for c in codes]
    sa = [s for s in (f.get("set_aside") or []) if s]
    if sa:
        clause = []
        for s in sa:
            if s == "NONE":
                clause.append(f"COALESCE({alias}.set_aside_code,'') = ''")
            else:
                clause.append(f"{alias}.set_aside_code = ?")
                params.append(s)
        where.append("(" + " OR ".join(clause) + ")")
    states = [s.upper() for s in (f.get("states") or []) if s]
    if states:
        where.append(f"(UPPER(COALESCE({alias}.pop_state,'')) IN ({','.join('?' * len(states))}))")
        params += states
    return " AND ".join(where), params


def local_fts(conn, queries: list[str], filters: dict, per_query: int, log_query) -> dict[str, set]:
    found: dict[str, set] = {}
    where, params = filter_sql(filters)
    for q in queries:
        expr = fts_expr(q)
        if not expr:
            continue
        try:
            rs = conn.execute(
                f"SELECT o.notice_id FROM opp_fts JOIN opportunities o ON o.rowid = opp_fts.rowid "
                f"WHERE opp_fts MATCH ? AND {where} ORDER BY bm25(opp_fts, 0, 8.0, 1.0, 0.7) LIMIT ?",
                [expr, *params, per_query]).fetchall()
            ids = [r[0] for r in rs]
            log_query("local_fts", q, {"fts": expr}, len(ids), None, None)
        except Exception as e:  # malformed FTS expression etc.
            log_query("local_fts", q, {"fts": expr}, 0, None, str(e))
            continue
        for nid in ids:
            found.setdefault(nid, set()).add("local_fts")
    return found


def local_codes(conn, plan: dict, filters: dict, limit: int, log_query) -> dict[str, set]:
    naics = [n["code"] for n in plan.get("naics", []) if n.get("code")]
    psc = [p["code"] for p in plan.get("psc", []) if p.get("code")]
    if not naics and not psc:
        return {}
    where, params = filter_sql(filters)
    conds, cparams = [], []
    if naics:
        conds.append(f"o.naics IN ({','.join('?' * len(naics))})")
        cparams += naics
    if psc:
        conds.append(f"o.psc IN ({','.join('?' * len(psc))})")
        cparams += psc
    rs = conn.execute(
        f"SELECT o.notice_id FROM opportunities o WHERE ({' OR '.join(conds)}) AND {where} "
        f"ORDER BY o.posted_date DESC LIMIT ?", [*cparams, *params, limit]).fetchall()
    log_query("local_codes", f"NAICS {','.join(naics)} | PSC {','.join(psc)}", None, len(rs), None, None)
    return {r[0]: {"local_codes"} for r in rs}


def remote_api(conn, plan: dict, sweep_days: int, title_queries: int, log_query, limitations: list) -> dict[str, set]:
    found: dict[str, set] = {}
    from . import settings
    if not settings.get("api_enabled"):
        limitations.append("Official SAM.gov API is switched off in Settings.")
        return found
    if not settings.get_secret("sam_api_key"):
        limitations.append("No SAM.gov API key: notices posted since the last bulk extract (usually < 1 day) were not swept via the official API.")
        return found
    ptypes = plan.get("notice_types") or samapi.DEFAULT_PTYPES
    try:
        if sweep_days > 0:
            c = samapi.sweep_recent(conn, sweep_days, ptypes)
            log_query("api_sweep", f"posted last {sweep_days} days", {"ptype": ptypes}, c["retrieved"], c["inserted"], None)
            for nid in c["ids"]:
                found.setdefault(nid, set()).add("api_sweep")
        today = date.today()
        for q in [x["text"] for x in plan.get("queries", [])][:title_queries]:
            c = samapi.save_records(conn, samapi.search(posted_from=today - timedelta(days=364), posted_to=today,
                                                        ptypes=ptypes, title=q, max_records=1000))
            log_query("api_title", q, {"ptype": ptypes}, c["retrieved"], c["inserted"], None)
            for nid in c["ids"]:
                found.setdefault(nid, set()).add("api_title")
    except http.RateLimited as e:
        log_query("api", "budget", None, 0, 0, str(e))
        limitations.append(f"Official API daily budget reached ({e}). Remaining API work skipped.")
    except samapi.NoApiKey as e:
        limitations.append(str(e))
    except Exception as e:
        log_query("api", "error", None, 0, 0, str(e))
        limitations.append(f"Official API error: {e}")
    return found
