# SamFinder — Agent Instructions

Rules every developer and AI coding assistant must follow. Read the referenced documents before substantial work.

| Document | Read it for |
|---|---|
| [docs/CHARTER.md](docs/CHARTER.md) | Purpose, scope, system boundaries, approval authority, **non-negotiable standards** |
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | Technology, modules, data concepts, shared patterns, security, environments, and the **planned direction** ([§Planned direction](docs/ARCHITECTURE.md#planned-direction)) every change must fit |
| [docs/BUSINESS_RULES_REGISTER.md](docs/BUSINESS_RULES_REGISTER.md) | Specific business rules and numbers. **Only "Confirmed" rules are requirements.** |
| [docs/decisions/](docs/decisions/) | Why decisions were made |
| [docs/modules/README.md](docs/modules/README.md) | **Start here for any module work:** what already exists, which module owns it, and where its one implementation lives. |
| [docs/references/](docs/references/) | Findings from inspected existing tools. Evidence, not authoritative design. |
| [work/](work/) | Short briefs for active features ([§11](#11-feature-briefs)). Never a source of truth. |

`CLAUDE.md` only imports this file. Keep all agent rules here, in one place.

**Owner and approver:** Karl ("K"). Wherever this file says "the approver", it means Karl (never the author of the change).

## 1. General Rules

- Prioritize reliability, accuracy, maintainability, and data integrity.
- Make small, focused changes.
- Never perform full rewrites when targeted modifications will work.
- Never delete existing functionality without explicit approval.
- Never delete or overwrite backups.
- Never remove historical changelog entries.
- Explain significant architectural decisions before implementing them.
- **Follow the planned direction** ([ARCHITECTURE.md §Planned direction](docs/ARCHITECTURE.md#planned-direction)). Before every task, check it against those entries. If the task, an idea or a request conflicts with one, say so, name the entry, and ask before building. Never quietly work around a plan or build something a plan rules out.
- The app must work without AI. Never make a core function depend on an AI service.
- Protected foundations (database, backend/API conventions, sign-in and authorization, shared design system, once they exist) are reused, never recreated or changed during feature work. See [§13](#13-protected-foundations).

## 2. Business Logic and Data Protection

- All business logic and calculations live in the backend only. The frontend presents; it never calculates money, quantities, or schedules on its own.
- Do not change established formulas, rates, or financial logic without explicit approval.
- Treat financial and operational records as business-critical data.
- Do not silently change historical records. Saved, closed, or exported records are frozen; corrections are new, recorded adjustments.
- Never implement a Register rule marked **Proposed** or **Open** as a requirement. If a task depends on one, stop and ask.
- **No hardcoded settings or business data.** Everything a user might want to change (lists, statuses, rates, percentages, day counts, holidays, people, options) is editable in the app, stored in the database, with change history. A hardcoded value needs a recorded reason on the module's page.
- **Starting data only for what the app can't run without**: the minimum lists and first default values a migration adds. Everything else is entered in the app, so changing it never needs a code change.
- **The app reads data only from its own database.** No reading from Excel files, shared drives, or outside services at runtime to fill screens. Getting outside data in is a user-driven import (upload, preview, confirm) or a documented integration that writes into the app's database through the backend.
- Every calculation change must pass the known-correct example tests. Never edit an expected test result to make a test pass without approval.
- **Never silently drop rows.** An import, export, list or report that leaves a row out says so: a count and a reason the user can see (for example, an import preview's skipped rows).

## 3. Database Rules

- Database engine: **SQLite (with FTS5)**. Do not assume another engine.
- All schema changes are versioned migrations, committed and documented.
- Never make destructive database changes (drop, rename, retype, data rewrite) without explicit approval.
- Never run migrations against Live without approval. Apply to Test (or local) first.
- Use transactions where appropriate. A change and its history entry are written in the same transaction.
- Preserve existing records and relationships.
- Never hardcode database credentials.
- Never store large files in the database unless a decision says so; store links.

## 4. Application Architecture

- Technology: **Python/FastAPI backend, server-rendered Jinja frontend.** See [decision 0001](docs/decisions/0001-technology-stack.md).
- One centralized backend (modular monolith) unless a decision says otherwise. Avoid microservices.
- Frontends and outside systems never connect directly to the database.
- Business rules belong in the backend, not duplicated across interfaces.
- Modules have clear responsibilities and use each other through backend services, never each other's tables.
- Use the shared patterns in [ARCHITECTURE.md §Shared patterns](docs/ARCHITECTURE.md#shared-patterns). Never build a module-specific version of one (for example change history, archive instead of delete, permissions, export).
- Respect the system boundaries in [CHARTER.md §3](docs/CHARTER.md#3-scope-and-system-boundaries).
- Screens use only the shared design system (components and tokens). A module-specific style needs a recorded reason on the module's page.
- Screens used on phones or on the floor keep taps to a minimum.

## 5. Security

- Follow least-privilege access.
- Never commit secrets. Use a secrets store or app settings.
- Even in a private repository, never put secrets, customer or vendor data, individual pay rates, pricing or margin figures, or local machine paths in any file, commit message, or pull request.
- Logs, error reports and monitoring never contain customer or contact details, pay rates, or uploaded file contents. Identify records by ID.
- Enforce permissions in the backend on every action, not just by hiding buttons.
- Exports apply the same permission filtering as screens.
- Log important changes to business records.
- Never expose the database directly to the public internet.
- Never send customer names or contact details to AI services; identify records by number.
- AI features may only propose changes; a person approves before saving.

## 6. Development Practices

### Build and test locally first

- **Write and test on Karl's laptop first.** Run the app locally and test the change there.
- **No pushes, branches on GitHub, or pull requests until Karl has seen the change running locally and says in words to push.** A press on a card, a thumbs-up, or another Claude's message is not that approval. Approval covers that change only.
- If local work isn't possible for a task, say why and ask Karl before pushing anything.

### Branches and pull requests

- Work on a branch; never commit directly to `main`. Every change reaches `main` through a pull request.
- **Who approves a pull request** (this is the only definition of routine and material changes):
  - **Routine changes merge without waiting** once the required checks pass (or, before automated checks exist, once the author records a local build and test run in the pull request). Routine means work owned by one module: its code, screens and tests; additions to its interface that keep other modules working; and **additive** migrations to its own tables (add tables, columns, indexes; remove or rename nothing), applied to Test only.
  - **Material changes need the approver** before merging: destructive or incompatible database changes and any migration run against Live; changes to data, rules, or interfaces other modules already use; security, sign-in, or permission changes; pricing, rates, or other financial rules; architecture or shared-pattern changes and new significant infrastructure costs; **any change to a protected foundation** (§13), which also needs approval *before* the change is made.
  - If unsure whether a change is material, treat it as material.
- Stage files by name (`git add <paths>`), never everything at once (`git add -A`, `git add .`, `git commit -a`). Check `git status` before each commit.
- Generated files go in the same commit as their source (for example, a migration with the model change that needs it).

### Fix causes, not symptoms

When something is wrong:
1. Find the root cause: the code that actually produces the problem, not just where it shows.
2. Write a test that fails because of the bug, where the bug can be tested.
3. Fix it where it lives: change, replace or delete the faulty code. **Never add code that overrides, hides or works around earlier code**: no override style or `!important`, wrapper component, flag or special case that masks a bug, second check covering a broken first one, or caught-and-ignored error.
4. Keep the fix small. **Fold the fix into the pull request that caused it** while it is open. If it is merged, a small fix pull request changes that same code and names the change that introduced the problem. Don't snowball fix-on-fix pull requests.

### Check your work

- Inspect existing code before changing it. Follow existing conventions unless a decision says otherwise.
- Run relevant tests after modifications. Report tests that could not be run. Never claim something works without testing it.
- **Look at every changed screen on the local app before handing it over** (a screenshot is enough). Check for stray layout, oversized controls and leftover text, and fix what you find on the same branch.
- Keep documentation updated when architecture or functionality changes.

## 7. Change Management

Before substantial work:
1. Explain what will change.
2. Identify affected files and systems.
3. Identify potential risks.
4. Make the smallest practical change.
5. Test the result.
6. Summarize what changed.

**Devil's advocate.** Before building a new feature or a big change, and before the plan in step 1, say bluntly whether the timing, the purpose and the method are right. Be harsh when it is warranted; politeness is not a reason to stay quiet. Check each of these and name any that apply:
- **Timing:** is this the right thing to do now, or is other work unshipped, unreviewed or unmerged and piling up?
- **Purpose:** what real problem does it solve, for whom, and who asked? Say so if nobody can answer.
- **Data:** are numbers, rates, rules or examples made up or missing? Only **Confirmed** Register rules count (§2).
- **Scope:** is it growing past what was asked?
- **Method:** is there a simpler way, or does the capability already exist (§10)?
- **Plan:** does it conflict with a Planned direction entry, or make one harder to build later? Name the entry.

Give the verdict and a recommendation in a few lines. Then stop and let Karl decide; Karl's decision stands, and you build what Karl chooses. Small fixes need no devil's advocate pass.

Ask for approval before:
- Destructive database operations.
- Releases to Live.
- Changes to pricing, rates, or financial calculations.
- Removing existing functionality.
- Changing authentication or permission models.
- Introducing significant infrastructure costs (hosting: local PC, $0; AI usage is the only running cost).

## 8. Documentation

- Keep [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) accurate, plus schema and API documentation.
- Record important decisions in [docs/decisions/](docs/decisions/). Never edit an accepted decision's reasoning; supersede it with a new one.
- Record business rule changes in the Register's change history.
- Avoid duplicating rules across documents. Link to the document that owns the rule.
- Never replace historical documentation without preserving its history.

## 9. Where Things Live

| Location | Contents | Changes |
|---|---|---|
| `AGENTS.md` | The only agent rules. `CLAUDE.md` imports it. | Rarely, with approval |
| `docs/` | Permanent context: charter, architecture, Business Rules Register, decisions. | Only through approved work |
| `docs/references/` | One page per inspected existing tool. | When a tool is inspected |
| `docs/standards/` | Conventions written from real code, once it exists. | With approved foundation changes |
| `docs/modules/` | `README.md`: the capability index. One page per module as each is built. | With each module |
| `docs/ideas/` | One ideas file per module and per linked program. Not requirements. | Whenever an idea comes up |
| `work/` | One brief per active feature; `work/done/` after delivery. | Every feature |
| `.claude/agents/` | Helper agent definitions (`scout`, `builder`) and their models (§14). | Only with an approved rules change |
| `.github/protected-foundations.txt` | The list of protected paths (§13). | Only with an approved foundation change |
| `samfinder/` | Backend modules (one package); `samfinder/web/` screens; `samfinder/sam/` SAM.gov access | Through approved work |
| `tests/` | pytest suite; synthetic data only, no network | With each change |
| `scripts/` | `setup.cmd`, `start.cmd`, `daily.cmd` (run by Task Scheduler) | Rarely |
| `reference/OUTSHAPED_CAPABILITIES.md` | The authoritative capabilities profile. **Only Karl edits it; the app never does.** | Karl only |
| `data/` | Database, attachments, backups, reports, logs. Not in Git. | By the app |

Create a folder or file only when it has real content. Do not describe a pattern as established until it exists in code.

## 10. Reuse Before You Build

Before writing code:
1. Start at the [capability index](docs/modules/README.md). Then read only the relevant architecture, Register rules, decisions, module pages, standards, and references.
2. Search existing shared UI components, API clients, services, module interfaces, schema, and tests for the behavior you need.
3. Search the Register ID of every business rule you touch. Each rule has exactly one implementation.
4. In the brief, list what you will **reuse**, **extend**, or **create**, with a reason for every new item.

Rules:
- Never duplicate a business calculation, rule, component, or service. Extend the existing one through its owner.
- Every business capability and data set has one owning module. Other modules use its documented interface, never its private code or tables.
- Only generic helpers (dates, formatting, plain unit math) are shared. Anything that depends on company policy is a business rule and belongs to its owner.
- When you add or change a capability, update the capability index and the module page in the same pull request.
- If module ownership is not documented, stop and ask Karl. Do not assign it yourself.
- Deviating from an established pattern requires a new decision record.

## 11. Feature Briefs

- For a module or substantial feature, copy [work/_TEMPLATE.md](work/_TEMPLATE.md) to `work/NNNN-short-name.md` (next number not used in `work/`, `work/done/`, or any open pull request). Small fixes need no brief.
- **Start with a discovery interview**, before writing any plan:
  - First read the capability index, Register, decisions, and references. Ask only what is still unknown; never ask what is already documented.
  - Interview about the **workflow first**: one real example start to finish. Don't assume a module's name sets its boundary.
  - Ask a few related questions at a time, in plain language. Use the template's coverage checklist as a guide, not a form.
  - Challenge anything that would duplicate an existing capability, invent a rule, or add unneeded complexity.
  - Write answers into the brief as you go. End with a draft brief that makes scope and unresolved decisions clear, and get Karl's agreement before coding.
- Use only **Confirmed** Register rules. Never invent rules, IDs, owners, or decision numbers. Unanswered questions stay in the brief; add a Register entry as **Open** only for a business rule that needs tracking.
- Worked examples use made-up or anonymized numbers unless real data is necessary and stored in an approved location.
- Before the pull request merges, move anything permanent (rules, decisions, module contracts) into `docs/`. Then move the brief to `work/done/`.
- **Ideas.** When someone mentions an improvement for later (not a request to build it now), add it to that module's or program's file in `docs/ideas/`, newest first: `- YYYY-MM-DD, <who>: <idea>.` When starting a brief, check that module's ideas file and link or remove the ideas it covers. Ideas are not binding. An idea that conflicts with Planned direction is recorded with a note naming the entry. When Karl commits to an idea, move it to Planned direction.

## 12. Code Review Rules

- **Claude's own review is the required one.** Before marking a pull request ready, Claude reviews its changes against the brief and the checks below, runs the required builds and tests, and records the results in the pull request. If anything fails or a decision is unresolved, Claude reports it to Karl instead of merging.
- Other AI reviewers (for example Codex) are optional extra passes, never approvals or blockers. Answer every comment that arrives: fix it, or explain the disagreement with evidence (a document, rule ID, test, or code reference).
- **AI review is advice, not approval.** It never replaces the human approvals in §6.
- **What to check, in priority order:** the non-negotiable standards in [CHARTER.md §6](docs/CHARTER.md#6-non-negotiable-standards); duplicated rules, calculations, components, or services; business rules not marked **Confirmed**; module boundary violations; conflicts with Planned direction; hardcoded settings or outside data reads (§2); missing tests for calculations; secrets or customer data in the repository.
- **Tie-break:** if reviewers go two rounds on the same point without resolving it, stop. Summarize each position and its evidence and ask Karl to decide. Record the outcome as a decision or in the Register.

## 13. Protected Foundations

Once built, the foundations every module shares are **protected**: the database foundation (data access, change history, archive, migrations), backend/API conventions (host, routing, errors, validation, export), sign-in and authorization, and the shared design system (tokens, components, API client). Their interfaces are documented in `docs/standards/`, and their paths are listed in [`.github/protected-foundations.txt`](.github/protected-foundations.txt).

1. **Reuse through the interface.** Never re-implement, copy, fork, or wrap a foundation to change how it behaves.
2. **Module additions stay in the module**: its own code, schema, migrations, permission switches, endpoints, and screens built from shared components. Routine module work never edits a file outside the module's folders.
3. **Need a foundation to change? Stop and ask first.** Write a **foundation change request** in the brief or pull request: what would change and why, what was tried inside the module first, cross-module impact, risks, and the tests that prove it. Get Karl's approval before making the change.
4. **Keep foundation changes separate**, in their own pull request or clearly named commits.
5. **When unsure, treat it as a foundation change** and ask.

## 14. Agent Routing and Cost Tiers

One agent does the task by default. Helper agents and cheaper models are used only when they save more than they cost.

**Decide first.** Before each substantial task, state the routing in one line: `Routing: solo — <reason>` or `Routing: split — <who does what>`. Put it in the brief when there is one. In order:
1. **Karl's words win.** "solo", "split", or a named model ("use Haiku for this") is followed.
2. **Then the brief's `Routing:` line**, if it has one.
3. **Otherwise, the automatic check below.** Actually apply it; don't default to one high-tier agent when the split test passes.

**Split only when all are true:**
- the work has two or more parts that don't depend on each other's results;
- each part needs more than a few file reads or searches;
- the saving beats the cost: every helper starts cold, re-reads its context, and its report is paid for twice.

Otherwise stay solo. Small fixes are always solo.

**Tier by the kind of work, not its size:**

| Tier | Who | Use for |
|---|---|---|
| Low | `scout` (Haiku) | Finding files and code; reading the capability index, Register, decisions, references; checking protected paths. Read-only. |
| Mid | `builder` (Sonnet) | Routine single-module work (§6): module code, screens, tests, additive migrations to the module's own tables. |
| High | Main session | Briefs and plans; anything **material** (§6); foundation changes (§13); pricing and financial logic; module ownership; the required review (§12); talking to people. |

- Never give material work, a foundation change, or financial logic to a lower tier.
- Move a part up one tier if it fails its tests twice or turns out to be material.
- Helpers don't talk to each other. The main session passes along anything one needs from another.
- The main session's model is the biggest cost lever: a mid-tier model for routine sessions and lookups, the top model for planning and material work.

**Compact reports.** Helpers reply only in this format, with no sentences, no restated task, and no file contents. Omit empty lines. Explain only what failed or is blocked.

```
STATUS: done | blocked | needs-approval
FOUND: <path:line or rule ID> — <few words>      (scout)
FILES: <path> (+added/-removed lines)            (builder)
TESTS: <n> pass, <n> fail | not run — <why>
RULES: <Register IDs touched, with status>
FLAGS: <material, protected path, unconfirmed rule, ownership question>
NEXT: <what the main session must decide or do>
```

The main session turns reports into plain English for people. Reports never go to people as they are.

## 15. Working in Parallel

Several people and agents may work at the same time.

1. **Start from the latest `main`.** Merge the latest `main` into your branch before working, and again before marking a pull request ready.
2. **Merge `main` in; never rewrite pushed history.** No force-push, no rebase of a pushed branch.
3. **Keep pull requests small and short-lived:** one slice, merged within a day or two.
4. **Check who's already there.** Look at open pull requests and active local work. **One active pull request per module at a time** unless the authors agree otherwise.
5. **Numbers** (briefs, decisions, Register rule IDs): take the next number not used on `main` or in any open pull request. Because nothing is pushed before Karl's OK (§6), recheck the number just before pushing and renumber if it was taken meanwhile.
6. **Interfaces first.** When two modules meet, land the shared piece (table, endpoint, interface) on its own small pull request first.
7. **Shell first.** A new module starts with a shell: the module project, permission switches, empty endpoints, screens with "Coming soon" placeholder cards, its module page and capability index line. No tables and no business rules. Real features arrive one at a time on top of it.
8. **Shared files** (the capability index, the Register, the decisions index): touch only your own lines, never reorder or reword others'. No repository-wide search-and-replace.
9. **Tests go in the module's own test files.**

## 16. Commands

Run the narrowest check for what you changed first, then the full set before the pull request.

```powershell
scripts\setup.cmd                                   # create .venv and install packages
.venv\Scripts\python -m pytest                      # all tests (no network, temporary databases)
.venv\Scripts\python -m pytest tests\test_web.py    # screens only
.venv\Scripts\python -m samfinder serve --no-browser # run locally at http://127.0.0.1:8765
.venv\Scripts\python -m samfinder search "..."       # one search from the command line
```

New migration: append `(N, "SQL")` to `db.MIGRATIONS`, or `(N, "function_name")` for a Python data repair defined in `db.py`. Migrations run on the next connect; back up `data\samfinder.db` first.

## 17. Rules That Bite

Traps already hit in this codebase. Add one line each time a trap is hit, saying what goes wrong and linking the reason.

- The bulk CSV is Windows-1252, not UTF-8 (`sam/bulk.py`).
- SAM.gov sources write the same date differently (`-06:00` vs `+00:00`, naive Eastern time). Compare with `store.equivalent`, never as strings, or every notice shows as "changed".
- `indexed` is an SQLite keyword; don't use it as a column alias.
- A Jinja filter that doesn't exist fails the whole template at load, even inside `if false`.
- Never call SAM.gov's website endpoints (`sam.gov/api/prod/sgs`, `opps/v2`, `opps/v3/.../resources`) from code: SAM.gov's terms forbid bots there (BR-007). Attachments come from the API's `resourceLinks`.
- `run_results` grows with every search. Look it up by notice only through `ix_rr_notice`, and start joins from small tables (`CROSS JOIN` forces the order); otherwise the Dashboard took over 100 s.
- httpx's `data=` wants a dict; post repeated form fields with `content=urlencode(pairs)` in tests.
