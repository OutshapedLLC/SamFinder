"""Natural-language search planner.

Turns a plain description ("covers or domes about 4-8 ft across...") into an explicit, editable
search plan: interpretation, qualifying objects, related and procurement terminology, queries,
NAICS/PSC suggestions, notice types, dimensions, assumptions, and the reason for each choice.

AI planning (one call per plan) is used when a provider is configured; otherwise a deterministic
lexicon planner builds the plan. AI plans are *merged* with lexicon suggestions, never narrowed
silently: every item records its source and why it is there.
"""
from __future__ import annotations

import logging

from . import ai, db, lexicon, profile, settings

log = logging.getLogger(__name__)

DEFAULT_NOTICE_TYPES = ["r", "p", "o", "k", "s", "i"]

PLAN_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["interpretation", "object_types", "related_terms", "materials", "processes", "queries", "naics",
                 "psc", "notice_types", "include_broader", "broader_categories", "document_focus", "dimensions",
                 "exclude_terms", "assumptions"],
    "properties": {
        "interpretation": {"type": "string"},
        "object_types": {"type": "array", "items": {"type": "string"}},
        "related_terms": {"type": "array", "items": {
            "type": "object", "additionalProperties": False, "required": ["term", "why"],
            "properties": {"term": {"type": "string"}, "why": {"type": "string"}}}},
        "materials": {"type": "array", "items": {"type": "string"}},
        "processes": {"type": "array", "items": {"type": "string"}},
        "queries": {"type": "array", "items": {
            "type": "object", "additionalProperties": False, "required": ["text", "why"],
            "properties": {"text": {"type": "string"}, "why": {"type": "string"}}}},
        "naics": {"type": "array", "items": {
            "type": "object", "additionalProperties": False, "required": ["code", "title", "why"],
            "properties": {"code": {"type": "string"}, "title": {"type": "string"}, "why": {"type": "string"}}}},
        "psc": {"type": "array", "items": {
            "type": "object", "additionalProperties": False, "required": ["code", "title", "why"],
            "properties": {"code": {"type": "string"}, "title": {"type": "string"}, "why": {"type": "string"}}}},
        "notice_types": {"type": "array", "items": {"type": "string"}},
        "include_broader": {"type": "boolean"},
        "broader_categories": {"type": "array", "items": {"type": "string"}},
        "document_focus": {"type": "array", "items": {"type": "string"}},
        "dimensions": {"type": "object", "additionalProperties": False, "required": ["min_in", "max_in", "notes"],
                       "properties": {"min_in": {"type": "number"}, "max_in": {"type": "number"},
                                      "notes": {"type": "string"}}},
        "exclude_terms": {"type": "array", "items": {"type": "string"}},
        "assumptions": {"type": "array", "items": {"type": "string"}},
    },
}

PLANNER_SYSTEM = """You are the search planner for SamFinder, a tool that finds U.S. federal contract opportunities on SAM.gov that Outshaped LLC could realistically fulfill.

The user describes, in ordinary language, physical things Outshaped can make. They do NOT know the government's terminology, NAICS or PSC codes, or which agencies buy this. Your job is to produce a comprehensive search plan.

How retrieval works (so plan for it):
- A local database holds every active SAM.gov notice with full description text, searched with full-text queries (stemmed; a query of 1-3 words matches when all words appear near each other).
- The official API can only match words in TITLES, so a few short title-style queries help.
- NAICS/PSC codes are used to pull in additional candidates and to boost scores, never to exclude anything.
- Every candidate is later screened against the Outshaped profile, so favour RECALL: include alternative names, procurement phrasing, parent assemblies the object might be buried in, and adjacent categories (e.g. a dome might be a "radome", an "antenna cover", a "sensor housing", a "skylight", part of a "shelter" or "kiosk"; a sculpture might be inside a "visitor center renovation" or "memorial" project).

Rules:
- Queries: 12-30 short queries (1-4 words each), varied, no boolean operators, no quotes. Include government/military/agency phrasing.
- Units: for dimensional searches, give dimensions as inches (min_in, max_in) and mention equivalent forms in related_terms (e.g. 72-inch, 1.8 m). If no size was given, set min_in and max_in to 0.
- NAICS: 6-digit 2022 codes only. PSC: 4-character product/service codes. Give the official title and why. Say in "why" if a code is a broad catch-all.
- notice_types use SAM.gov ptype letters: r Sources Sought, p Presolicitation, o Solicitation, k Combined Synopsis/Solicitation, s Special Notice, i Intent to Bundle, u Justification. Never drop Sources Sought.
- exclude_terms: only things the user explicitly said to exclude. Otherwise empty. Do not narrow silently.
- assumptions: state every assumption you made, so the user can correct it.
- Write "why" fields in plain language, one short sentence.

The authoritative company profile follows. Do not contradict it.

<company_profile>
{profile}
</company_profile>

Learned preferences from the user's past decisions (guidance only):
{prefs}
"""


