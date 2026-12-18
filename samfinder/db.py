"""SQLite database: connection, versioned migrations, small helpers.

The database stores facts. Business logic lives in the service modules.
"""
from __future__ import annotations

import json
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

from . import paths

_local = threading.local()

MIGRATIONS: list[tuple[int, str]] = [
    (1, r"""
    CREATE TABLE opportunities (
        notice_id TEXT PRIMARY KEY,
        is_synthetic INTEGER NOT NULL DEFAULT 0,
        title TEXT,
        solicitation_number TEXT,
        department TEXT,
        subtier TEXT,
        office TEXT,
        notice_type TEXT,
        base_type TEXT,
        posted_date TEXT,
        response_deadline TEXT,
        archive_date TEXT,
        active TEXT,
        naics TEXT,
        psc TEXT,
        set_aside_code TEXT,
        set_aside TEXT,
        pop_city TEXT,
        pop_state TEXT,
        pop_zip TEXT,
        pop_country TEXT,
        office_state TEXT,
        award_amount TEXT,
        ui_link TEXT,
        additional_info_link TEXT,
        description TEXT,
        description_source TEXT,
        content_hash TEXT,
        sources TEXT NOT NULL DEFAULT '[]',
        raw_json TEXT,
        first_seen TEXT NOT NULL,
        last_seen TEXT NOT NULL,
        last_changed TEXT,
        change_flag INTEGER NOT NULL DEFAULT 0,
        user_seen INTEGER NOT NULL DEFAULT 0
    );
    CREATE INDEX ix_opp_posted ON opportunities(posted_date);
    CREATE INDEX ix_opp_deadline ON opportunities(response_deadline);
    CREATE INDEX ix_opp_naics ON opportunities(naics);
    CREATE INDEX ix_opp_psc ON opportunities(psc);
    CREATE INDEX ix_opp_synth ON opportunities(is_synthetic);

    CREATE VIRTUAL TABLE opp_fts USING fts5(
        notice_id UNINDEXED, title, description, attachments,
        tokenize = 'porter unicode61'
    );

    CREATE TABLE revisions (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        notice_id TEXT NOT NULL,
        detected_at TEXT NOT NULL,
        source TEXT,
        significant INTEGER NOT NULL DEFAULT 0,
        changes TEXT NOT NULL
    );
    CREATE INDEX ix_rev_notice ON revisions(notice_id);

    CREATE TABLE attachments (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        notice_id TEXT NOT NULL,
        resource_id TEXT,
        name TEXT,
        url TEXT,
        mime TEXT,
        size INTEGER,
        status TEXT NOT NULL DEFAULT 'listed',
        error TEXT,
        text_path TEXT,
        text_chars INTEGER,
        fetched_at TEXT,
        UNIQUE(notice_id, resource_id)
    );

    CREATE TABLE profiles (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL,
        description TEXT NOT NULL,
        plan_json TEXT,
        filters_json TEXT NOT NULL DEFAULT '{}',
        schedule TEXT NOT NULL DEFAULT 'manual',
        archived INTEGER NOT NULL DEFAULT 0,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
    );

    CREATE TABLE runs (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        profile_id INTEGER,
        trigger TEXT NOT NULL,
        description TEXT,
        plan_json TEXT,
        filters_json TEXT,
        started_at TEXT NOT NULL,
        finished_at TEXT,
        status TEXT NOT NULL DEFAULT 'running',
        metrics_json TEXT NOT NULL DEFAULT '{}',
        limitations_json TEXT NOT NULL DEFAULT '[]',
        errors_json TEXT NOT NULL DEFAULT '[]',
        log_json TEXT NOT NULL DEFAULT '[]'
    );

    CREATE TABLE run_queries (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        run_id INTEGER NOT NULL,
        channel TEXT NOT NULL,
        query TEXT NOT NULL,
        params_json TEXT,
        results INTEGER,
        new_records INTEGER,
        error TEXT
    );

    CREATE TABLE run_results (
        run_id INTEGER NOT NULL,
        notice_id TEXT NOT NULL,
        channels TEXT NOT NULL DEFAULT '[]',
        prescore REAL,
        prescore_detail TEXT,
        screen_score REAL,
        stage TEXT NOT NULL,
        included INTEGER NOT NULL DEFAULT 0,
        reason TEXT,
        PRIMARY KEY (run_id, notice_id)
    );

    CREATE TABLE discoveries (
        profile_id INTEGER NOT NULL,
        notice_id TEXT NOT NULL,
        first_run_id INTEGER,
        first_seen TEXT NOT NULL,
        last_run_id INTEGER,
        PRIMARY KEY (profile_id, notice_id)
    );

    CREATE TABLE analyses (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        notice_id TEXT NOT NULL,
        level TEXT NOT NULL,
        run_id INTEGER,
        profile_id INTEGER,
        provider TEXT,
        model TEXT,
        created_at TEXT NOT NULL,
        overall_score REAL,
        confidence REAL,
        evidence_basis TEXT,
        attachments_reviewed INTEGER NOT NULL DEFAULT 0,
        result_json TEXT NOT NULL,
        input_tokens INTEGER,
        output_tokens INTEGER
    );
    CREATE INDEX ix_an_notice ON analyses(notice_id, level);

    CREATE TABLE decisions (
        notice_id TEXT PRIMARY KEY,
        decision TEXT,
        reason TEXT,
        note TEXT,
        saved INTEGER NOT NULL DEFAULT 0,
        updated_at TEXT NOT NULL
    );

    CREATE TABLE decision_history (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        notice_id TEXT NOT NULL,
        field TEXT NOT NULL,
        old_value TEXT,
        new_value TEXT,
        changed_at TEXT NOT NULL
    );

    CREATE TABLE preferences (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        kind TEXT NOT NULL,
        text TEXT NOT NULL,
        weight REAL NOT NULL DEFAULT 1.0,
        source TEXT NOT NULL DEFAULT 'manual',
        evidence_count INTEGER NOT NULL DEFAULT 1,
        active INTEGER NOT NULL DEFAULT 1,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
    );

    CREATE TABLE settings (
        key TEXT PRIMARY KEY,
        value TEXT NOT NULL,
        updated_at TEXT NOT NULL
    );

    CREATE TABLE settings_history (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        key TEXT NOT NULL,
        old_value TEXT,
        new_value TEXT,
        changed_at TEXT NOT NULL
    );

    CREATE TABLE api_usage (
        day TEXT NOT NULL,
        channel TEXT NOT NULL,
        calls INTEGER NOT NULL DEFAULT 0,
        PRIMARY KEY (day, channel)
    );

    CREATE TABLE ai_usage (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        at TEXT NOT NULL,
        purpose TEXT NOT NULL,
        provider TEXT,
        model TEXT,
        input_tokens INTEGER,
        output_tokens INTEGER,
        run_id INTEGER
    );

    CREATE TABLE saved_filters (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL UNIQUE,
        filters_json TEXT NOT NULL,
        created_at TEXT NOT NULL
    );

    CREATE TABLE bulk_imports (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        started_at TEXT NOT NULL,
        finished_at TEXT,
        status TEXT NOT NULL,
        rows_read INTEGER DEFAULT 0,
        rows_kept INTEGER DEFAULT 0,
        rows_skipped INTEGER DEFAULT 0,
        skipped_reasons TEXT,
        inserted INTEGER DEFAULT 0,
        updated INTEGER DEFAULT 0,
        unchanged INTEGER DEFAULT 0,
        error TEXT
    );

    CREATE TABLE summaries (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        created_at TEXT NOT NULL,
        path TEXT,
        items INTEGER,
        emailed INTEGER NOT NULL DEFAULT 0,
        error TEXT
    );
    """),
    (2, r"""
    ALTER TABLE opportunities ADD COLUMN docs_indexed_at TEXT;
    CREATE INDEX ix_opp_docs ON opportunities(docs_indexed_at);
    """),
    (3, "repair_format_only_revisions"),
    (4, "ALTER TABLE opportunities ADD COLUMN attachments_checked_at TEXT;"),
    (5, r"""
    CREATE TABLE reminders (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        title TEXT NOT NULL,
        steps TEXT NOT NULL DEFAULT '',
        due_on TEXT,
        repeat_days INTEGER,
        lead_days INTEGER NOT NULL DEFAULT 7,
        auto_key TEXT,
        last_done_on TEXT,
        active INTEGER NOT NULL DEFAULT 1,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
    );
    INSERT INTO reminders(title, steps, due_on, repeat_days, lead_days, auto_key, created_at, updated_at) VALUES
    ('Replace your SAM.gov API key (every 90 days)',
     '1. Sign in at https://sam.gov with your own account.
2. Open https://sam.gov/profile/details (or click your name, top right, then Account Details).
3. Under API Key, enter your password and create a new key. Copy it.
4. Open http://127.0.0.1:8765/settings, paste it into SAM.gov API key, click Save, then Test SAM.gov key.
5. Never share the key or paste it into a chat. Saving a new key marks this reminder done.',
     NULL, 90, 7, 'sam_api_key', datetime('now'), datetime('now')),
    ('Renew Outshaped''s SAM.gov registration (every year)',
     '1. Set the due date here to 60 days before the expiry date shown in your SAM.gov Workspace.
2. Sign in at https://sam.gov and open https://sam.gov/workspace.
3. Find Outshaped under Entities and choose Update/Renew. Check every section, especially contacts, bank details and NAICS codes, then submit.
4. Stuck? https://www.fsd.gov or call 866-606-8220.',
     NULL, 365, 14, NULL, datetime('now'), datetime('now')),
    ('Finish taking over Outshaped''s SAM.gov registration (one time)',
     '1. Once SAM.gov approves you, sign in at https://sam.gov and open https://sam.gov/workspace.
2. Check that Outshaped shows you as Entity Administrator.
3. Remove the former employee: Entity Management, then Roles, find their name, remove their role.
4. Check contacts (especially the Government Business contact), bank details, address and NAICS codes.
5. Write down the UEI and CAGE code, and get your API key (see the API key reminder).
6. Once linked to Outshaped, raise API daily limit to 1000 at http://127.0.0.1:8765/settings.
Full notes: docs/references/sam-entity-registration-notes.md',
     date('now', '+3 days'), NULL, 0, NULL, datetime('now'), datetime('now'));
    """),
    # Results and the Review page look run results up by notice; without this every lookup scans the whole table.
    (6, "CREATE INDEX IF NOT EXISTS ix_rr_notice ON run_results(notice_id, run_id);"),
]


