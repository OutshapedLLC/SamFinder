"""App settings (stored in the database, with history) and secrets (Windows Credential Manager).

DEFAULTS are the starting values only; every value is editable on the Settings screen.
Secrets (API keys, SMTP password) are never stored in the database or in files: they go to the
operating system's credential store through `keyring`. Environment variables override for
servers/tests (SAMFINDER_SAM_API_KEY, ANTHROPIC_API_KEY, OPENAI_API_KEY).
"""
from __future__ import annotations

import json
import os
from typing import Any

from . import db

KEYRING_SERVICE = "SamFinder"

SECRET_NAMES = {
    "sam_api_key": "SAMFINDER_SAM_API_KEY",
    "anthropic_api_key": "ANTHROPIC_API_KEY",
    "openai_api_key": "OPENAI_API_KEY",
    "smtp_password": "SAMFINDER_SMTP_PASSWORD",
}

# key -> (default, type, help)
DEFAULTS: dict[str, tuple[Any, str, str]] = {
    # --- Sources
    "bulk_enabled": (True, "bool", "Use the daily SAM.gov Contract Opportunities data extract (official Data Services CSV, no API key, includes full descriptions)."),
    "bulk_url": ("https://sam.gov/api/prod/fileextractservices/v1/api/download/Contract%20Opportunities/datagov/ContractOpportunitiesFullCSV.csv?privacy=Public", "str", "Bulk extract download address."),
    "bulk_max_age_hours": (20, "int", "Re-download the bulk extract before a search when the local copy is older than this."),
    "bulk_keep_types": ("Solicitation,Combined Synopsis/Solicitation,Sources Sought,Presolicitation,Special Notice,Modification/Amendment/Cancel,Intent to Bundle Requirements (DoD-Funded),Consolidate/(Substantially) Bundle,Justification,Justification and Approval (J&A),Sale of Surplus Property", "str", "Notice types kept from the bulk extract (Award Notices are skipped by default and counted)."),
    "bulk_keep_inactive": (False, "bool", "Also keep inactive notices from the bulk extract."),
    "api_enabled": (True, "bool", "Use the official SAM.gov Get Opportunities API (needs your API key)."),
    "api_base_url": ("https://api.sam.gov/opportunities/v2/search", "str", "Official search endpoint."),
    "api_daily_limit": (10, "int", "Daily request budget for your SAM.gov API key. Personal keys without a SAM.gov role get about 10/day; keys with a role get about 1,000/day."),
    "api_sweep_days": (3, "int", "Days of newly posted notices the API sweep pulls (catches notices newer than the bulk extract)."),
    "api_title_queries": (2, "int", "Max title searches per run sent to the official API (they cost API calls)."),
    "http_timeout": (60, "int", "Network timeout in seconds."),
    "http_retries": (4, "int", "Retries for failed or rate-limited requests (exponential backoff)."),
    "doc_index_daily_limit": (150, "int", "Attachment indexing (no AI): max notices per day whose attachments are downloaded and made searchable. Thin descriptions first."),
    # --- Pipeline / cost control
    "candidate_limit": (400, "int", "Max candidates kept after local retrieval for deterministic pre-scoring."),
    "prescore_min": (8.0, "float", "Minimum deterministic pre-score to be considered for AI screening."),
    "screen_limit": (60, "int", "Max candidates per run sent to the cheap AI screening model."),
    "screen_batch_size": (10, "int", "Opportunities per AI screening request."),
    "screen_desc_chars": (1500, "int", "Description characters sent per opportunity during screening."),
    "deep_threshold": (55.0, "float", "Screening score needed for deep (document) analysis."),
    "deep_limit": (8, "int", "Max deep analyses per run (these read attachments and use the stronger model)."),
    "deep_doc_chars": (60000, "int", "Max characters of attachment text sent to the deep analysis."),
    "attachment_max_mb": (25, "int", "Skip attachments larger than this (recorded as a limitation)."),
    "attachments_per_notice": (8, "int", "Max attachments downloaded per opportunity."),
    "fit_enabled": (True, "bool", "Learn from your Good / Bad marks and adjust every search's ranking (BR-022)."),
    "fit_weight": (20.0, "float", "Most points your marks can add to or take from a pre-score."),
    "fit_min_marks_each": (3, "int", "Good marks and Bad marks needed (each) before learning starts."),
    "fit_full_strength_marks": (30, "int", "Marks needed before learning works at full strength (it grows gradually before that)."),
    "fit_min_feature_count": (2, "int", "A word or code must appear in at least this many marked notices to count."),
    "reason_rule_weight": (5.0, "float", "Starting points for a rule made from a typed reason on the Review page (you can change it before saving)."),
    "review_batch": (15, "int", "Suggestions shown at a time on the Review page."),
    "include_threshold": (30.0, "float", "Score (screen or deep) at or above which an opportunity is shown as a result of a run."),
    "reanalyze_on_change": (True, "bool", "Re-screen an opportunity when SAM.gov changes it significantly."),
    # --- Scoring weights (backend computes the overall score from these)
    "w_capability": (0.40, "float", "Weight of capability fit in the overall score."),
    "w_commercial": (0.15, "float", "Weight of commercial/project-size potential."),
    "w_profit": (0.15, "float", "Weight of profitability potential."),
    "w_delivery": (0.15, "float", "Weight of delivery feasibility."),
    "w_eligibility": (0.15, "float", "Weight of eligibility/qualification (100 = no concerns)."),
    "cap_below_capability": (25.0, "float", "If capability fit is below this, the overall score is capped (no physical fit = no good score)."),
    "cap_margin": (10.0, "float", "When capped, the overall score is at most capability fit + this."),
    # --- AI
    "ai_provider": ("none", "str", "AI provider: none, anthropic, or openai_compatible (OpenAI, Ollama, LM Studio, OpenRouter...)."),
    "ai_planner_model": ("claude-opus-5-5", "str", "Model that turns your description into a search plan (one call per plan)."),
    "ai_screen_model": ("claude-haiku-5-5", "str", "Cheap model used for bulk screening."),
    "ai_deep_model": ("claude-opus-5-5", "str", "Stronger model for deep analysis of promising candidates."),
    "ai_effort_screen": ("low", "str", "Anthropic effort for screening (low/medium/high)."),
    "ai_effort_deep": ("high", "str", "Anthropic effort for deep analysis and planning."),
    "openai_base_url": ("https://api.openai.com/v1", "str", "Base URL for an OpenAI-compatible provider (e.g. http://localhost:11434/v1 for Ollama)."),
    "ai_timeout": (300, "int", "AI request timeout (seconds)."),
    # --- Schedule & summary
    "schedule_time": ("06:30", "str", "Daily time for scheduled searches (Windows Task Scheduler)."),
    "summary_min_score": (50.0, "float", "Daily summary: include opportunities scoring at least this."),
    "summary_include_new": (True, "bool", "Daily summary: include newly discovered opportunities."),
    "summary_include_changes": (True, "bool", "Daily summary: include significant changes to tracked opportunities."),
    "summary_include_deadlines": (True, "bool", "Daily summary: include Pursue/Investigate items with deadlines soon."),
    "summary_deadline_days": (10, "int", "Deadline window (days) for the summary and dashboard."),
    "smtp_enabled": (False, "bool", "Email the daily summary."),
    "smtp_host": ("", "str", "SMTP server."),
    "smtp_port": (587, "int", "SMTP port (STARTTLS)."),
    "smtp_user": ("", "str", "SMTP user name."),
    "smtp_to": ("", "str", "Summary recipient address."),
    "web_port": (8765, "int", "Local web interface port."),
}


