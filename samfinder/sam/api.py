"""Official SAM.gov Get Opportunities Public API (v2).

Verified against https://open.gsa.gov/api/get-opportunities-public-api/ (see
docs/references/sam-gov-api.md). Key facts that shape this client:
  * postedFrom/postedTo (MM/dd/yyyy) are mandatory; max range 1 year.
  * limit max 1000; offset paginates.
  * Only `title` is a text filter. There is no description/keyword search.
  * `description` in a record is a URL (noticedesc) that needs the api_key: one call per notice.
  * `resourceLinks` are direct attachment URLs.
  * Daily request limits depend on the key's role (personal keys are very limited), so every call
    is counted against a configurable daily budget.
"""
from __future__ import annotations

import json
import logging
from datetime import date, timedelta
from typing import Any, Iterator

from .. import db, settings, store
from . import http

log = logging.getLogger(__name__)

CHANNEL = "sam_api"

NOTICE_TYPES = {
    "r": "Sources Sought",
    "p": "Presolicitation",
    "o": "Solicitation",
    "k": "Combined Synopsis/Solicitation",
    "s": "Special Notice",
    "i": "Intent to Bundle Requirements (DoD-Funded)",
    "u": "Justification (J&A)",
    "g": "Sale of Surplus Property",
    "a": "Award Notice",
}
DEFAULT_PTYPES = ["r", "p", "o", "k", "s", "i"]

SET_ASIDES = {
    "SBA": "Total Small Business Set-Aside (FAR 19.5)",
    "SBP": "Partial Small Business Set-Aside (FAR 19.5)",
    "8A": "8(a) Set-Aside (FAR 19.8)",
    "8AN": "8(a) Sole Source (FAR 19.8)",
    "HZC": "HUBZone Set-Aside (FAR 19.13)",
    "HZS": "HUBZone Sole Source (FAR 19.13)",
    "SDVOSBC": "SDVOSB Set-Aside (FAR 19.14)",
    "SDVOSBS": "SDVOSB Sole Source (FAR 19.14)",
    "WOSB": "WOSB Program Set-Aside (FAR 19.15)",
    "WOSBSS": "WOSB Program Sole Source (FAR 19.15)",
    "EDWOSB": "EDWOSB Program Set-Aside (FAR 19.15)",
    "EDWOSBSS": "EDWOSB Program Sole Source (FAR 19.15)",
    "LAS": "Local Area Set-Aside (FAR 26.2)",
    "IEE": "Indian Economic Enterprise Set-Aside",
    "ISBEE": "Indian Small Business Economic Enterprise Set-Aside",
    "BICiv": "Buy Indian Set-Aside",
    "VSA": "Veteran-Owned Small Business Set-Aside (VA)",
    "VSS": "Veteran-Owned Small Business Sole Source (VA)",
}


class NoApiKey(Exception):
    pass


def _key() -> str:
    k = settings.get_secret("sam_api_key")
    if not k:
        raise NoApiKey("No SAM.gov API key configured (Settings → SAM.gov API key).")
    return k


def remaining_budget() -> int:
    return max(0, settings.get("api_daily_limit") - http.usage_today(CHANNEL))


def mmddyyyy(d: date) -> str:
    return d.strftime("%m/%d/%Y")


def search(*, posted_from: date, posted_to: date, ptypes: list[str] | None = None, title: str | None = None,
           ncode: str | None = None, ccode: str | None = None, state: str | None = None,
           set_aside: str | None = None, organization: str | None = None, rdl_from: date | None = None,
           rdl_to: date | None = None, status: str | None = None, max_records: int = 1000,
           page_size: int = 1000) -> Iterator[dict]:
    """Yield raw records. Paginates with offset; stops when a page brings nothing new."""
    if (posted_to - posted_from).days > 364:
        raise ValueError("SAM.gov allows at most a 1-year posted date range.")
    params: list[tuple[str, Any]] = [
        ("api_key", _key()),
        ("postedFrom", mmddyyyy(posted_from)),
        ("postedTo", mmddyyyy(posted_to)),
        ("limit", min(page_size, 1000)),
    ]
    for p in ptypes or []:
        params.append(("ptype", p))
    for name, val in (("title", title), ("ncode", ncode), ("ccode", ccode), ("state", state),
                      ("typeOfSetAside", set_aside), ("organizationName", organization), ("status", status)):
        if val:
            params.append((name, val))
    if rdl_from:
        params.append(("rdlfrom", mmddyyyy(rdl_from)))
    if rdl_to:
        params.append(("rdlto", mmddyyyy(rdl_to)))

    seen: set[str] = set()
    offset = 0
    budget = settings.get("api_daily_limit")
    while len(seen) < max_records:
        resp = http.request("GET", settings.get("api_base_url"), channel=CHANNEL,
                            params=params + [("offset", offset)], budget=budget, allow_404=True)
        if resp.status_code == 404:  # documented "No Data found"
            return
        data = resp.json()
        recs = data.get("opportunitiesData") or []
        new = [r for r in recs if r.get("noticeId") not in seen]
        if not new:
            return
        for r in new:
            seen.add(r.get("noticeId"))
            yield r
        total = int(data.get("totalRecords") or 0)
        if len(seen) >= total or len(recs) < min(page_size, 1000):
            return
        offset += len(recs)


