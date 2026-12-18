# SamFinder — Architecture

Living description of how the app is built. Change it through approved work (AGENTS.md §8). Decisions behind it are in [decisions/](decisions/).

## 1. System overview

```
Browser (127.0.0.1:8765)            Windows Task Scheduler ("SamFinder Daily")
        │                                         │
   samfinder/web  (FastAPI + Jinja)        scripts\daily.cmd → python -m samfinder daily
        └──────────────┬──────────────────────────┘
               backend modules (planner, retrieval, scoring, evaluation, pipeline, services, ...)
                       │
         SQLite data/samfinder.db (+ data/attachments, data/backups, data/reports)
                       │
   outside: SAM.gov bulk extract · SAM.gov official API (attachments too) · AI provider
```

## 2. Technology

| Part | Choice | Decision |
|---|---|---|
| Backend | Python 3.12, FastAPI | 0001 |
| Frontend | Server-rendered Jinja2 templates, one stylesheet | 0001 |
| Database | SQLite with FTS5, WAL | 0001 |
| Hosting | Local PC only ($0 + AI usage) | 0001 |
| Sign-in | None (single user, bound to 127.0.0.1) | 0001 |

## 3. Modules

One Python package, `samfinder/`. Ownership of each capability is in the [capability index](modules/README.md).

| Module | Owns | State |
|---|---|---|
| `db`, `settings`, `paths` | Schema and migrations, settings with history, secrets | Built |
| `sam/` (`http`, `bulk`, `api`) | All SAM.gov access, call budgets | Built |
| `store` | Opportunity records, de-duplication, revisions | Built |
| `lexicon`, `planner` | Terminology, sizes, codes; search plans | Built |
| `retrieval`, `scoring` | Candidate retrieval; deterministic pre-score and overall score | Built |
| `documents`, `indexer` | Attachment discovery, download, text extraction | Built |
| `ai`, `evaluation`, `profile` | AI providers; screening and deep evaluation | Built |
| `pipeline` | One search run, end to end, with transparency records | Built |
| `services`, `learning`, `fitmodel` | Results queries, decisions, saved searches, learned preferences, review queue, learned fit from Good / Bad marks | Built |
| `reminders` | Reminders with how-to steps, shown on the Dashboard when due | Built |
| `scheduler`, `export`, `synthetic` | Daily automation, summary, backups; CSV/Excel; test data | Built |
| `web/` | Screens only | Built |

## 4. Core data concepts

- **opportunities**: one row per SAM.gov notice ID, merged from every source. **revisions** record significant changes. **attachments** hold the file status and extracted text location. **opp_fts** is the full-text index (title, description, attachment text).
- **profiles** (saved searches: description, plan, filters, schedule) → **runs** (one execution: plan, filters, metrics, limitations, errors) → **run_queries** and **run_results** (why each candidate was or wasn't included) → **discoveries** (first time a profile found a notice).
- **analyses**: AI screen and deep results, cached by content hash.
- **decisions** + **decision_history**; **preferences** (learned guidance and term weights).
- **settings** + **settings_history**; **api_usage**, **ai_usage**; **bulk_imports**; **summaries**; **saved_filters**.

## Shared patterns

### Change history
Settings, decisions, notes and preferences write a history row in the same transaction as the change. Opportunity changes from SAM.gov write a revision row. Values that differ only in format between sources (time zone notation, spacing) are not changes (`store.equivalent`).

### Archive instead of delete
Saved searches are archived, not deleted. Opportunities are never deleted; notices missing from the bulk extract are marked inactive. Backups are never deleted by the app.

### Settings and lists
Every limit, weight, threshold, model name and source switch is in `settings.DEFAULTS` with a help text, editable on the Settings screen, stored in the database with history. Decision reasons have defaults in `learning.DEFAULT_REASONS`, and Karl can type others. The terminology lexicon is code (`lexicon.py`); see the module note on its page.

### Import and export
The bulk import counts every skipped row with a reason (`bulk_imports`). Results export to CSV and Excel with the same filters as the screen.

### Cost control
Every external call goes through one place: `sam/http.py` for SAM.gov (counted per day per channel, budget enforced) and `ai.py` for AI (logged with tokens). Expensive steps are capped by settings and cached by content hash.

## 5. Security

Single user. The web server binds to `127.0.0.1` only. API keys and the SMTP password are in Windows Credential Manager (`keyring`, service "SamFinder"); environment variables can override them. Keys are never written to the database, logs or files. Before text goes to an AI provider, email addresses and phone numbers are removed (`ai.redact`). Logs identify notices by ID.

## 6. Environments, testing, and release

| Environment | Purpose | Who deploys |
|---|---|---|
| Local | Karl's laptop: the only environment | Developer |

Tests: `.venv\Scripts\python -m pytest` (temporary databases, no network, fake AI).

## 7. Backups and outages

The daily task and the Settings button write a consistent copy (SQLite backup API) to `data\backups\`. Restore by copying a backup over `data\samfinder.db` while the app is closed. If SAM.gov or the AI provider is down, runs finish with errors and limitations recorded; the local catalog still works.

## 8. AI boundaries

AI is optional and supervised. Without it the app plans with the lexicon and ranks with the pre-score. The AI proposes plans, scores and explanations; Karl decides. Learned preferences are proposals until switched on, and the capabilities profile is never changed by the app.

## Planned direction

Commitments Karl has made about how the app will work, recorded before they are built. They are binding: new work must fit them, and every task and review checks against them (AGENTS.md §1, §7). Ideas in [ideas/](ideas/) are not binding.

**Adding or changing an entry:** Karl decides. Add a `###` entry with the date, who decided, what is committed, what isn't decided yet, and its state (Planned, Being built, Built). When it is built, the module page and capability index become the source of truth and the entry links to them.

_No entries yet._
