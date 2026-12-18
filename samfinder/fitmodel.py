"""Learned fit: learns from Karl's Good / Bad marks which words, codes and agencies go with good fits.

No AI and no outside service. A small naive-Bayes style model:
  * Every marked notice (Good = Pursue, Bad = Skip; Maybe/Investigate is not used) is turned into
    features: title words, description words, NAICS, PSC, PSC group, department, notice type, set-aside.
  * Each feature gets a weight: how much more often it appears in Good marks than in Bad marks
    (log odds with smoothing). Features seen in fewer than `fit_min_feature_count` marked notices are ignored.
  * A notice's learned fit is the chance it's Good (0-1), pulled toward 50/50 while there are few marks
    (full strength at `fit_full_strength_marks`).
  * Every weight is visible on the Learning page, and any feature can be ignored there.

The capabilities profile is never changed (BR-020). Ranking adjustments: BR-022.
"""
from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass, field

from . import db, settings

GOOD, BAD = "pursue", "skip"

STOPWORDS = set("""a an and are as at be by for from has have in is it its of on or that the this to was were will with
this these those shall must may can should would not no all any each other such than then there their they them
which who whom whose what when where why how into onto upon under over per via within without also been being do does
government contractor contract contracts offeror offerors solicitation notice requirement requirements item items
please see attached attachment attachments document documents provide provided services service shall vendor vendors
quote quotes quotation date dates email phone number information award awarded federal agency department office
sam gov www http https com mil usa united states""".split())

_WORD = re.compile(r"[a-z][a-z0-9\-]{2,}")

_PREFIX_LABEL = {"t": "title word", "d": "description word", "naics": "NAICS", "psc": "PSC", "pscg": "PSC group",
                 "dept": "agency", "type": "notice type", "sa": "set-aside"}


def features(o: dict) -> set[str]:
    f: set[str] = set()
    title = (o.get("title") or "").lower()
    desc = (o.get("description") or "")[:4000].lower()
    for w in _WORD.findall(title):
        if w not in STOPWORDS:
            f.add("t:" + w)
    for w in _WORD.findall(desc):
        if w not in STOPWORDS:
            f.add("d:" + w)
    if (o.get("naics") or "").strip():
        f.add("naics:" + o["naics"].strip())
    psc = (o.get("psc") or "").strip().upper()
    if psc:
        f.add("psc:" + psc)
        f.add("pscg:" + psc[:2])
    if (o.get("department") or "").strip():
        f.add("dept:" + o["department"].strip().upper())
    if (o.get("notice_type") or "").strip():
        f.add("type:" + o["notice_type"].strip())
    if (o.get("set_aside_code") or "").strip():
        f.add("sa:" + o["set_aside_code"].strip())
    return f


def label(feature: str) -> str:
    kind, _, val = feature.partition(":")
    return f"{_PREFIX_LABEL.get(kind, kind)} “{val}”"


@dataclass
class Model:
    n_good: int = 0
    n_bad: int = 0
    weights: dict[str, float] = field(default_factory=dict)
    counts: dict[str, tuple[int, int]] = field(default_factory=dict)
    ignored: set[str] = field(default_factory=set)

    @property
    def ready(self) -> bool:
        need = settings.get("fit_min_marks_each")
        return self.n_good >= need and self.n_bad >= need

    @property
    def strength(self) -> float:
        return min(1.0, (self.n_good + self.n_bad) / max(1, settings.get("fit_full_strength_marks")))

    def predict(self, o: dict) -> tuple[float, list[tuple[str, float]]]:
        """Return (chance of Good 0-1, contributing features sorted by effect)."""
        if not self.ready:
            return 0.5, []
        contrib = [(f, self.weights[f]) for f in features(o) if f in self.weights]
        # Average rather than sum, so long descriptions don't swamp short ones; title/code features count double.
        total = sum(w * (2 if not f.startswith("d:") else 1) for f, w in contrib)
        n = sum(2 if not f.startswith("d:") else 1 for f, _ in contrib)
        logit = (total / math.sqrt(n)) if n else 0.0
        p = 1 / (1 + math.exp(-max(-20, min(20, logit))))
        p = 0.5 + (p - 0.5) * self.strength
        contrib.sort(key=lambda x: -abs(x[1]))
        return p, contrib


def train(conn, synthetic: bool = False) -> Model:
    # CROSS JOIN keeps SQLite starting from the (small) decisions table instead of scanning all opportunities.
    rows = db.rows(conn, """SELECT d.decision, o.* FROM decisions d CROSS JOIN opportunities o ON o.notice_id = d.notice_id
                            WHERE d.decision IN (?, ?) AND o.is_synthetic = ?""", (GOOD, BAD, 1 if synthetic else 0))
    ignored = {p["text"] for p in db.rows(conn, "SELECT text FROM preferences WHERE kind='fit_ignore' AND active=1")}
    m = Model(ignored=ignored)
    good, bad = Counter(), Counter()
    for r in rows:
        fs = features(r) - ignored
        if r["decision"] == GOOD:
            m.n_good += 1
            good.update(fs)
        else:
            m.n_bad += 1
            bad.update(fs)
    min_count = settings.get("fit_min_feature_count")
    a = 1.0
    for f in set(good) | set(bad):
        g, b = good[f], bad[f]
        if g + b < min_count:
            continue
        w = math.log((g + a) / (m.n_good + 2 * a)) - math.log((b + a) / (m.n_bad + 2 * a))
        if abs(w) < 0.3:
            continue
        m.weights[f] = max(-3.0, min(3.0, w))
        m.counts[f] = (g, b)
    return m


def adjustment(model: Model, o: dict) -> tuple[float, dict]:
    """Points added to (or taken from) a pre-score, and the explanation shown under 'How it was found'."""
    if not settings.get("fit_enabled") or not model.ready:
        return 0.0, {}
    p, contrib = model.predict(o)
    delta = round(settings.get("fit_weight") * (p - 0.5) * 2, 1)
    return delta, {"delta": delta, "chance": round(p * 100),
                   "why": [f"{label(f)} {'+' if w > 0 else '−'}" for f, w in contrib[:6]]}


def top_signals(model: Model, n: int = 25) -> tuple[list[dict], list[dict]]:
    items = [{"feature": f, "label": label(f), "weight": round(w, 2), "good": model.counts[f][0], "bad": model.counts[f][1]}
             for f, w in model.weights.items()]
    pos = sorted([i for i in items if i["weight"] > 0], key=lambda i: (-i["weight"], -(i["good"] + i["bad"])))[:n]
    neg = sorted([i for i in items if i["weight"] < 0], key=lambda i: (i["weight"], -(i["good"] + i["bad"])))[:n]
    return pos, neg
