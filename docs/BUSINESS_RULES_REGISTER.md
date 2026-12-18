# SamFinder — Business Rules Register

**Purpose:** the single list of specific business rules and numbers the app must follow. Principles and standards live in the [Charter](CHARTER.md); technical patterns live in [Architecture](ARCHITECTURE.md).

## How to use this register

- Every rule has a **status**:
  - **Confirmed:** approved; the app must follow it.
  - **Proposed:** recommended, not yet approved. Do **not** build it as a requirement.
  - **Open:** a question that still needs an answer. Do **not** build around a guess.
  - **Retired:** no longer in force. Kept for history, never deleted; the change history says why and what replaced it.
- Only **Confirmed** rules are requirements.
- Changing a Confirmed rule needs approval from its listed owner, and the change is recorded in the history table at the bottom.
- Rule values (percentages, day counts, rates) are settings editable in the app, not hard-coded. The Register records the rule and its first value; the app holds the current value.
- IDs are never reused. Group rules by topic with a number range per topic (for example BR-001 to BR-009 for the first topic).

The first version was built from Karl's build prompt. Values Karl stated there are marked Confirmed; numbers Claude chose are **Proposed** defaults (editable in Settings) until Karl confirms them.

---

## Search and coverage (BR-001 to BR-009)

| ID | Rule | Status | Owner |
|---|---|---|---|
| BR-001 | Sources Sought notices are included in searches by default. | Confirmed | Karl |
| BR-002 | A search never narrows silently: every term, code and filter in the plan is shown and editable before running, and codes only add candidates or boost ranking, never exclude. | Confirmed | Karl |
| BR-003 | Cheap first: deterministic retrieval and pre-score, then AI screening of at most `screen_limit` (60) candidates, then deep analysis of at most `deep_limit` (8) with a screen score of at least `deep_threshold` (55). | Proposed (numbers) | Karl |
| BR-024 | A reason typed with a Good or Bad mark can become a boost or penalty rule, but only when the user picks or types the phrase and clicks **Save rule** on the Review page; the app only proposes phrases. Stock reasons and Maybe marks propose nothing. A rule raises or lowers every notice whose title or description contains the phrase (plus s/es/ed/ing endings) by its points, starting at `reason_rule_weight` (5); it never hides a notice. Rules are listed, edited and switched off on the Learning page. | Confirmed (rule); Proposed (5 points) | Karl |
| BR-004 | A notice is listed in a run's results when its best score is at least `include_threshold` (30). | Proposed | Karl |
| BR-005 | No search is described as complete; every run lists its limitations. | Confirmed | Karl |
| BR-006 | Official API use is capped at `api_daily_limit` (10) calls a day. | Proposed | Karl |
| BR-007 | SAM.gov data comes only from the official bulk download (Data Services) and the official API with Karl's key. The app never automates the SAM.gov website's own endpoints and never uses Karl's SAM.gov login. Source: SAM.gov terms of use. | Confirmed | Karl |

## Scoring (BR-010 to BR-019)

| ID | Rule | Status | Owner |
|---|---|---|---|
| BR-010 | Overall score (0–100) is the weighted mean of capability fit 0.40, commercial potential 0.15, profit potential 0.15, delivery feasibility 0.15, eligibility 0.15. | Proposed (weights) | Karl |
| BR-011 | When capability fit is below `cap_below_capability` (25), the overall score is capped at capability fit + `cap_margin` (10). | Proposed | Karl |
| BR-012 | AI screen score = average of search relevance and Outshaped fit. | Proposed | Karl |
| BR-013 | Values, sizes, quantities, specifications and deadlines are only stated when documented; everything else is labelled inferred, estimated or unknown. | Confirmed | Karl |
| BR-014 | Results say whether attachments were reviewed or only the description. | Confirmed | Karl |

## Learning (BR-020 to BR-029)

| ID | Rule | Status | Owner |
|---|---|---|---|
| BR-020 | Decisions never change the Outshaped capabilities profile. | Confirmed | Karl |
| BR-021 | A decision reason becomes active guidance for the AI; its weight grows with repeated use (0.5 + 0.5 per use, at most 3). Suggested term boosts and penalties start inactive. | Proposed | Karl |
| BR-022 | Good / Bad marks (Pursue / Skip) adjust every search's ranking automatically, without asking each time: words, codes and agencies common in Good marks raise a notice, those common in Bad marks lower it. Every learned signal is visible on the Learning page and can be ignored, and learning can be switched off. Maybe (Investigate) marks are not used. | Confirmed | Karl |
| BR-023 | Learning starts after `fit_min_marks_each` (3) Good and 3 Bad marks, grows to full strength at `fit_full_strength_marks` (30), and moves a pre-score by at most `fit_weight` (20) points. | Proposed (numbers) | Karl |

## Reminders (BR-040 to BR-049)

| ID | Rule | Status | Owner |
|---|---|---|---|
| BR-040 | The SAM.gov API key is replaced every 90 days and never shared (SAM.gov terms). Saving a new key in Settings restarts the 90-day reminder. | Confirmed | Karl |
| BR-041 | Outshaped's SAM.gov registration is renewed every year; the reminder shows 14 days before the date Karl sets (60 days before expiry). | Confirmed (lead days Proposed) | Karl |

## Change detection (BR-030 to BR-039)

| ID | Rule | Status | Owner |
|---|---|---|---|
| BR-030 | An unchanged notice is never shown as new again. A change to title, deadline, notice type, set-aside, NAICS, PSC, description or active status flags it as changed. | Confirmed (fields Proposed) | Karl |
| BR-031 | Differences in format only (time zone notation, spacing, "U.S." vs "US") are not changes. | Proposed | Karl |

---

## Change history

| Date | Rule | Change | Approved by |
|---|---|---|---|
| 2026-12-17 | — | Register created from the build prompt | Karl (prompt) |
| 2026-12-17 | BR-007 | Added: website search and website attachment downloads removed to follow SAM.gov's terms | Karl (registration chat) |
| 2026-12-17 | BR-022, BR-023 | Added: Good / Bad marks adjust ranking automatically (Karl asked for the app to adjust itself) | Karl |
| 2026-12-18 | BR-024 | Added: typed reasons can become rules the user approves (Karl chose "Suggest rules, I approve") | Karl |
| 2026-12-17 | BR-040, BR-041 | Added: in-app reminders for the API key and registration renewal | Karl |
