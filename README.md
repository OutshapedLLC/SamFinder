# SamFinder: Outshaped SAM.gov Opportunity Finder

Finds federal contract opportunities on SAM.gov that Outshaped could make, by **meaning** rather than exact keywords. Describe the object in plain words ("a dome or cover about 4–8 feet across, 1 foot tall"). SamFinder then turns that into a search plan you can edit, searches the whole active SAM.gov catalog, reads attachments for the promising notices, and scores each one against the Outshaped capabilities profile ([reference/OUTSHAPED_CAPABILITIES.md](reference/OUTSHAPED_CAPABILITIES.md)).

It runs on your own PC, in your browser, at `http://127.0.0.1:8765`. It does not need Claude Desktop, ChatGPT or any chat app open. A daily Windows task keeps it up to date.

## How a search works (cheap first, expensive last)

1. **Plan.** Your description becomes an editable plan: object types, synonyms, procurement wording, sizes in all units, NAICS/PSC codes, notice types and queries, each with the reason it was chosen. With AI it is written by the planner model; without AI, by the built-in terminology lexicon. Nothing is narrowed without being shown to you.
2. **Retrieve (free).** Searches the local copy of every active SAM.gov notice (the daily bulk extract, about 60,000 notices with full descriptions), plus SAM.gov's own full-text search, plus a few official-API title searches when you have a key. Duplicates are merged.
3. **Pre-score (free).** Every candidate gets a deterministic score: words in the title and text, sizes in range, matching codes, Outshaped capability words, and penalties for poor fits (spare-part buys, services, installation-only).
4. **AI screen (cheap).** The best few dozen are screened in batches by a cheap model. Results are cached, so unchanged notices are never paid for twice.
5. **Deep analysis (expensive, few).** Only the top few (default 8) get attachments downloaded and read, plus a full evaluation by the strong model. Each one is marked **"description + attachments"** or **"description only"**.

Every run page shows what was searched, how many records were found, removed as duplicates, screened and analyzed, which attachments failed and why, and the limitations of that run. No search is ever called complete.

---

## 1. Install (once)

You need **Python 3.12** for Windows from https://www.python.org/downloads/. During install, tick **"Add python.exe to PATH"**.

1. Open the `SamFinder` folder.
2. Double-click **`scripts\setup.cmd`**. It creates the `.venv` folder and installs the packages (a few minutes).
3. Double-click **`scripts\start.cmd`**. Your browser opens SamFinder.

The first time, go to **Settings** and click **Refresh catalog now**. It downloads the SAM.gov extract (about 230 MB, a few minutes) and loads it. After that the daily task keeps it fresh.

## 2. Keys and accounts (what you need to supply)

All keys are typed into **Settings → Keys** and stored in **Windows Credential Manager**, never in a file. You can also set them from a terminal: `.venv\Scripts\python -m samfinder set-secret sam_api_key`.

| Key | Needed? | Where to get it |
|---|---|---|
| **SAM.gov API key** | Optional, recommended | Sign in at sam.gov → click your name (top right) → **Account Details** → **API Key** → enter your password → copy the key. Without a SAM.gov role the key allows about **10 calls a day**, so the app limits itself to 10 (Settings → *API daily limit*). After Outshaped's entity registration gives you a role, raise the limit (about 1,000/day). |
| **Anthropic API key** | Recommended (this is the "AI") | https://console.anthropic.com → **API Keys** → **Create Key**. Add a payment method and a monthly spend limit there. Then in Settings set **AI provider = anthropic**. |
| OpenAI key | Only if you'd rather use OpenAI | Set AI provider = `openai_compatible`, keep the base URL `https://api.openai.com/v1`, and set the model names. |
| Email password | Only to email the daily summary | Your mail provider's SMTP password or app password. |

Click **Test AI** and **Test SAM.gov key** after saving. The SAM test uses one of the 10 daily calls.

**Without any keys** SamFinder still works: the catalog, the lexicon planner and the free pre-score. Results are rougher, because nothing reads the meaning or the attachments.

## 3. Daily use

- **AI Search:** type what you're looking for, click **Preview search plan**, change anything, then **Run search**. To keep it, give it a name and **Save saved search** (choose *Run daily* to include it in the daily task).
- **Opportunities:** every notice a search surfaced, with filters (score, category, material, deadline, agency, prime/sub potential and more). The filters only read the local database and never spend SAM.gov calls. Save filter combinations, and export to CSV or Excel.
- **Opportunity page:** the SAM.gov information and link, description, attachments (with extracted text), the AI analysis with every fact marked *documented / inferred / estimated / unknown*, scores, and how it was found. Mark **Pursue / Investigate / Skip** with an optional reason, **Save**, add **Notes**, or **Reanalyze**.
- **Review:** the open notices most likely to fit that you haven't marked yet. Click **Good**, **Maybe** or **Bad**, with a reason if you like. After 3 Good and 3 Bad marks the app starts adjusting every search's ranking by itself, more strongly as marks add up. Type your own reason and the app offers to turn it into a rule (for example "lower notices that mention sole source by 5 points"); nothing is saved until you click **Save rule**. With an AI key, the AI screening also reads your marks and reasons as examples.
- **Reminders:** things to do outside the app (replace the SAM.gov API key every 90 days, renew the registration yearly), each with short steps and links. Due ones show on the Dashboard; click **Done** when finished.
- **Learning:** what your decisions taught the app, including the words and codes your Good / Bad marks point to (click **Ignore** on any coincidence). Every item can be edited or switched off. Learned preferences guide the AI and the pre-score. They **never** change the capabilities profile; change that file yourself if Outshaped's capabilities change.