def repair_format_only_revisions(conn: sqlite3.Connection) -> None:
    """Migration 3. Before v0.1.0 was finished, the same deadline written two ways by two sources
    ("16:00-06:00" vs "22:00+00:00") was flagged as a significant change. Keeps every revision row;
    marks format-only ones not significant and clears change flags that only they had set."""
    from .store import SIGNIFICANT, equivalent  # local import: store imports db
    for rid, changes in conn.execute("SELECT id, changes FROM revisions WHERE significant=1").fetchall():
        d = jload(changes, {})
        real = [k for k, v in d.items() if k in SIGNIFICANT and not (isinstance(v, list) and len(v) == 2 and equivalent(k, v[0], v[1]))]
        if not real:
            conn.execute("UPDATE revisions SET significant=0 WHERE id=?", (rid,))
    conn.execute("""UPDATE opportunities SET change_flag=0 WHERE change_flag=1
                    AND notice_id NOT IN (SELECT notice_id FROM revisions WHERE significant=1)""")


def now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def connect(db_path: Path | None = None) -> sqlite3.Connection:
    path = Path(db_path or paths.DB_PATH)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), timeout=30, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    conn.execute("PRAGMA busy_timeout=30000")
    migrate(conn)
    return conn


def migrate(conn: sqlite3.Connection) -> None:
    conn.execute("CREATE TABLE IF NOT EXISTS schema_version (version INTEGER NOT NULL, applied_at TEXT NOT NULL)")
    current = conn.execute("SELECT COALESCE(MAX(version), 0) FROM schema_version").fetchone()[0]
    for version, sql in MIGRATIONS:
        if version > current:
            with conn:
                if sql in globals() and callable(globals()[sql]):
                    globals()[sql](conn)  # a data repair written in Python
                else:
                    conn.executescript(sql)
                conn.execute("INSERT INTO schema_version VALUES (?, ?)", (version, now_iso()))


_override: sqlite3.Connection | None = None


def get_conn() -> sqlite3.Connection:
    """One connection per thread (SQLite transactions must not interleave across threads)."""
    if _override is not None:
        return _override
    c = getattr(_local, "conn", None)
    if c is None:
        c = connect()
        _local.conn = c
    return c


def set_conn(conn: sqlite3.Connection | None) -> None:
    """Force one connection for every thread (tests use an isolated database)."""
    global _override
    _override = conn


@contextmanager
def tx(conn: sqlite3.Connection):
    with conn:
        yield conn


def rows(conn: sqlite3.Connection, sql: str, params: Iterable[Any] = ()) -> list[dict]:
    return [dict(r) for r in conn.execute(sql, tuple(params)).fetchall()]


def row(conn: sqlite3.Connection, sql: str, params: Iterable[Any] = ()) -> dict | None:
    r = conn.execute(sql, tuple(params)).fetchone()
    return dict(r) if r else None


def jdump(v: Any) -> str:
    return json.dumps(v, ensure_ascii=False, default=str)


def jload(s: str | None, default: Any = None) -> Any:
    if not s:
        return default
    try:
        return json.loads(s)
    except (ValueError, TypeError):
        return default
