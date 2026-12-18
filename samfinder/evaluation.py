"""Stages B (AI screening) and D (deep evaluation) against OUTSHAPED_CAPABILITIES.md.

Screening: cheap model, batched, title + description excerpt -> relevance and fit (0-100).
Deep: stronger model, one notice at a time, description + attachment excerpts -> full assessment.
Results are cached by content so unchanged notices are never paid for twice.
"""
from __future__ import annotations

import hashlib
import logging

from . import ai, db, documents, profile, scoring, settings, store

log = logging.getLogger(__name__)

CATEGORIES = [
    "Covers / enclosures / housings / domes",
    "Sculpture / monument / architectural feature",
    "Exhibit / display / museum / props",
    "Foam fabrication",
    "Fiberglass / composite parts",
    "Molds / patterns / plugs / tooling",
    "Molded polyurethane / polyurea",
    "Thermoforming",
    "3D printing / prototype / model",
    "Precast concrete molds / formliners",
    "Training aids / targets / mock-ups",
    "Signage / dimensional objects",
    "Other custom fabrication",
    "Not fabrication",
]
POTENTIAL = ["high", "medium", "low", "none", "unknown"]
BASIS = ["documented", "inferred", "estimated", "unknown"]

SCREEN_SCHEMA = {
    "type": "object", "additionalProperties": False, "required": ["items"],
    "properties": {"items": {"type": "array", "items": {
        "type": "object", "additionalProperties": False,
        "required": ["id", "search_relevance", "outshaped_fit", "category", "physical_items", "reason"],
        "properties": {
            "id": {"type": "integer"},
            "search_relevance": {"type": "integer"},
            "outshaped_fit": {"type": "integer"},
            "category": {"type": "string", "enum": CATEGORIES},
            "physical_items": {"type": "string"},
            "reason": {"type": "string"},
        }}}},
}

_SCORE = {"type": "object", "additionalProperties": False, "required": ["score", "rationale"],
          "properties": {"score": {"type": "integer"}, "rationale": {"type": "string"}}}

DEEP_SCHEMA = {
    "type": "object", "additionalProperties": False,
    "required": ["summary", "government_need", "physical_items", "design_engineering", "processes", "category",
                 "materials", "object_types", "capability_classification", "delivery_model", "capability_matches",
                 "prime_potential", "subcontract_potential", "subcontract_notes", "qualifications", "obstacles",
                 "estimated_value", "assessments", "confidence", "recommendation", "next_steps", "excerpts",
                 "unknowns"],
    "properties": {
        "summary": {"type": "string"},
        "government_need": {"type": "string"},
        "physical_items": {"type": "array", "items": {
            "type": "object", "additionalProperties": False,
            "required": ["item", "dimensions", "materials", "quantity", "intended_use", "basis", "evidence"],
            "properties": {"item": {"type": "string"}, "dimensions": {"type": "string"}, "materials": {"type": "string"},
                           "quantity": {"type": "string"}, "intended_use": {"type": "string"},
                           "basis": {"type": "string", "enum": BASIS}, "evidence": {"type": "string"}}}},
        "design_engineering": {"type": "string"},
        "processes": {"type": "array", "items": {"type": "string"}},
        "category": {"type": "string", "enum": CATEGORIES},
        "materials": {"type": "array", "items": {"type": "string"}},
        "object_types": {"type": "array", "items": {"type": "string"}},
        "capability_classification": {"type": "string", "enum": ["direct", "hybrid", "partner", "unverified", "poor_fit"]},
        "delivery_model": {"type": "string", "enum": ["in_house", "hybrid", "partner_produced", "subcontract_portion", "decline"]},
        "capability_matches": {"type": "array", "items": {
            "type": "object", "additionalProperties": False, "required": ["requirement", "outshaped_capability", "type"],
            "properties": {"requirement": {"type": "string"}, "outshaped_capability": {"type": "string"},
                           "type": {"type": "string", "enum": ["direct", "hybrid", "partner", "unverified", "gap"]}}}},
        "prime_potential": {"type": "string", "enum": POTENTIAL},
        "subcontract_potential": {"type": "string", "enum": POTENTIAL},
        "subcontract_notes": {"type": "string"},
        "qualifications": {"type": "array", "items": {
            "type": "object", "additionalProperties": False, "required": ["requirement", "basis", "concern"],
            "properties": {"requirement": {"type": "string"}, "basis": {"type": "string", "enum": BASIS},
                           "concern": {"type": "boolean"}}}},
        "obstacles": {"type": "array", "items": {"type": "string"}},
        "estimated_value": {"type": "object", "additionalProperties": False, "required": ["text", "basis", "low", "high"],
                            "properties": {"text": {"type": "string"}, "basis": {"type": "string", "enum": BASIS},
                                           "low": {"type": "number"}, "high": {"type": "number"}}},
        "assessments": {"type": "object", "additionalProperties": False,
                        "required": list(scoring.SUBSCORES),
                        "properties": {k: _SCORE for k in scoring.SUBSCORES}},
        "confidence": _SCORE,
        "recommendation": {"type": "string", "enum": ["pursue", "investigate", "skip"]},
        "next_steps": {"type": "array", "items": {"type": "string"}},
        "excerpts": {"type": "array", "items": {
            "type": "object", "additionalProperties": False, "required": ["source", "quote", "why"],
            "properties": {"source": {"type": "string"}, "quote": {"type": "string"}, "why": {"type": "string"}}}},
        "unknowns": {"type": "array", "items": {"type": "string"}},
    },
}

