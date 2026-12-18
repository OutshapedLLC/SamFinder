# 0001 — Technology stack

- **Status:** Proposed
- **Date:** 2026-12-17
- **Decided by:** Claude (proposed), awaiting Karl

## Context
SamFinder runs on one Windows laptop for one user (Karl). It must keep working without Claude Desktop or any chat app open, run a daily job on its own, store everything it finds, and let the AI provider be swapped, including for a local model. It talks to SAM.gov (an official API with a small daily call budget, a public bulk extract, and the website's own search) and reads PDF, Word and Excel attachments.

## Decision
- **Backend:** Python 3.12 in a project virtual environment (`.venv`). FastAPI serves the local web interface; the same modules run from the command line (`python -m samfinder ...`) for the scheduled job.
- **Frontend:** server-rendered Jinja2 templates with one shared stylesheet (`samfinder/web/static/app.css`). No JavaScript build step.
- **Database:** SQLite (`data/samfinder.db`) with FTS5 full-text search and WAL mode. Versioned migrations in `samfinder/db.py`.
- **Hosting:** local only. The web server binds to `127.0.0.1`; nothing is exposed to the network. Cost: $0 apart from AI usage.
- **Sign-in:** none. It is a single-user app on Karl's own Windows account; the server only listens on the local machine.
- **Secrets:** Windows Credential Manager through the `keyring` package (environment variables override it).
- **Scheduling:** Windows Task Scheduler (`schtasks`) runs `scripts\daily.cmd`.
- **AI:** behind one module (`samfinder/ai.py`) with three providers: none, Anthropic, and any OpenAI-compatible endpoint (OpenAI, Ollama, LM Studio).

## Options considered
- **Desktop app (Electron, .NET):** more packaging work and no gain for one user; a browser page is enough.
- **PostgreSQL:** needs a server to install and maintain; SQLite with FTS5 handles the ~75,000 active notices in under a second per query.
- **Vector database / embeddings for semantic search:** a second store to keep in sync, plus an embedding model. Retrieval uses a terminology lexicon, the AI planner's synonyms and SQLite full-text search; AI screening then judges meaning. Revisit if recall proves weak.
- **Scraping sam.gov pages:** fragile. The website's JSON search endpoints are used only as a documented supplement ([references/sam-gov-api.md](../references/sam-gov-api.md)).

## Consequences
- Easy to back up (one file) and to move to another PC.
- Only one machine can use it at a time. Sharing with a team later would need hosting and sign-in, which means a new decision.
- ~~The unofficial website endpoints may change without notice; each one is behind a switch in Settings.~~ Removed 2026-12-17: SAM.gov's terms forbid bots on the website (Register BR-007). Only the bulk download and the official API are used.
