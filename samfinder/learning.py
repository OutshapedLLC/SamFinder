"""Learning from Pursue / Investigate / Skip decisions.

What it does (all visible and editable on the Learning screen):
1. Every decision with a reason updates a *guidance* preference, e.g. "Skip: Too much installation"
   with example titles and an evidence count. Guidance is passed to the AI planner and evaluator.
   Its weight grows with repeated evidence, so one decision has only a small effect.
2. Recent decisions are shown to the AI as examples (profile.recent_decisions_text).
3. Term signals: words that keep appearing in skipped (or pursued) opportunities are *suggested*
   as score adjustments. Suggestions stay inactive until the user switches them on.

The Outshaped capabilities document is never changed.
"""
from __future__ import annotations

import re
from collections import Counter, defaultdict

from . import db

DEFAULT_REASONS = {
    "pursue": ["Great manufacturing fit", "Interesting subcontract opportunity", "Good size and value", "Strategic agency/customer"],
    "investigate": ["Need to read the documents", "Possible subcontract portion", "Unclear scope or size", "Check qualifications"],
    "skip": ["Too much installation", "Not enough fabrication", "Too large", "Too small", "Requires unavailable certification",
             "Not profitable", "Wrong material or process", "Commodity / off-the-shelf", "Location impractical", "Deadline too soon"],
}

LABEL = {"pursue": "Pursue", "investigate": "Investigate", "skip": "Skip"}


def record_decision(conn, notice_id: str, decision: str, reason: str | None) -> None:
    if not reason:
        return
    title = (conn.execute("SELECT title FROM opportunities WHERE notice_id=?", (notice_id,)).fetchone() or [""])[0]
    key = f"{LABEL[decision]}: {reason.strip()}"
    now = db.now_iso()
    cur = db.row(conn, "SELECT * FROM preferences WHERE kind='guidance' AND source='decisions' AND text LIKE ?", (key + "%",))
    with db.tx(conn):
        if cur:
            n = cur["evidence_count"] + 1
            conn.execute("UPDATE preferences SET evidence_count=?, weight=?, updated_at=? WHERE id=?",
                         (n, _weight(n), now, cur["id"]))
        else:
            conn.execute("INSERT INTO preferences(kind, text, weight, source, evidence_count, active, created_at, updated_at) "
                         "VALUES ('guidance', ?, ?, 'decisions', 1, 1, ?, ?)",
                         (f"{key} (example: \"{title[:90]}\")", _weight(1), now, now))


def _weight(n: int) -> float:
    return round(min(3.0, 0.5 + 0.5 * n), 1)


def suggest_terms(conn, min_count: int = 3, purity: float = 0.8) -> list[dict]:
    """Propose term adjustments from decided opportunities' matched terms. Saved as inactive suggestions."""
    stats: dict[str, Counter] = defaultdict(Counter)
    rs = db.rows(conn, """SELECT d.decision, r.prescore_detail FROM decisions d
                          JOIN run_results r ON r.notice_id = d.notice_id
                          WHERE d.decision IN ('pursue','investigate','skip') AND r.prescore_detail IS NOT NULL
                          GROUP BY d.notice_id""")
    for r in rs:
        det = db.jload(r["prescore_detail"], {})
        terms = set(det.get("title_terms", []) + det.get("text_terms", [])[:10])
        side = "neg" if r["decision"] == "skip" else "pos"
        for t in terms:
            stats[t][side] += 1
    existing = {p["text"].lower() for p in db.rows(conn, "SELECT text FROM preferences WHERE kind IN ('term_boost','term_penalty')")}
    out = []
    now = db.now_iso()
    for term, c in stats.items():
        total = c["pos"] + c["neg"]
        if total < min_count or term.lower() in existing:
            continue
        if c["neg"] / total >= purity:
            kind, w = "term_penalty", min(10, 2 * c["neg"])
        elif c["pos"] / total >= purity:
            kind, w = "term_boost", min(10, 2 * c["pos"])
        else:
            continue
        with db.tx(conn):
            conn.execute("INSERT INTO preferences(kind, text, weight, source, evidence_count, active, created_at, updated_at) "
                         "VALUES (?,?,?, 'suggested', ?, 0, ?, ?)", (kind, term, w, total, now, now))
        out.append({"kind": kind, "text": term, "weight": w, "evidence": total})
    return out


def list_preferences(conn) -> list[dict]:
    return db.rows(conn, "SELECT * FROM preferences ORDER BY active DESC, kind, weight DESC, id")