BASE_SYSTEM = """You evaluate U.S. federal contract opportunities (SAM.gov) for Outshaped LLC, a custom fabrication company. You reason from the actual physical deliverable, not from title keywords. A fabricated equipment shroud can be a strong match even if "fiberglass" never appears; a museum renovation may hide a substantial exhibit-fabrication subcontract; an engineering prototype project may need CNC-machined patterns or large-format 3D printing.

Never invent contract values, dimensions, quantities, specifications, deadlines, certifications or partner commitments. If something is not stated, say it is unknown. Clearly separate documented facts, reasonable inferences, estimates, and unknowns. A relevant opportunity is not automatically profitable or bid-ready.

<company_profile>
{profile}
</company_profile>

Learned preferences from the user's past decisions (guidance; the profile above stays authoritative):
{prefs}

Recent user decisions (examples of what the user considers worth pursuing):
{decisions}
"""

SCREEN_INSTRUCTIONS = """Screen each opportunity below. For each, return:
- search_relevance (0-100): does it plausibly involve what the user's search describes? Judge the underlying physical need, not words.
- outshaped_fit (0-100): could Outshaped design, make, mold, machine, print, finish, or deliver a meaningful physical portion (in-house, hybrid, partner, or as a subcontractor)? Commodity buys, repairs, services, IT, general construction with incidental fabrication => low.
- category: best manufacturing category.
- physical_items: what physically must be made (or "none"), in a few words.
- reason: one sentence.
Use only the text given. Be calibrated: most opportunities are poor fits."""

DEEP_INSTRUCTIONS = """Evaluate this opportunity in depth against the company profile. Answer:
1 what the government actually needs; 2 what physical objects/components must be made; 3 dimensions, materials, quantities, intended use (with basis); 4 design/engineering work required; 5 manufacturing processes; 6 in-house?; 7 hybrid?; 8 partner for specialized portions?; 9 subcontractor role?; 10 required certifications, bonding, licensing, insurance, clearances; 11 obstacles; 12 commercially worth pursuing?

Sub-assessments are 0-100 where higher is better for Outshaped (eligibility: 100 = no qualification concerns found).
confidence: how complete the information was (low if attachments were not available or the description is thin).
estimated_value: only a documented figure (basis 'documented') or a clearly labelled rough estimate (basis 'estimated'); use 0/0 and basis 'unknown' if no basis.
excerpts: up to 6 short verbatim quotes from the text that support the assessment, with their source (description or file name).
next_steps: concrete actions (questions for the contracting officer, partners to contact, documents to read)."""


