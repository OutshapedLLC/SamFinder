import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


@pytest.fixture()
def conn(tmp_path, monkeypatch):
    monkeypatch.setenv("SAMFINDER_DATA", str(tmp_path))
    from samfinder import db, paths, settings
    monkeypatch.setattr(paths, "DATA_DIR", tmp_path)
    monkeypatch.setattr(paths, "ATTACH_DIR", tmp_path / "attachments")
    monkeypatch.setattr(paths, "BULK_DIR", tmp_path / "bulk")
    monkeypatch.setattr(paths, "REPORT_DIR", tmp_path / "reports")
    paths.ensure_dirs()
    c = db.connect(tmp_path / "test.db")
    db.set_conn(c)
    # Tests never touch the network or real keys.
    for env in settings.SECRET_NAMES.values():
        monkeypatch.delenv(env, raising=False)
    monkeypatch.setattr(settings, "get_secret", lambda name: None)
    settings.set_value("api_enabled", False, c)
    settings.set_value("bulk_enabled", False, c)
    settings.set_value("ai_provider", "none", c)
    yield c
    db.set_conn(None)
    c.close()


@pytest.fixture()
def synth(conn):
    from samfinder import synthetic
    synthetic.load(conn)
    return conn


class FakeAI:
    """Deterministic stand-in for an AI provider: judges by the synthetic 'expect' labels."""

    def __init__(self):
        self.calls = []

    def __call__(self, *, purpose, system, user, schema, model, effort="medium", max_tokens=0, cache_system=True, run_id=None):
        from samfinder import ai, synthetic
        self.calls.append(purpose)
        if purpose == "screen":
            items = []
            import re
            blocks = re.findall(r'<opportunity id="(\d+)">\nTitle: (.*?)\n', user)
            for idx, title in blocks:
                rec = next((r for r in synthetic.RECORDS if r["title"] == title), None)
                rel = rec and rec["expect"]["relevant"]
                items.append({"id": int(idx), "search_relevance": 80 if rel else 5, "outshaped_fit": 85 if rel else 5,
                              "category": "Other custom fabrication" if rel else "Not fabrication",
                              "physical_items": "x", "reason": "fake"})
            return ai.AIResult({"items": items}, "fake", model, 100, 50)
        if purpose == "deep":
            has_att = "attachment_text" in user
            a = {k: {"score": 80, "rationale": "fake"} for k in ("capability_fit", "commercial_potential", "profit_potential",
                                                                  "delivery_feasibility", "eligibility")}
            return ai.AIResult({"summary": "fake", "government_need": "", "physical_items": [], "design_engineering": "",
                                "processes": ["cnc"], "category": "Other custom fabrication", "materials": ["fiberglass"],
                                "object_types": ["shell"], "capability_classification": "hybrid", "delivery_model": "hybrid",
                                "capability_matches": [], "prime_potential": "medium", "subcontract_potential": "high",
                                "subcontract_notes": "", "qualifications": [], "obstacles": [],
                                "estimated_value": {"text": "unknown", "basis": "unknown", "low": 0, "high": 0},
                                "assessments": a, "confidence": {"score": 70 if has_att else 40, "rationale": ""},
                                "recommendation": "investigate", "next_steps": [], "excerpts": [], "unknowns": []},
                               "fake", model, 1000, 500)
        raise ai.AIUnavailable("plan not faked")


@pytest.fixture()
def fake_ai(conn, monkeypatch):
    from samfinder import ai
    f = FakeAI()
    monkeypatch.setattr(ai, "complete_json", f)
    monkeypatch.setattr(ai, "available", lambda: True)
    return f
