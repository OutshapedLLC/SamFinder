# SAM.gov entity registration: plain-language notes for Outshaped LLC

Source: GSA Federal Service Desk, "Quick Start Guide: Entity Registration Checklist" (KB0012130), saved as a PDF in the SamFinder folder. Written 2026-12-17.

**No confidential values go in this file.** EIN, bank numbers, passwords, MPIN and similar are typed only into SAM.gov, by Karl.

## What it is

- **User account** (Login.gov sign-in on SAM.gov): lets a person sign in, search, and get an API key. It does not let the company bid.
- **API key**: lets the SamFinder app read opportunity data. It does not register the company.
- **Entity registration**: registers *Outshaped LLC itself*. It gives the company a Unique Entity ID (UEI) and a CAGE code. You need it to bid on federal contracts and to be paid. Pick **All Awards** (contracts and grants), not "Financial Assistance Only".

Free. Any site that charges for SAM.gov registration is a third party, not the government. Renew every 365 days. Allow at least 10 business days after submitting; it can take several weeks if the IRS check (TIN) or the CAGE check fails.

## Gather first

| # | Item | Where to find it | Notes |
|---|------|------------------|-------|
| 1 | Legal business name, exactly as the IRS has it | IRS EIN letter (CP 575 or 147C) | Spelling, punctuation, "LLC" must match |
| 2 | Physical address (no PO box) | | Must match what SAM's address checker accepts |
| 3 | Mailing address | | Can be the same |
| 4 | Date of incorporation / organization start date, state of incorporation (MN) | MN Secretary of State filing | |
| 5 | EIN (TIN) | IRS letter | Name + address + EIN must match IRS records |
| 6 | Fiscal year end date | Accountant / tax return | Usually Dec 31 |
| 7 | Bank info for EFT: account type, routing, account number | Bank | Typed only into SAM.gov |
| 8 | Remittance address, ACH phone number | | |
| 9 | Entity structure / tax type (LLC taxed as S corp, partnership, etc.) | Accountant | Affects "Organization Factors" and "Entity Structure" |
| 10 | NAICS codes (and optional PSC codes) | See below | |
| 11 | Size: worldwide average annual receipts and number of employees | Accountant | Used to decide small-business status |
| 12 | Points of contact: Government Business, Electronic Business, Accounts Receivable (required); Past Performance (optional) | | Name, email, phone. One person can fill several roles |
| 13 | Name and title of person who sets bid prices | | FAR question (1) |
| 14 | Other plants/facilities routinely used for contracts | | FAR question (2) |
| 15 | Website URL (optional) | outshaped.com | |
| 16 | Answers to yes/no legal questions (debarment, tax debts > $3,000, convictions, etc.) | | Read carefully; answer truthfully |

## Order of steps on SAM.gov

1. Sign in at sam.gov (Login.gov).
2. Workspace → **Get Started** / **Register Entity**.
3. Purpose: **All Awards**. Entity type: business or organization.
4. **Unique Entity ID**: legal name, physical address, incorporation date and state. SAM validates name and address. If it fails, open a ticket with the Federal Service Desk from that page (may ask for an IRS letter or state filing as proof).
5. Choose public visibility (keep it public so primes and state/local buyers can find you).
6. **Core Data**: business info, create an MPIN (a 9-character password for other systems; don't share), TIN, IRS consent, CAGE (answer "No", one will be assigned), ownership, predecessor, general info, financial (EFT), executive compensation, proceedings.
7. **Assertions**: NAICS, PSC (optional), size metrics, EDI (usually No), Disaster Response Registry (optional).
8. **Reps & Certs**: FAR questions 1–33. Architect-Engineer page is skipped unless an A&E NAICS is chosen. DoD question 35: answer Yes if you want DoD work.
9. **Points of Contact**.
10. **SBA supplemental page** (shows if any NAICS makes you small). Optional unless applying for HUBZone or 8(a). Go back to SAM.gov to submit.
11. Review, sign, submit. Watch email (and spam) sent to the Government Business POC.
12. Check status: sign in → **Check Registration Status** → enter UEI or CAGE.

## Notarized letter

The PDF does not mention a notarized letter. For a U.S. company it is normally not needed; it applies only if SAM.gov asks (for example to appoint an entity administrator for a registration someone else controls). Only send one if SAM.gov or the Federal Service Desk asks.

**This applies to Outshaped:** the existing registration was set up by a former employee whose login is unknown. Karl uses his own Login.gov account and asks for the Entity Administrator role on Outshaped's existing entity. If SAM.gov shows no active administrator, it offers the notarized-letter route: a letter on company letterhead, signed by an officer and notarized, appointing Karl as Entity Administrator, uploaded in SAM.gov. Use the template SAM.gov or the Federal Service Desk (fsd.gov, 866-606-8220) provides. Don't sign in to the former employee's account.

## NAICS suggestions (to confirm; not decided)

Based on `Reference/OUTSHAPED_CAPABILITIES.md`. Confirm descriptions at census.gov/naics.

| Code | Title | Fit |
|------|-------|-----|
| 326150 | Urethane and Other Foam Product (except Polystyrene) Manufacturing | Strong: HDU, PU foam, polyurethane/polyurea parts. Candidate primary |
| 326140 | Polystyrene Foam Product Manufacturing | Strong: EPS/XPS shapes and art cores |
| 326199 | All Other Plastics Product Manufacturing | Strong: molded PU/polyurea parts, 3D printed parts, covers, housings |
| 333511 | Industrial Mold Manufacturing | Strong: molds, patterns, tooling, formliners |
| 339999 | All Other Miscellaneous Manufacturing | Good catch-all: sculptures, props, models |
| 339950 | Sign Manufacturing | Good: dimensional signs and displays |
| 541490 | Other Specialized Design Services | Good: exhibit and display design |
| 541420 | Industrial Design Services | Medium: product/3D design |
| 541715 | R&D in Physical, Engineering and Life Sciences | Weaker: prototyping for R&D contracts |
| 327390 | Other Concrete Product Manufacturing | Weak: Outshaped makes molds, not finished concrete |

Avoid A&E codes (541310, 541320, 541330, 541360, 541370, 541410, 541620): they trigger SF 330 questions, and Outshaped's engineering stamps come through a partner.

Small-business size standards are set per NAICS code by SBA (manufacturing codes by employee count, service codes by average annual receipts). Check the current SBA Table of Size Standards against your real numbers.

## Self-certifications to look at (eligibility not assumed)

- Small business (per NAICS, from size metrics).
- Woman-owned (WOSB/EDWOSB), veteran-owned, service-disabled veteran-owned, minority-owned: entered in Core Data. WOSB and SDVOSB set-asides now need SBA certification (certify.sba.gov / VetCert), not just a checkbox.
- HUBZone and 8(a): require an SBA application. Check the address on the SBA HUBZone map.
- Labor surplus area (FAR question 5): check the Department of Labor LSA list.
