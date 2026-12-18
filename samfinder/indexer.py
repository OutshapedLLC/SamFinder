"""Attachment indexing without AI: downloads attachments of notices whose descriptions are thin
("see attached SOW") and adds the extracted text to the local full-text index.

This is how fabrication requirements buried in large contracts become findable by ordinary searches
(a Base Operations contract whose PWS asks for fiberglass kiosk shells). It costs only bandwidth,
runs within a daily cap, skips obvious poor fits, and records every attachment's status.
"""
from __future__ import annotations

import logging

from . import db, documents, lexicon, settings

log = logging.getLogger(__name__)

# Never worth downloading: IT, medical, food, fuel, ammunition, bearings, hardware, equipment repair, transport, leases.
# Services (S...) and construction (Y/Z...) are deliberately NOT skipped: big facilities and base-operations
# contracts are exactly where fabrication work hides.
SKIP_PSC_PREFIXES = ("D", "7", "65", "Q", "89", "91", "13", "31", "53", "J", "K", "V", "W")


def candidates(conn, limit: int, synthetic: bool = False) -> list[str]:
    rs = conn.execute(
        """SELECT notice_id, title, psc, LENGTH(COALESCE(description,'')) dl FROM opportunities
           WHERE docs_indexed_at IS NULL AND is_synthetic=? AND COALESCE(active,'Yes')='Yes'
             AND notice_type NOT IN ('Award Notice', 'Justification', 'Justification and Approval (J&A)', 'Sale of Surplus Property')
           ORDER BY (LENGTH(COALESCE(description,'')) < 600) DESC, posted_date DESC LIMIT ?""",
        (1 if synthetic else 0, limit * 4)).fetchall()
    out = []
    for nid, title, psc, dl in rs:
        if lexicon.DLA_PART_TITLE.match(title or ""):
            continue
        if any((psc or "").upper().startswith(p) for p in SKIP_PSC_PREFIXES):
            continue
        out.append(nid)
        if len(out) >= limit:
            break
    return out


def run(conn=None, limit: int | None = None, synthetic: bool = False, progress=None) -> dict:
    conn = conn or db.get_conn()
    from .sam import http
    done_today = conn.execute("SELECT COUNT(*) FROM opportunities WHERE substr(docs_indexed_at,1,10)=substr(?,1,10)",
                              (db.now_iso(),)).fetchone()[0]
    cap = settings.get("doc_index_daily_limit")
    limit = min(limit if limit is not None else cap, max(0, cap - done_today)) if not synthetic else (limit or 50)
    ids = candidates(conn, limit, synthetic)
    stats = {"notices": 0, "attachments_ok": 0, "attachments_failed": 0, "attachments_unsupported": 0, "limitations": []}
    for i, nid in enumerate(ids):
        try:
            c = documents.fetch_all(conn, nid, stats["limitations"])
        except (http.RateLimited, documents.NeedsApi) as e:
            stats["limitations"].append(f"Stopped: {e}")  # not marked indexed: tried again another day
            break
        stats["notices"] += 1
        stats["attachments_ok"] += c.get("ok", 0)
        stats["attachments_failed"] += c.get("failed", 0)
        stats["attachments_unsupported"] += c.get("unsupported", 0) + c.get("skipped", 0)
        with db.tx(conn):
            conn.execute("UPDATE opportunities SET docs_indexed_at=? WHERE notice_id=?", (db.now_iso(), nid))
        if progress:
            progress(i + 1, len(ids))
    return stats