def record_to_rec(r: dict) -> dict:
    pop = r.get("placeOfPerformance") or {}
    path = (r.get("fullParentPathName") or "").split(".")
    return {
        "notice_id": r.get("noticeId"),
        "title": (r.get("title") or "").strip(),
        "solicitation_number": (r.get("solicitationNumber") or "").strip(),
        "department": path[0] if path else r.get("department"),
        "subtier": path[1] if len(path) > 1 else r.get("subTier"),
        "office": path[-1] if len(path) > 2 else r.get("office"),
        "notice_type": r.get("type"),
        "base_type": r.get("baseType"),
        "posted_date": r.get("postedDate"),
        "response_deadline": r.get("responseDeadLine"),
        "archive_date": r.get("archiveDate"),
        "active": r.get("active"),
        "naics": r.get("naicsCode"),
        "psc": r.get("classificationCode"),
        "set_aside_code": r.get("typeOfSetAside"),
        "set_aside": r.get("typeOfSetAsideDescription"),
        "pop_city": ((pop.get("city") or {}).get("name")),
        "pop_state": ((pop.get("state") or {}).get("code")),
        "pop_zip": pop.get("zip"),
        "pop_country": ((pop.get("country") or {}).get("code")),
        "office_state": ((r.get("officeAddress") or {}).get("state")),
        "award_amount": ((r.get("award") or {}).get("amount")),
        "additional_info_link": r.get("additionalInfoLink"),
        "ui_link": store.sam_url(r.get("noticeId", "")),
        "raw_json": json.dumps(r),
    }


def save_records(conn, recs: Iterator[dict]) -> dict:
    counts = {"retrieved": 0, "inserted": 0, "changed": 0, "updated": 0, "unchanged": 0}
    ids: list[str] = []
    with db.tx(conn):
        for r in recs:
            counts["retrieved"] += 1
            res = store.upsert(conn, record_to_rec(r), "api")
            counts[res] += 1
            ids.append(r.get("noticeId"))
            for url in r.get("resourceLinks") or []:
                conn.execute(
                    "INSERT OR IGNORE INTO attachments(notice_id, resource_id, url, status) VALUES (?,?,?, 'listed')",
                    (r.get("noticeId"), resource_id_from_url(url), url),
                )
    counts["ids"] = ids
    return counts


def lookup_attachments(conn, notice_id: str, posted_date: str | None) -> int:
    """One official API call: fetch the notice by ID and store its resourceLinks. Returns links found.

    The API needs a posted-date window even with noticeid, so the window is the posting date +/- 2 days
    (or the last year when the posting date is unknown).
    """
    when = store.parse_when(posted_date) if posted_date else None
    if when:
        d = when.date() if hasattr(when, "hour") else when  # parse_when gives a date for date-only values
        frm, to = d - timedelta(days=2), min(date.today(), d + timedelta(days=2))
    else:
        to = date.today(); frm = to - timedelta(days=364)
    params = [("api_key", _key()), ("postedFrom", mmddyyyy(frm)), ("postedTo", mmddyyyy(to)),
              ("noticeid", notice_id), ("limit", 10), ("offset", 0)]
    resp = http.request("GET", settings.get("api_base_url"), channel=CHANNEL, params=params,
                        budget=settings.get("api_daily_limit"), allow_404=True)
    recs = [] if resp.status_code == 404 else [r for r in (resp.json().get("opportunitiesData") or [])
                                                if r.get("noticeId") == notice_id]
    links = 0
    with db.tx(conn):
        for r in recs:
            for url in r.get("resourceLinks") or []:
                links += 1
                conn.execute(
                    "INSERT OR IGNORE INTO attachments(notice_id, resource_id, url, status) VALUES (?,?,?, 'listed')",
                    (notice_id, resource_id_from_url(url), url))
        conn.execute("UPDATE opportunities SET attachments_checked_at=? WHERE notice_id=?", (db.now_iso(), notice_id))
    return links


def download(url: str, max_bytes: int) -> tuple[bytes, str | None]:
    """Download an attachment link the official API returned, with the API key. Counts against the API budget."""
    from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
    parts = urlsplit(url)
    q = [(k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True) if k != "api_key"] + [("api_key", _key())]
    resp = http.request("GET", urlunsplit(parts._replace(query=urlencode(q))), channel=CHANNEL, stream=True,
                        budget=settings.get("api_daily_limit"))
    data = b""
    for chunk in resp.iter_content(1 << 16):
        data += chunk
        if len(data) > max_bytes:
            raise ValueError(f"larger than {max_bytes >> 20} MB")
    name = None
    cd = resp.headers.get("Content-Disposition") or ""
    if "filename=" in cd:
        name = cd.split("filename=")[-1].strip().strip('"').strip("'")
    return data, name


def resource_id_from_url(url: str) -> str:
    parts = url.split("?")[0].rstrip("/").split("/")
    if "files" in parts:
        i = parts.index("files")
        if i + 1 < len(parts):
            return parts[i + 1]
    return url


def fetch_description(notice_id: str) -> str | None:
    """One API call: the noticedesc endpoint (format not documented; JSON or text handled)."""
    url = "https://api.sam.gov/prod/opportunities/v1/noticedesc"
    resp = http.request("GET", url, channel=CHANNEL, params={"noticeid": notice_id, "api_key": _key()},
                        budget=settings.get("api_daily_limit"), allow_404=True)
    if resp.status_code == 404:
        return None
    try:
        j = resp.json()
        txt = j.get("description") if isinstance(j, dict) else None
    except ValueError:
        txt = resp.text
    return store.html_to_text(txt) if txt else None


def sweep_recent(conn, days: int, ptypes: list[str] | None = None) -> dict:
    """Pull everything posted in the last `days` days (1 call per 1000 notices)."""
    today = date.today()
    return save_records(conn, search(posted_from=today - timedelta(days=days), posted_to=today,
                                     ptypes=ptypes or DEFAULT_PTYPES, max_records=5000))