def _coerce(value: Any, typ: str) -> Any:
    if typ == "bool":
        if isinstance(value, bool):
            return value
        return str(value).strip().lower() in ("1", "true", "yes", "on")
    if typ == "int":
        return int(float(value))
    if typ == "float":
        return float(value)
    return "" if value is None else str(value)


def get(key: str, conn=None) -> Any:
    default, typ, _ = DEFAULTS[key]
    conn = conn or db.get_conn()
    r = conn.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
    if r is None:
        return default
    try:
        return _coerce(json.loads(r[0]), typ)
    except (ValueError, TypeError):
        return default


def all_settings(conn=None) -> dict[str, Any]:
    return {k: get(k, conn) for k in DEFAULTS}


def set_value(key: str, value: Any, conn=None) -> None:
    if key not in DEFAULTS:
        raise KeyError(key)
    _, typ, _ = DEFAULTS[key]
    conn = conn or db.get_conn()
    new = _coerce(value, typ)
    old = get(key, conn)
    if old == new and conn.execute("SELECT 1 FROM settings WHERE key=?", (key,)).fetchone():
        return
    with db.tx(conn):
        conn.execute(
            "INSERT INTO settings(key, value, updated_at) VALUES (?,?,?) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated_at=excluded.updated_at",
            (key, json.dumps(new), db.now_iso()),
        )
        conn.execute(
            "INSERT INTO settings_history(key, old_value, new_value, changed_at) VALUES (?,?,?,?)",
            (key, json.dumps(old), json.dumps(new), db.now_iso()),
        )


# ---------------------------------------------------------------- secrets

def _keyring():
    try:
        import keyring  # noqa: WPS433
        return keyring
    except Exception:  # pragma: no cover - keyring missing
        return None


def get_secret(name: str) -> str | None:
    env = SECRET_NAMES.get(name)
    if env and os.environ.get(env):
        return os.environ[env]
    kr = _keyring()
    if kr is None:
        return None
    try:
        return kr.get_password(KEYRING_SERVICE, name)
    except Exception:
        return None


def set_secret(name: str, value: str | None) -> None:
    if name not in SECRET_NAMES:
        raise KeyError(name)
    kr = _keyring()
    if kr is None:
        raise RuntimeError("No credential store available (install the 'keyring' package).")
    if value:
        kr.set_password(KEYRING_SERVICE, name, value.strip())
    else:
        try:
            kr.delete_password(KEYRING_SERVICE, name)
        except Exception:
            pass


def secret_status() -> dict[str, bool]:
    return {n: bool(get_secret(n)) for n in SECRET_NAMES}