def _system() -> str:
    return BASE_SYSTEM.format(profile=profile.capabilities_text(), prefs=profile.preferences_text(),
                              decisions=profile.recent_decisions_text())


def _key(*parts) -> str:
    return hashlib.sha1("|".join(str(p) for p in parts).encode()).hexdigest()[:20]


def _opp_header(o: dict) -> str:
    return (f"Title: {o.get('title')}\nNotice type: {o.get('notice_type')}\nAgency: {o.get('department')} / {o.get('subtier')}\n"
            f"NAICS: {o.get('naics') or '?'}  PSC: {o.get('psc') or '?'}  Set-aside: {o.get('set_aside') or 'none stated'}\n"
            f"Response deadline: {o.get('response_deadline') or 'not stated'}\n"
            f"Place of performance: {', '.join(x for x in [o.get('pop_city'), o.get('pop_state')] if x) or 'not stated'}")


# ---------------------------------------------------------------- screening

def cached_screen(conn, notice_id: str, key: str) -> dict | None:
    for a in db.rows(conn, "SELECT * FROM analyses WHERE notice_id=? AND level='screen' ORDER BY id DESC LIMIT 5", (notice_id,)):
        r = db.jload(a["result_json"], {})
        if r.get("cache_key") == key:
            return a
    return None


def screen(conn, opps: list[dict], search_description: str, run_id: int | None, profile_id: int | None,
           errors: list) -> dict[str, dict]:
    """Return {notice_id: {'score', 'category', 'reason', 'physical_items', 'cached'}} for screened notices."""
    out: dict[str, dict] = {}
    todo = []
    desc_key = _key(search_description.strip().lower())
    for o in opps:
        k = _key(o["notice_id"], o.get("content_hash"), desc_key)
        c = cached_screen(conn, o["notice_id"], k)
        if c:
            r = db.jload(c["result_json"], {})
            out[o["notice_id"]] = {**r, "score": c["overall_score"], "cached": True}
        else:
            todo.append((o, k))
    bs = max(1, settings.get("screen_batch_size"))
    chars = settings.get("screen_desc_chars")
    system = _system()
    for i in range(0, len(todo), bs):
        batch = todo[i:i + bs]
        items = []
        for j, (o, _) in enumerate(batch):
            items.append(f"<opportunity id=\"{j}\">\n{_opp_header(o)}\nDescription: {(o.get('description') or '(no description)')[:chars]}\n</opportunity>")
        user = (f"User's search: {search_description}\n\n{SCREEN_INSTRUCTIONS}\n\n" + "\n\n".join(items))
        try:
            res = ai.complete_json(purpose="screen", system=system, user=user, schema=SCREEN_SCHEMA,
                                   model=settings.get("ai_screen_model"), effort=settings.get("ai_effort_screen"),
                                   max_tokens=8000, run_id=run_id)
        except (ai.AIError, ai.AIUnavailable) as e:
            errors.append(f"AI screening batch failed: {e}")
            if isinstance(e, ai.AIUnavailable):
                break
            continue
        per_in = (res.input_tokens or 0) // max(1, len(batch))
        per_out = (res.output_tokens or 0) // max(1, len(batch))
        for item in res.data.get("items", []):
            j = item.get("id")
            if not isinstance(j, int) or j >= len(batch):
                continue
            o, k = batch[j]
            rel = max(0, min(100, int(item.get("search_relevance", 0))))
            fit = max(0, min(100, int(item.get("outshaped_fit", 0))))
            score = round(0.5 * rel + 0.5 * fit, 1)
            result = {"search_relevance": rel, "outshaped_fit": fit, "category": item.get("category"),
                      "physical_items": item.get("physical_items"), "reason": item.get("reason"), "cache_key": k,
                      "search": search_description}
            with db.tx(conn):
                conn.execute(
                    "INSERT INTO analyses(notice_id, level, run_id, profile_id, provider, model, created_at, overall_score, "
                    "confidence, evidence_basis, attachments_reviewed, result_json, input_tokens, output_tokens) "
                    "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (o["notice_id"], "screen", run_id, profile_id, res.provider, res.model, db.now_iso(), score, None,
                     "title+description excerpt", 0, db.jdump(result), per_in, per_out))
            out[o["notice_id"]] = {**result, "score": score, "cached": False}
    return out


