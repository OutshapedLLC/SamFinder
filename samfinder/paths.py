"""File locations. Everything the app writes lives under the data folder (gitignored)."""
from __future__ import annotations

import os
from pathlib import Path

APP_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.environ.get("SAMFINDER_DATA", APP_ROOT / "data"))
DB_PATH = Path(os.environ.get("SAMFINDER_DB", DATA_DIR / "samfinder.db"))
ATTACH_DIR = DATA_DIR / "attachments"
BULK_DIR = DATA_DIR / "bulk"
REPORT_DIR = DATA_DIR / "reports"
BACKUP_DIR = DATA_DIR / "backups"
LOG_DIR = DATA_DIR / "logs"
PROFILE_PATH = APP_ROOT / "reference" / "OUTSHAPED_CAPABILITIES.md"


def ensure_dirs() -> None:
    for d in (DATA_DIR, ATTACH_DIR, BULK_DIR, REPORT_DIR, BACKUP_DIR, LOG_DIR):
        d.mkdir(parents=True, exist_ok=True)
