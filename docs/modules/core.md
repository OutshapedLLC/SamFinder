# SamFinder core (all modules of v0.1)

- **Owns:** everything in the [capability index](README.md). One Python package; the module boundaries are files, listed in [ARCHITECTURE.md §3](../ARCHITECTURE.md#3-modules).
- **Code:** `samfinder/` (backend), `samfinder/web/` (screens), `tests/`
- **Ideas:** [ideas/samfinder.md](../ideas/samfinder.md)

## What it does
AI Search (plan preview and editing, saved searches, run history), Opportunities (local filters, saved filters, export), opportunity detail (SAM.gov data, documents, AI analysis, decision, notes, reanalyze), Learning (preferences), Settings (keys, every setting, jobs, task, backup, summary, usage). See the [README](../../README.md).

## Interface
Screens call `services`, `pipeline`, `learning`, `scheduler` and `settings` only. All SAM.gov access goes through `sam/http.request`; all AI calls through `ai.complete_json`.

## Permissions
None: single user on a local machine (decision 0001).

## Rules implemented
BR-001 to BR-007, BR-010 to BR-014, BR-020 to BR-023, BR-030, BR-031, BR-040, BR-041 ([Register](../BUSINESS_RULES_REGISTER.md)).

## Recorded exceptions
- **Terminology lexicon in code (`lexicon.py`).** Word families, synonyms, NAICS/PSC codes and poor-fit terms are long curated lists that change with tuning, not daily use. They are the no-AI fallback; with AI on, the planner extends them per search and Karl edits every plan before it runs. Move them to the database if Karl wants to edit them in the app.
- **Fixed formulas, pending Karl's confirmation (Register: Proposed):** screen score = average of relevance and fit (BR-012); preference weight 0.5 + 0.5 per use, max 3 (BR-021); pre-score shape (`scoring.prescore`). Score weights and the low-capability cap are already settings.
- **Starting reminders (migration 5).** Three reminders (API key, registration renewal, finishing the registration takeover) are added once because Karl asked for them in the app. They are ordinary rows, editable and closable on the Reminders page.
- **Reason words list (`learning._REASON_STOP`).** Words that carry a reason's tone, not its subject ("we", "don't", "too", "in-house"), so they're never offered as rule phrases. It's language, not business data; the rule's points are a setting.
- **Learned-fit model shape (`fitmodel.py`).** Smoothed log-odds per word/code, averaged, with title and code features counted double. The numbers that matter (start, full strength, maximum points, minimum feature count) are settings; the shape is code.
- **Prescore cost:** the pre-score scans every candidate's text for every plan term. A substring check skips most regex scans (2,544 candidates in about 9 s).