# ---------------------------------------------------------------- deep evaluation

def latest_deep(conn, notice_id: str) -> dict | None:
    return db.row(conn, "SELECT * FROM analyses WHERE notice_id=? AND level='deep' ORDER BY id DESC LIMIT 1", (notice_id,))


def deep(conn, notice_id: str, *, plan_terms: list[str], run_id: int | None, profile_id: int | None,
         limitations: list, force: bool = False, fetch_docs: bool = True) -> dict | None:
    o = store.get(conn, notice_id)
    if not o:
        return None
    doc = {"text": "", "ok": 0, "listed": 0}
    if fetch_docs:
        try:
            doc = documents.fetch_all(conn, notice_id, limitations)
        except documents.NeedsApi as e:
            limitations.append(f"{notice_id}: attachments not read ({e}) - judged on the description only.")
    att_sig = _key(*[f"{a['resource_id']}:{a['status']}:{a['text_chars']}" for a in
                     db.rows(conn, "SELECT resource_id, status, text_chars FROM attachments WHERE notice_id=? ORDER BY id", (notice_id,))])
    key = _key(notice_id, o.get("content_hash"), att_sig)
    prev = latest_deep(conn, notice_id)
    if prev and not force and db.jload(prev["result_json"], {}).get("cache_key") == key:
        return prev
    doc_text = doc.get("text") or ""
    excerpt = documents.relevant_excerpts(doc_text, plan_terms, settings.get("deep_doc_chars")) if doc_text else ""
    reviewed = bool(doc.get("ok"))
    basis = "description + attachments" if reviewed else "description only"
    att_lines = [f"- {a['name']}: {a['status']}" + (f" ({a['error']})" if a['error'] else "")
                 for a in db.rows(conn, "SELECT name, status, error FROM attachments WHERE notice_id=?", (notice_id,))]
    user = (f"{DEEP_INSTRUCTIONS}\n\n<opportunity>\n{_opp_header(o)}\n\nDescription:\n{o.get('description') or '(none)'}\n</opportunity>\n\n"
            f"Attachments ({len(att_lines)}):\n" + ("\n".join(att_lines) or "(none listed)") + "\n\n"
            + (f"<attachment_text note=\"relevant excerpts\">\n{excerpt}\n</attachment_text>" if excerpt else
               "No attachment text was available; say so in confidence and unknowns."))
    res = ai.complete_json(purpose="deep", system=_system(), user=user, schema=DEEP_SCHEMA,
                           model=settings.get("ai_deep_model"), effort=settings.get("ai_effort_deep"),
                           max_tokens=32000, run_id=run_id)
    d = res.data
    d["cache_key"] = key
    d["evidence_basis"] = basis
    d["attachment_status"] = att_lines
    overall = scoring.overall_score(d.get("assessments") or {})
    conf = float((d.get("confidence") or {}).get("score") or 0)
    with db.tx(conn):
        aid = conn.execute(
            "INSERT INTO analyses(notice_id, level, run_id, profile_id, provider, model, created_at, overall_score, confidence, "
            "evidence_basis, attachments_reviewed, result_json, input_tokens, output_tokens) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (notice_id, "deep", run_id, profile_id, res.provider, res.model, db.now_iso(), overall, conf, basis,
             1 if reviewed else 0, db.jdump(d), res.input_tokens, res.output_tokens)).lastrowid
    return db.row(conn, "SELECT * FROM analyses WHERE id=?", (aid,))