def empty_plan(description: str) -> dict:
    return {
        "version": 1, "description": description, "interpretation": "", "object_types": [], "related_terms": [],
        "materials": [], "processes": [], "queries": [], "naics": [], "psc": [],
        "notice_types": list(DEFAULT_NOTICE_TYPES), "include_broader": True, "broader_categories": [],
        "document_focus": [], "dimensions": None, "dimension_terms": [], "exclude_terms": [], "assumptions": [],
        "planner": "", "planner_notes": [],
    }


def lexicon_plan(description: str) -> dict:
    """Deterministic plan from the built-in terminology (no AI)."""
    plan = empty_plan(description)
    fams = lexicon.families_for(description)
    plan["planner"] = "lexicon"
    if not fams:
        fams = lexicon.FAMILIES  # nothing recognised: search every capability family (broad)
        plan["assumptions"].append("No specific object family recognised in the description; searching all Outshaped capability families.")
    plan["interpretation"] = ("Looking for opportunities involving: " + "; ".join(f.label for f in fams) + ".")
    seen_terms, seen_q = set(), set()
    for f in fams:
        plan["object_types"].append(f.label)
        for t in f.terms:
            if t not in seen_terms:
                seen_terms.add(t)
                plan["related_terms"].append({"term": t, "why": f"Built-in terminology for {f.label.lower()}.", "source": "lexicon"})
        for q in f.queries:
            if q not in seen_q:
                seen_q.add(q)
                plan["queries"].append({"text": q, "why": f"Common wording for {f.label.lower()}.", "source": "lexicon"})
        for code, title in f.naics:
            if code not in {n["code"] for n in plan["naics"]}:
                plan["naics"].append({"code": code, "title": title, "why": f"Typical classification for {f.label.lower()} (verify).", "source": "lexicon"})
        for code, title in f.psc:
            if code not in {p["code"] for p in plan["psc"]}:
                plan["psc"].append({"code": code, "title": title, "why": f"Typical product/service code for {f.label.lower()} (verify).", "source": "lexicon"})
        plan["materials"] += [m for m in f.materials if m not in plan["materials"]]
        plan["processes"] += [p for p in f.processes if p not in plan["processes"]]
    for q in lexicon.GENERAL_QUERIES:
        plan["queries"].append({"text": q, "why": "General custom-fabrication wording (broadening).", "source": "lexicon"})
    plan["broader_categories"] = ["Larger projects (renovations, exhibits, facilities) that contain a fabrication portion"]
    plan["document_focus"] = ["statement of work", "specifications", "drawings", "schedule of items", "dimensions", "materials"]
    dims = lexicon.parse_user_dimensions(description)
    if dims:
        plan["dimensions"] = dims
        plan["dimension_terms"] = lexicon.dimension_terms(dims["min_in"], dims["max_in"])
    plan["assumptions"].append("Planned without AI: terminology comes from the built-in lexicon, which cannot understand unusual descriptions. Configure an AI provider for better plans.")
    return plan


