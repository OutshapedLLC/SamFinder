"""Scoring rules (backend only).

* prescore(): cheap deterministic relevance used to rank candidates before any AI is spent.
* overall_score(): the 0-100 overall score computed from the AI's sub-assessments using weights
  from Settings (the AI does not get to pick the overall number on its own).
"""
from __future__ import annotations

import math
import re
from functools import lru_cache

from . import lexicon, settings


@lru_cache(maxsize=4096)
def _term_re(term: str) -> re.Pattern:
    words = [re.escape(w) for w in re.split(r"[\s\-]+", term.strip()) if w]
    body = r"[\s\-]*".join(words)
    return re.compile(r"(?<![a-z0-9])" + body + r"(?:s|es|ed|ing)?(?![a-z0-9])", re.I)


def find_terms(text: str, terms: list[str]) -> dict[str, int]:
    out = {}
    if not text:
        return out
    low = text.lower()
    for t in terms:
        first = re.split(r"[\s\-]+", t.strip().lower(), maxsplit=1)[0]
        if not first or first not in low:  # cheap substring test skips most regex scans
            continue
        n = len(_term_re(t).findall(text))
        if n:
            out[t] = n
    return out


def text_has_any(text: str, terms: list[str]) -> list[str]:
    return [t for t in terms if t and _term_re(t).search(text or "")]


def prescore(opp: dict, plan: dict, plan_terms: list[str], prefs: list[dict] | None = None,
             attachment_text: str = "") -> tuple[float, dict]:
    title = opp.get("title") or ""
    body = (opp.get("description") or "") + "\n" + (attachment_text or "")
    detail: dict = {}
    raw = 0.0

    t_hits = find_terms(title, plan_terms)
    raw += 6 * min(len(t_hits), 4)
    d_hits = find_terms(body, plan_terms)
    # Multi-word phrases are strong evidence; single generic words ("cover", "model") are weak.
    raw += sum((2 + math.log1p(c)) if " " in t or "-" in t else (0.75 + 0.5 * math.log1p(c))
               for t, c in sorted(d_hits.items(), key=lambda x: -x[1])[:15])
    cap_hits = find_terms(title + "\n" + body, lexicon.CAPABILITY_TERMS)
    raw += min(len(cap_hits), 10)
    detail["title_terms"] = sorted(t_hits)
    detail["text_terms"] = sorted(d_hits, key=lambda k: -d_hits[k])[:20]
    detail["capability_terms"] = sorted(cap_hits)[:15]

    codes = []
    plan_naics = {n["code"] for n in plan.get("naics", [])}
    plan_psc = {p["code"] for p in plan.get("psc", [])}
    naics, psc = (opp.get("naics") or "").strip(), (opp.get("psc") or "").strip()
    if naics and naics in plan_naics:
        raw += 8
        codes.append(f"NAICS {naics} in plan")
    elif naics in lexicon.GOOD_FIT_NAICS:
        raw += 3
        codes.append(f"NAICS {naics} is a typical Outshaped code")
    if psc and psc in plan_psc:
        raw += 8
        codes.append(f"PSC {psc} in plan")
    elif psc in lexicon.GOOD_FIT_PSC:
        raw += 3
        codes.append(f"PSC {psc} is a typical Outshaped code")
    detail["codes"] = codes

    dims = plan.get("dimensions") or {}
    if dims and (dims.get("min_in") or dims.get("max_in")):
        found = lexicon.parse_dimensions(title + "\n" + body)
        match = lexicon.dimension_match(found, dims.get("min_in"), dims.get("max_in"))
        if match:
            raw += 8
            detail["dimensions"] = sorted({m["raw"] for m in match})[:6]

    poor = []
    low_title, low_body = title.lower(), body.lower()
    pen = 0.0
    for term, w in lexicon.POOR_FIT_TERMS.items():
        if term in low_title:
            pen += 2 * w
            poor.append(term)
        elif low_body.count(term) >= 2:
            pen += w
            poor.append(term)
    if lexicon.DLA_PART_TITLE.match(title):
        pen += 10
        poor.append("Automated spare-part buy (title like '59--CABLE ASSY'): usually a commodity or approved-source part")
    for prefix, why in lexicon.POOR_FIT_PSC_PREFIXES.items():
        if psc.upper().startswith(prefix):
            pen += 8
            poor.append(f"PSC {psc}: {why}")
            break
    raw -= min(pen, 25)
    detail["poor_fit"] = poor

    pref_notes = []
    for p in prefs or []:
        if p["kind"] in ("term_boost", "term_penalty") and p.get("active"):
            if _term_re(p["text"]).search(title + "\n" + body):
                delta = abs(p["weight"]) * (1 if p["kind"] == "term_boost" else -1)
                raw += delta
                pref_notes.append(f"{p['text']} ({delta:+.0f})")
    detail["preferences"] = pref_notes

    score = 100 * (1 - math.exp(-max(raw, 0) / 35))
    detail["raw"] = round(raw, 1)
    return round(score, 1), detail


SUBSCORES = ("capability_fit", "commercial_potential", "profit_potential", "delivery_feasibility", "eligibility")


def overall_score(assess: dict) -> float:
    """Weighted mean of sub-scores (each 0-100). Weights come from Settings."""
    w = {
        "capability_fit": settings.get("w_capability"),
        "commercial_potential": settings.get("w_commercial"),
        "profit_potential": settings.get("w_profit"),
        "delivery_feasibility": settings.get("w_delivery"),
        "eligibility": settings.get("w_eligibility"),
    }
    total_w = sum(w.values()) or 1.0
    s = sum(float(assess.get(k, {}).get("score", 0) or 0) * w[k] for k in SUBSCORES) / total_w
    # A project with no physical fabrication cannot score well whatever else is true.
    cap = float(assess.get("capability_fit", {}).get("score", 0) or 0)
    if cap < settings.get("cap_below_capability"):
        s = min(s, cap + settings.get("cap_margin"))
    return round(max(0.0, min(100.0, s)), 1)
