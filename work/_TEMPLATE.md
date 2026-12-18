# NNNN — Feature or module name

> Copy this file to `work/NNNN-short-name.md` (next number not used in `work/`, `work/done/` or any open pull request).
> Keep it short. This brief is working context, never a source of truth: anything permanent
> moves into `docs/` before the pull request merges. See [AGENTS.md §11](../AGENTS.md#11-feature-briefs).

- **Requested by / date:**
- **Owning module:** _(confirm with Karl if not already in `docs/ARCHITECTURE.md` or `docs/modules/`)_
- **Material change?** yes / no, as defined in [AGENTS.md §6](../AGENTS.md#6-development-practices). If yes, Karl approves the Plan before building.
- **Routing:** solo / split — _(who does what; [AGENTS.md §14](../AGENTS.md#14-agent-routing-and-cost-tiers))_
- **Devil's advocate:** _(verdict on timing, purpose, data, scope, method, plan, and Karl's decision; [AGENTS.md §7](../AGENTS.md#7-change-management))_

## 0. Discovery coverage (guide, not a form)

Interview the requester first. Ask only what applies and isn't already documented:

- **Workflow:** one real example start to finish, including exceptions. Which module should own each step?
- **Purpose:** the problem it solves and what success looks like.
- **People:** who uses it, which roles, on what device (desk or phone).
- **Reuse:** which data, rules, and screens already exist (capability index), and what is truly new.
- **Rules and math:** which Register rules apply, any new business rules, and worked examples.
- **Settings:** which values, lists or options users must be able to change in the app (nothing hardcoded).
- **Control:** gates, approvals, who can see what (money, rates), what needs history.
- **Outputs:** screens, reports, exports, notifications. _(only if relevant)_
- **Connections:** outside systems. _(only if relevant)_
- **Existing data:** what lives in spreadsheets or other tools today, and how it gets imported. _(only if relevant)_
- **Out of scope:** what this deliberately won't do.

## 1. Requirements

- **Goal and users:**
- **Workflow (plain words):**
- **Acceptance criteria:** include worked examples where a calculation is involved (made-up or anonymized numbers).
- **Sources:** links to the request, reference pages, files, or people.
- **Business rules used:** Register IDs with status **Confirmed** only.
- **Open questions:** anything unresolved stays here. Never invent rules.
- **Agreed with requester:** _(scope and business decisions confirmed: name, date)_

## 2. Plan

- **Inspected:** the [capability index](../docs/modules/README.md) first, then existing code, shared components, module interfaces, schema, tests, and references.
- **Reuse:** existing pieces used as-is.
- **Extend:** existing pieces changed, and who owns them.
- **Create:** new pieces, each with a reason why nothing existing fits.
- **Data and contracts:** schema changes, owned data, interfaces other modules will call.
- **UX:** which shared components and page patterns the screens use.
- **Security, permissions, history:**
- **Migration and compatibility:**
- **Tests and checks:** which tests prove each acceptance criterion.
- **Docs to update:** module page, capability index, Register, decisions, architecture.
- **Foundation change request:** _(only if a protected foundation must change; [AGENTS.md §13](../AGENTS.md#13-protected-foundations))_
- **Approval:** _(name and date, material changes only)_

## 3. Review

- [ ] Every acceptance criterion and worked example has a passing test or a recorded manual check.
- [ ] Every changed screen checked on the local app; Karl has seen it and said to push.
- [ ] Nothing duplicated: no business rule, calculation, component, or service recreated.
- [ ] No hardcoded settings or data; nothing read from outside the app's own database.
- [ ] Shared patterns followed; module boundaries respected.
- [ ] Permissions enforced in the backend; history and archive applied.
- [ ] Capability index and module page updated; permanent docs and Register updated.
- **Completion summary:**
- **Pull request:**

_After merge, move this file to `work/done/`._