## 4. Automatic daily run

Settings → **Install daily Windows task**. It runs `scripts\daily.cmd` every day at the time in Settings (*Schedule time*, default 06:30), even when the browser is closed. You must be logged in to Windows unless you change the task in Task Scheduler. If you change the time later, click **Install daily Windows task** again. Each daily run:

1. refreshes the SAM.gov catalog (only notices that are new or changed count as new);
2. sweeps the last few days through the official API (if a key is set);
3. reads attachments of notices whose description is too short to judge (no AI, capped per day);
4. runs every saved search set to *Run daily*;
5. re-screens notices that changed (new deadline, amendment);
6. writes the daily summary (`data\reports\summary-DATE.html`, emailed if set up): new matches, changed notices you care about, deadlines coming up;
7. backs up the database.

Log: `data\logs\daily.log`. Remove the task with **Remove task**.

## 5. Changing the AI provider

Settings → **AI provider**:

- `anthropic`: Claude. Defaults: `claude-opus-5-5` for planning and deep analysis, `claude-haiku-5-5` for screening.
- `openai_compatible`: any server that speaks the OpenAI chat API. For a **local model** with Ollama, set the base URL to `http://localhost:11434/v1` and the model names to models you have pulled (for example `llama3.1:70b`). LM Studio uses `http://localhost:1234/v1`. No key is needed for local servers.
- `none`: no AI; deterministic search and scoring only.

Model names and effort levels are in Settings. Settings → *AI usage* shows calls and tokens per day.

**What is sent to the AI:** notice text, attachment excerpts, the capabilities profile and your learned preferences. Email addresses and phone numbers are removed first.

## 6. Backup and restore

- The whole app state is one file: `data\samfinder.db`. Attachments are in `data\attachments\` (they can be downloaded again).
- **Back up database** in Settings, or the daily task, writes a copy to `data\backups\`. Old backups are never deleted automatically; delete old ones yourself when the folder grows.
- To restore: close SamFinder, copy a backup over `data\samfinder.db`, start again.
- To move SamFinder to another PC, copy the whole folder, run `scripts\setup.cmd` there, and enter the keys again (they live in Windows, not in the folder).

## 7. Testing

```powershell
.venv\Scripts\python -m pytest
```

The tests use ten **synthetic** opportunities (a dome without the word "dome" in the title, fabrication buried in an attachment, poor fits, a revised notice, and others) in a separate temporary database. You can also load them into the app (Settings → **Load synthetic test data**). They are always labelled *synthetic* and only appear when you tick *Synthetic test data*.

## 8. Known limitations

- **No search is complete.** Notices that only mention the physical work inside attachments are found only after the attachment indexer has read them (150 notices a day by default), or when they rank high for other reasons.
- **Restricted attachments** (controlled or export-controlled) need a signed-in SAM.gov user with approved access. They are listed as *restricted* and not read.
- **External portals** (PIEE, NECO, agency sites) are not followed. Those attachments show as *link*.
- **No OCR.** Scanned PDFs show as *no_text*.
- **Only official SAM.gov sources.** SAM.gov's terms rule out bots on its website, so SamFinder uses only the daily bulk download and the official API (rule BR-007). Attachments are read through the official API, so without a SAM.gov API key they aren't read at all, and with a personal key (about 10 calls a day) only a few notices' attachments are read each day. See [docs/references/sam-gov-api.md](docs/references/sam-gov-api.md).
- **The official API allows about 10 calls a day** on a personal key without a role. The app uses them sparingly.
- **The bulk extract is about a day behind.** The API sweep covers the gap only when a key is set.
- **AI quality depends on the model** and has not yet been checked on real data with a live key.
- **Scores are a guide.** Contract values, quantities and sizes are shown only when a document states them; anything else is marked as an estimate or unknown.

## Command line

```powershell
.venv\Scripts\python -m samfinder serve            # web interface
.venv\Scripts\python -m samfinder daily            # what the scheduled task runs
.venv\Scripts\python -m samfinder bulk             # refresh the catalog now
.venv\Scripts\python -m samfinder index --limit 50 # read attachments of thin notices
.venv\Scripts\python -m samfinder search "fiberglass enclosures about 3 ft"
.venv\Scripts\python -m samfinder backup
.venv\Scripts\python -m samfinder install-task
```

For developers and AI assistants: see [AGENTS.md](AGENTS.md) and [docs/](docs/).
