# SamFinder — Charter

- **Owner:** Karl
- **Approvers:** Karl
- **Last updated:** 2026-12-17

## 1. Purpose

Outshaped can make many physical things the federal government buys: shells, domes, enclosures, foam and composite parts, exhibits, sculptures, molds, training aids. Those needs are rarely posted under words like "fabrication". They hide in Sources Sought notices, renovation projects, exhibit contracts and attachments. Keyword searches on SAM.gov miss most of them, and reading everything is impossible.

SamFinder lets Karl describe the object in plain words. It searches the whole active SAM.gov catalog by meaning, reads attachments only for the promising notices, and explains each match against the Outshaped capabilities profile. It runs locally and daily, and remembers what it has seen and what Karl decided.

## 2. Objectives (in priority order)

1. **Find relevant opportunities that keyword search misses**, including Sources Sought and notices where the physical work is only in the attachments.
2. **Keep cost low:** free deterministic retrieval and scoring first, cheap AI screening next, expensive document analysis only for a few candidates.
3. **Explain every result:** how it was found, what is documented versus inferred, and how it fits Outshaped.
4. **Stay current on its own:** daily refresh, new and changed notices, deadlines, a short daily summary.
5. **Learn from Karl's decisions** without silently changing the capabilities profile.

## 3. Scope and system boundaries

**In the app:** the local catalog of SAM.gov Contract Opportunities, search plans and saved searches, run history and transparency records, attachment text, AI analyses, Karl's decisions, notes and learned preferences, and settings.

**Outside the app** (the app links to or exchanges with these, and never takes their job):

| System | Owns | How the app connects |
|---|---|---|
| SAM.gov | The official opportunity records and attachments; entity registration | Read-only: official bulk extract and official API only (BR-007). Never automates the website, never uses Karl's SAM.gov login. Links to each notice. Never submits anything. |
| AI provider (Anthropic, OpenAI-compatible, or local model) | Nothing | Sends notice text and attachment excerpts for analysis; email addresses and phone numbers are removed first. |
| `reference/OUTSHAPED_CAPABILITIES.md` | Outshaped's capabilities profile | Read at analysis time. Only Karl edits it. |
| ERP / CRM | Bids, customers, quotes | None yet. Export to CSV / Excel. |

## 4. Users and authority

| Who | Uses the app for |
|---|---|
| Karl | Searching, reviewing, deciding Pursue / Investigate / Skip, settings |

### Approval authority for the app itself
- Material changes, releases, foundation changes: Karl (see AGENTS.md §6).
- Business rules: the owner listed on each rule in the [Register](BUSINESS_RULES_REGISTER.md).

## 5. Guiding principles

- One pattern per problem: one implementation of each rule, component and service.
- Everything a user might change is editable in the app, not in code.
- The app reads only from its own database. SAM.gov data arrives through the backend's import and search jobs and is stored before it is shown.
- Simple and plain beats clever.
- The app works without AI.
- Never invent values, sizes, quantities, specifications or deadlines. Facts, inferences, estimates and unknowns are labelled.
- Never claim a search is complete.

## 6. Non-negotiable standards

1. **Business logic lives only in the backend.** Screens never calculate scores on their own.
2. **No screen or outside system connects to the database directly.**
3. **Every change to a decision, note, setting or preference is recorded** (old value, new value, when). Single user, so "who" is always Karl.
4. **Opportunity history is kept:** revisions of a notice are recorded, never overwritten silently.
5. **No hardcoded settings or business data.** Limits, weights, thresholds, models and sources are in Settings.
6. **The app reads data only from its own database** when showing screens.
7. **No customer contact details are sent to AI services.**
8. **No secrets in code or Git.** Keys live in Windows Credential Manager. The server listens only on this PC.
9. **Every list can be exported** to CSV and Excel.
10. **Synthetic test data is always labelled** and never mixed into real results.

Dropped from the template: permissions and sign-in (single user on a local machine, see decision 0001); Test/Live environments (local app, no shared deployment).

## 7. Delivery phases

| Phase | Delivers | Done when |
|---|---|---|
| 0 | Retrieval, search plan, document extraction, scoring proven on real data | Real searches return relevant notices; tests pass (done 2026-12-17) |
| 1 | Local web interface, saved searches, decisions, learning, daily task, summary | Karl has run it with his own keys and reviewed results |
| 2 | Tuning from real use: lexicon, weights, prompts | Karl reports few misses and little noise over a month |

## 8. Success measures

- Karl finds opportunities he would not have found by keyword search (tracked through Pursue / Investigate decisions).
- AI cost stays within a budget Karl sets (shown in Settings → AI usage).
- The daily summary is worth reading: most items get a decision rather than being ignored.

## 9. Out of scope

- Bidding, proposal writing, or submitting anything to SAM.gov.
- Entity registration (see [references/sam-entity-registration-notes.md](references/sam-entity-registration-notes.md)).
- Sources other than SAM.gov (state portals, GSA eBuy, DIBBS). Possible later; see ideas.
- Multi-user use and hosting.
