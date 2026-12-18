"""SAM.gov Contract Opportunities data extract (official SAM.gov Data Services, published daily).

One download (~230 MB) gives every active notice *with its full description text*, without using
any API calls. This is the backbone of local semantic retrieval: the official search API can only
match titles, and fetching each description through the API costs one request per notice.
"""
from __future__ import annotations

import csv
import io
import logging
import os
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from .. import db, paths, settings, store
from . import http

log = logging.getLogger(__name__)

CSV_NAME = "ContractOpportunitiesFullCSV.csv"


def local_csv() -> Path:
    return paths.BULK_DIR / CSV_NAME


def age_hours() -> float | None:
    p = local_csv()
    if not p.exists():
        return None
    return (datetime.now().timestamp() - p.stat().st_mtime) / 3600


def last_import(conn=None) -> dict | None:
    conn = conn or db.get_conn()
    return db.row(conn, "SELECT * FROM bulk_imports ORDER BY id DESC LIMIT 1")


def download(progress=None) -> Path:
    paths.ensure_dirs()
    url = settings.get("bulk_url")
    tmp = local_csv().with_suffix(".part")
    resp = http.request("GET", url, channel="bulk", stream=True, timeout=600)
    total = int(resp.headers.get("Content-Length") or 0)
    got = 0
    with open(tmp, "wb") as f:
        for chunk in resp.iter_content(chunk_size=1 << 20):
            f.write(chunk)
            got += len(chunk)
            if progress and total:
                progress(got, total)
    if got < 1_000_000:
        tmp.unlink(missing_ok=True)
        raise http.HttpError(f"Bulk extract looks truncated ({got} bytes).")
    os.replace(tmp, local_csv())
    return local_csv()


def _row_to_rec(r: dict) -> dict:
    return {
        "notice_id": r.get("NoticeId", "").strip(),
        "title": (r.get("Title") or "").strip(),
        "solicitation_number": (r.get("Sol#") or "").strip(),
        "department": r.get("Department/Ind.Agency"),
        "subtier": r.get("Sub-Tier"),
        "office": r.get("Office"),
        "posted_date": r.get("PostedDate"),
        "notice_type": r.get("Type"),
        "base_type": r.get("BaseType"),
        "archive_date": r.get("ArchiveDate"),
        "set_aside_code": r.get("SetASideCode"),
        "set_aside": r.get("SetASide"),
        "response_deadline": r.get("ResponseDeadLine"),
        "naics": (r.get("NaicsCode") or "").strip(),
        "psc": (r.get("ClassificationCode") or "").strip(),
        "pop_city": r.get("PopCity"),
        "pop_state": r.get("PopState"),
        "pop_zip": r.get("PopZip"),
        "pop_country": r.get("PopCountry"),
        "office_state": r.get("State"),
        "active": r.get("Active"),
        "award_amount": r.get("Award$"),
        "additional_info_link": r.get("AdditionalInfoLink"),
        "ui_link": store.sam_url(r.get("NoticeId", "").strip()),
        "description": store.html_to_text(r.get("Description")),
    }


def import_csv(path: Path | None = None, conn=None, progress=None) -> dict:
    """Ingest the extract into the local database. Returns counts, including skipped rows and why."""
    conn = conn or db.get_conn()
    path = Path(path or local_csv())
    keep_types = {t.strip() for t in settings.get("bulk_keep_types").split(",") if t.strip()}
    keep_inactive = settings.get("bulk_keep_inactive")
    started = db.now_iso()
    with db.tx(conn):
        imp_id = conn.execute("INSERT INTO bulk_imports(started_at, status) VALUES (?, 'running')", (started,)).lastrowid
    counts = Counter()
    skipped = Counter()
    csv.field_size_limit(1 << 30)
    try:
        with open(path, "rb") as fb:
            text = io.TextIOWrapper(fb, encoding="cp1252", errors="replace", newline="")
            reader = csv.DictReader(text)
            batch = 0
            conn.execute("BEGIN")
            for r in reader:
                counts["read"] += 1
                if not r.get("NoticeId"):
                    skipped["missing notice id"] += 1
                    continue
                if r.get("Type") not in keep_types:
                    skipped[f"type: {r.get('Type')}"] += 1
                    continue
                if not keep_inactive and (r.get("Active") or "").lower() != "yes":
                    skipped["inactive"] += 1
                    continue
                result = store.upsert(conn, _row_to_rec(r), "bulk")
                counts[result] += 1
                counts["kept"] += 1
                batch += 1
                if batch >= 2000:
                    conn.execute("COMMIT")
                    conn.execute("BEGIN")
                    batch = 0
                    if progress:
                        progress(counts["read"])
            conn.execute("COMMIT")
        # Notices that dropped out of the extract are no longer active.
        with db.tx(conn):
            gone = conn.execute(
                "UPDATE opportunities SET active='No' WHERE is_synthetic=0 AND active='Yes' "
                "AND sources LIKE '%\"bulk\"%' AND last_seen < ?", (started,)
            ).rowcount
        counts["no_longer_listed"] = gone
        status, err = "ok", None
    except Exception as e:  # recorded, then re-raised
        if conn.in_transaction:
            conn.execute("ROLLBACK")
        status, err = "error", str(e)
        raise
    finally:
        with db.tx(conn):
            conn.execute(
                "UPDATE bulk_imports SET finished_at=?, status=?, rows_read=?, rows_kept=?, rows_skipped=?, "
                "skipped_reasons=?, inserted=?, updated=?, unchanged=?, error=? WHERE id=?",
                (db.now_iso(), status, counts["read"], counts["kept"], sum(skipped.values()),
                 db.jdump(dict(skipped.most_common())), counts["inserted"],
                 counts["updated"] + counts["changed"], counts["unchanged"], err, imp_id),
            )
    out = dict(counts)
    out["skipped"] = dict(skipped.most_common())
    return out


def refresh_if_stale(conn=None, force: bool = False, progress=None) -> dict | None:
    """Download and import when the local extract is older than the configured age."""
    if not settings.get("bulk_enabled"):
        return None
    age = age_hours()
    if not force and age is not None and age < settings.get("bulk_max_age_hours"):
        li = last_import(conn)
        if li and li["status"] == "ok":
            return None
        return import_csv(conn=conn, progress=progress)
    download()
    return import_csv(conn=conn, progress=progress)
