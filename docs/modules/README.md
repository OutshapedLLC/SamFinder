# Module and Capability Index

**Start here before building or changing any module.** This is the map of what already exists, which module owns it, and where its single implementation lives. It is development context for people and coding agents, not part of the running app.

## How to use it

1. Look up every capability your feature needs: data, rules, formulas, screens, services.
2. If it's listed, **use its owner's interface**. Never re-implement it, copy it, or read the owner's tables directly.
3. If it's listed but doesn't quite do what you need, **extend it through its owner**. Adding to an interface is routine; changing or removing something other modules already use is material ([AGENTS.md §6](../../AGENTS.md#6-development-practices)).
4. If it isn't listed, check [ARCHITECTURE.md §3](../ARCHITECTURE.md#3-modules) for the planned owner and confirm ownership with Karl before building.
5. When your pull request adds or changes a capability, update this index and the module's page in the same pull request.

This page only points to modules, their pages, and their code. It never restates a rule or formula.

## Capability index

| Capability | Owning module | Interface (where in code) | Register rule IDs | Module page |
|---|---|---|---|---|
| Settings with history; secrets | core | `settings.get / set_value / get_secret / set_secret` | — | [core](core.md) |
| Schema, migrations, connections | core | `db.migrate`, `db.get_conn`, `db.tx` | — | [core](core.md) |
| SAM.gov calls with daily budgets | sam | `sam/http.request`, `usage_today` | BR-006 | [core](core.md) |
| Bulk catalog import | sam | `sam/bulk.refresh_if_stale`, `import_csv` | — | [core](core.md) |
| Official API search / description / attachments | sam | `sam/api.search`, `sweep_recent`, `fetch_description`, `lookup_attachments`, `download` | BR-006, BR-007 | [core](core.md) |
| Opportunity upsert, de-duplication, revisions | store | `store.upsert`, `store.equivalent` | BR-030, BR-031 | [core](core.md) |
| Terminology, sizes, codes | search | `lexicon.*` | — | [core](core.md) |
| Search plan (AI or lexicon) | search | `planner.make_plan`, `plan_terms` | BR-002 | [core](core.md) |
| Candidate retrieval and filters | search | `retrieval.local_fts`, `local_codes`, `remote_*`, `filter_sql` | BR-001 | [core](core.md) |
| Pre-score and overall score | search | `scoring.prescore`, `overall_score` | BR-010, BR-011 | [core](core.md) |
| Attachment download and text extraction | documents | `documents.discover`, `fetch_all`, `extract_text` | — | [core](core.md) |
| Nightly attachment indexing | documents | `indexer.run` | — | [core](core.md) |
| AI provider calls | ai | `ai.complete_json`, `ai.available` | — | [core](core.md) |
| AI screening and deep evaluation | ai | `evaluation.screen`, `evaluation.deep` | BR-003, BR-012 to BR-014 | [core](core.md) |
| A search run end to end | search | `pipeline.execute` | BR-003 to BR-005 | [core](core.md) |
| Results queries, saved searches, decisions | services | `services.*` | — | [core](core.md) |
| Learned preferences | services | `learning.*` | BR-020, BR-021 | [core](core.md) |
| Learned fit from Good / Bad marks | services | `fitmodel.train`, `adjustment`, `top_signals` | BR-022, BR-023 | [core](core.md) |
| Review queue (suggestions to mark) | services | `services.review_queue` | BR-022 | [core](core.md) |
| Rule from a typed reason | learning | `learning.rule_suggestion`; saved with `save_preference(source="reason")` | BR-024 | [core](core.md) |
| Reminders with steps | services | `reminders.*` | BR-040, BR-041 | [core](core.md) |
| Daily automation, summary, backup, task | automation | `scheduler.*` | — | [core](core.md) |
| CSV / Excel export | services | `export.to_csv`, `to_xlsx` | — | [core](core.md) |
| Synthetic test data | tests | `synthetic.load`, `revise` | — | [core](core.md) |
| Screens | web | `samfinder/web/` | — | [core](core.md) |