def ai_plan(description: str, run_id: int | None = None) -> dict:
    system = PLANNER_SYSTEM.format(profile=profile.capabilities_text(), prefs=profile.preferences_text())
    res = ai.complete_json(
        purpose="plan", system=system, user=f"User's search description:\n\n{description}",
        schema=PLAN_SCHEMA, model=settings.get("ai_planner_model"), effort=settings.get("ai_effort_deep"),
        max_tokens=16000, run_id=run_id,
    )
    d = res.data
    plan = empty_plan(description)
    plan.update({k: d.get(k, plan[k]) for k in PLAN_SCHEMA["properties"]})
    plan["planner"] = f"ai:{res.model}"
    for lst in ("related_terms", "queries", "naics", "psc"):
        for item in plan[lst]:
            item["source"] = "ai"
    dims = d.get("dimensions") or {}
    if not dims.get("min_in") and not dims.get("max_in"):
        plan["dimensions"] = None
    else:
        plan["dimension_terms"] = lexicon.dimension_terms(dims.get("min_in") or dims.get("max_in"), dims.get("max_in") or dims.get("min_in"))
    if not plan["notice_types"]:
        plan["notice_types"] = list(DEFAULT_NOTICE_TYPES)
    if "r" not in plan["notice_types"]:
        plan["notice_types"].append("r")
        plan["planner_notes"].append("Sources Sought added back: they are never dropped.")
    _merge_lexicon(plan)
    return plan


def _merge_lexicon(plan: dict) -> None:
    """Add lexicon codes/queries for recognised families that the AI did not include (recall safety net)."""
    lex = lexicon_plan(plan["description"])
    if lex["assumptions"] and lex["assumptions"][0].startswith("No specific object family"):
        return
    have_n = {n["code"] for n in plan["naics"]}
    have_p = {p["code"] for p in plan["psc"]}
    have_q = {q["text"].lower() for q in plan["queries"]}
    added = 0
    for n in lex["naics"]:
        if n["code"] not in have_n:
            plan["naics"].append(n)
            added += 1
    for p in lex["psc"]:
        if p["code"] not in have_p:
            plan["psc"].append(p)
            added += 1
    for q in lex["queries"]:
        if q["text"].lower() not in have_q:
            plan["queries"].append(q)
            added += 1
    if added:
        plan["planner_notes"].append(f"Added {added} built-in lexicon codes/queries the AI did not list (marked 'lexicon').")


def make_plan(description: str, run_id: int | None = None) -> dict:
    description = (description or "").strip()
    if not description:
        raise ValueError("Describe what you are looking for.")
    if ai.available():
        try:
            return ai_plan(description, run_id)
        except (ai.AIError, ai.AIUnavailable) as e:
            plan = lexicon_plan(description)
            plan["planner_notes"].append(f"AI planning failed ({e}); used the built-in lexicon instead.")
            return plan
    return lexicon_plan(description)


def annotate_codes(plan: dict, conn=None) -> dict:
    """Add how many local opportunities carry each suggested code (lets the user judge suggestions)."""
    conn = conn or db.get_conn()
    for n in plan.get("naics", []):
        n["local_count"] = conn.execute("SELECT COUNT(*) FROM opportunities WHERE naics=? AND is_synthetic=0", (n["code"],)).fetchone()[0]
    for p in plan.get("psc", []):
        p["local_count"] = conn.execute("SELECT COUNT(*) FROM opportunities WHERE psc=? AND is_synthetic=0", (p["code"],)).fetchone()[0]
    return plan


def plan_terms(plan: dict) -> list[str]:
    """All words/phrases from a plan that count as relevance evidence in pre-scoring."""
    terms = [t["term"] if isinstance(t, dict) else t for t in plan.get("related_terms", [])]
    terms += plan.get("materials", []) + plan.get("processes", [])
    terms += [q["text"] if isinstance(q, dict) else q for q in plan.get("queries", [])]
    out, seen = [], set()
    for t in terms:
        t = (t or "").strip().lower()
        if t and len(t) > 1 and t not in seen:
            seen.add(t)
            out.append(t)
    return out
