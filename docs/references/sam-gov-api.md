# SAM.gov data sources (checked 2026-12-17)

What SamFinder uses to get Contract Opportunities, what each source can and can't do, and how the app guards against its limits. Evidence from the official documentation and from live test calls; nothing here is a guarantee from GSA.

## 1. Official Get Opportunities Public API (primary, documented)

- Docs: https://open.gsa.gov/api/get-opportunities-public-api/
- Endpoint: `https://api.sam.gov/opportunities/v2/search` (setting `api_base_url`).
- Needs a personal **public API key** (SAM.gov → sign in → Account Details → API Key). Stored in Windows Credential Manager, never in files.
- `postedFrom` and `postedTo` are **required** (`MM/dd/yyyy`) and may span **at most one year**. The client splits nothing; it refuses longer ranges.
- `limit` up to 1000; paging with `offset`. The docs call `offset` a "page index"; the client treats it as a record offset and stops when a page returns no new notice IDs, so either meaning is safe.
- Filters: `ptype` (notice type: r, p, o, k, s, i, u, g, a), `solnum`, `noticeid`, `title` (the **only** text filter), `state`, `zip`, `typeOfSetAside`, `ncode` (NAICS), `ccode` (PSC), `organizationName`, `rdlfrom` / `rdlto` (deadline).
- The `description` field is a URL (`noticedesc`) that needs the key again: **one extra call per description**.
- `resourceLinks` lists attachment download URLs.
- Daily rate limits are not published. Observed guidance: about **10 calls/day** for a key without a SAM.gov role, about **1,000/day** with a role (for example after entity registration). Setting `api_daily_limit` (default 10) caps the app's own use; every attempt is counted in `api_usage`.
- Used for: a small daily sweep of the newest notices (`api_sweep_days`) and a few title searches per run (`api_title_queries`).

## 2. Bulk Contract Opportunities extract (primary for coverage, official Data Services)

- URL (setting `bulk_url`): `https://sam.gov/api/prod/fileextractservices/v1/api/download/Contract%20Opportunities/datagov/ContractOpportunitiesFullCSV.csv?privacy=Public`
- No key. Redirects (303) to a file of about **230 MB**, refreshed daily by GSA. Encoding is Windows-1252, not UTF-8.
- Contains the **full description text**. On 2026-12-17: 74,618 rows, 62,330 kept after dropping award notices; about 84% have a description (average about 2,900 characters).
- No attachments (they come from the official API, section 4). Notices missing from a fresh extract are marked inactive, not deleted.
- This is what makes "search by meaning" possible without spending API calls: the whole active catalog sits in local SQLite full-text search.

## 3. SAM.gov website endpoints: not used (removed 2026-12-17)

The sam.gov website has its own undocumented JSON endpoints (full-text search, notice detail, attachment lists). SamFinder used them at first, but SAM.gov's terms of use forbid bots and data-gathering tools on the website, so they were removed (Register BR-007). Automated traffic could also be traced to Outshaped's internet address and put its SAM.gov access at risk.

## 4. Attachments through the official API

- `lookup_attachments`: one search call with `noticeid` and a posted-date window of the posting date +/- 2 days (the docs don't say whether `noticeid` waives the required dates, so the dates are always sent). Stores the record's `resourceLinks`, then marks the notice `attachments_checked_at` so it's looked up only once.
- `download`: fetches a `resourceLinks` URL with the API key in `api_key`. The docs give no example of a non-empty `resourceLinks` and don't say whether a download counts toward the daily limit, so every download is counted against `api_daily_limit`.
- Controlled or export-restricted files and links to outside portals (PIEE, NECO) can't be read; open them yourself in the browser.
- Without an API key, or once today's budget is used, attachments wait for another day and analyses say "description only".

## Known gaps

- No source is complete: notices that describe the work only inside attachments are found only after the attachment indexer has read them (capped by `doc_index_daily_limit`).
- No OCR: scanned PDFs show as `no_text`.
- Searches never claim to be comprehensive; every run lists its limitations.