def save_preference(conn, pid: int | None, kind: str, text: str, weight: float, active: bool, source: str = "manual") -> int:
    if kind not in ("guidance", "term_boost", "term_penalty", "fit_ignore"):
        raise ValueError("kind must be guidance, term_boost, term_penalty or fit_ignore")
    if kind in ("term_boost", "term_penalty") and not text.strip():
        raise ValueError("a boost or penalty needs a word or phrase")
    now = db.now_iso()
    with db.tx(conn):
        if pid:
            conn.execute("UPDATE preferences SET kind=?, text=?, weight=?, active=?, updated_at=? WHERE id=?",
                         (kind, text, weight, 1 if active else 0, now, pid))
            return pid
        return conn.execute("INSERT INTO preferences(kind, text, weight, source, evidence_count, active, created_at, updated_at) "
                            "VALUES (?,?,?,?, 0, ?, ?, ?)", (kind, text, weight, source, 1 if active else 0, now, now)).lastrowid


def ignore_feature(conn, feature: str) -> None:
    """Stop the learned fit from using one word or code (shown and undoable on the Learning page)."""
    if db.row(conn, "SELECT id FROM preferences WHERE kind='fit_ignore' AND text=?", (feature,)):
        with db.tx(conn):
            conn.execute("UPDATE preferences SET active=1, updated_at=? WHERE kind='fit_ignore' AND text=?", (db.now_iso(), feature))
        return
    save_preference(conn, None, "fit_ignore", feature, 0, True)


def set_active(conn, pid: int, active: bool) -> None:
    with db.tx(conn):
        conn.execute("UPDATE preferences SET active=?, updated_at=? WHERE id=?", (1 if active else 0, db.now_iso(), pid))


# Words that carry a reason's tone, not its subject ("we don't do that in-house"). Language, not business data,
# so they live here (recorded on docs/modules/core.md).
_REASON_STOP = set("""we our ours us you your i me my dont doesnt didnt isnt arent wasnt cant cannot wont not no nor too very
need needs needed require requires required requiring want wants like likes love loves good bad great poor fit fits
really just only more less much many most done make makes made work works job jobs outside inside house in-house
own something anything thing things lot lots way kind sort type stuff seems looks probably maybe also already
""".split())
_REASON_WORD = re.compile(r"[a-z][a-z0-9\-]{2,}")


def rule_suggestion(conn, notice_id: str) -> dict | None:
    """Turn the reason typed with a Good / Bad mark into a proposed boost or penalty rule (BR-024).

    Nothing is saved here: the Review page shows the phrases and the user saves, edits or skips the rule.
    Phrases that also appear in the notice come first, so the rule would have matched it.
    """
    from . import fitmodel, scoring, settings
    d = db.row(conn, "SELECT decision, reason FROM decisions WHERE notice_id=?", (notice_id,))
    if not d or d["decision"] not in ("pursue", "skip") or not (d["reason"] or "").strip():
        return None
    if d["reason"] in DEFAULT_REASONS[d["decision"]]:
        return None  # a stock reason says nothing specific about this notice
    o = db.row(conn, "SELECT title, description FROM opportunities WHERE notice_id=?", (notice_id,)) or {}
    text = ((o.get("title") or "") + "\n" + (o.get("description") or ""))
    stop = fitmodel.STOPWORDS | _REASON_STOP
    toks = [w.strip("-") for w in _REASON_WORD.findall(d["reason"].lower().replace("'", "").replace("’", ""))]
    keep = [w for w in toks if len(w) > 2 and w not in stop]
    pairs = [f"{a} {b}" for a, b in zip(toks, toks[1:]) if a not in stop and b not in stop and len(a) > 2 and len(b) > 2]
    kind = "term_boost" if d["decision"] == "pursue" else "term_penalty"
    have = {p["text"].lower() for p in db.rows(conn, "SELECT text FROM preferences WHERE kind=? AND active=1", (kind,))}
    # A rule matches its phrase plus s/es/ed/ing only, so "anodizing" misses "anodize": offer the notice's own spelling too.
    variants = []
    for w in keep:
        stem = re.sub(r"(ing|ed|es|e|s)$", "", w)
        if len(stem) >= 4 and not scoring._term_re(w).search(text):
            m = re.search(r"(?<![a-z0-9])" + re.escape(stem) + r"[a-z]{0,4}(?![a-z0-9])", text, re.I)
            if m:
                variants.append(m.group(0).lower())
    pair_hits = [p for p in pairs if scoring._term_re(p).search(text)]
    covered = {w for p in pair_hits for w in p.split()}  # "export" adds nothing once "export control" is offered
    ranked: list[str] = []
    for group in (pair_hits,
                  [w for w in keep if w not in covered and scoring._term_re(w).search(text)] + variants,
                  pairs,
                  [w for w in keep if w not in covered]):
        for p in group:
            if p not in ranked and p not in have:
                ranked.append(p)
    ranked = ranked[:5]
    if not ranked:
        return None
    return {"notice_id": notice_id, "decision": d["decision"], "reason": d["reason"], "kind": kind,
            "weight": settings.get("reason_rule_weight"), "candidates": ranked,
            "in_notice": [p for p in ranked if scoring._term_re(p).search(text)]}
