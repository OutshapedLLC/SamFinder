"""Attachments come only through the official SAM.gov API (SAM.gov terms: no bots on the website)."""
import io
from urllib.parse import parse_qs, urlsplit

import pytest

from samfinder import documents, indexer, settings, store
from samfinder.sam import http

PDF_LINK = "https://sam.gov/api/prod/opps/v3/opportunities/resources/files/abc123/download?api_key=null&token="


class FakeResp:
    def __init__(self, status=200, json_data=None, content=b"", headers=None):
        self.status_code, self._json, self.content, self.headers = status, json_data, content, headers or {}

    def json(self):
        return self._json

    def iter_content(self, n):
        stream = io.BytesIO(self.content)
        while chunk := stream.read(n):
            yield chunk


@pytest.fixture()
def real_notice(conn):
    store.upsert(conn, {"notice_id": "REAL-1", "title": "Fiberglass kiosk shells", "posted_date": "2026-12-10",
                        "description": "See attached SOW.", "active": "Yes", "notice_type": "Solicitation"}, "bulk")
    return conn


@pytest.fixture()
def fake_sam(monkeypatch, real_notice):
    calls = []
    settings.set_value("api_enabled", True, real_notice)
    monkeypatch.setattr(settings, "get_secret", lambda name: "TESTKEY" if name == "sam_api_key" else None)
    txt = b"Statement of work: fabricate 12 fiberglass kiosk shells. " * 20

    def fake_send(method, url, params=None, stream=False, timeout=None):
        calls.append((url, params))
        if "opportunities/v2/search" in url:
            p = dict(params)
            assert p["noticeid"] == "REAL-1" and p["postedFrom"] == "12/08/2026"
            return FakeResp(json_data={"opportunitiesData": [{"noticeId": "REAL-1", "resourceLinks": [PDF_LINK]}]})
        assert "website" not in url and "/resources?" not in url
        return FakeResp(content=txt, headers={"Content-Disposition": 'attachment; filename="SOW.txt"'})

    monkeypatch.setattr(http.session(), "request", fake_send)
    return calls


def test_no_key_means_no_attachment_lookup(real_notice):
    with pytest.raises(documents.NeedsApi):
        documents.discover(real_notice, "REAL-1", [])


def test_attachments_listed_and_downloaded_via_official_api(real_notice, fake_sam):
    lim = []
    c = documents.fetch_all(real_notice, "REAL-1", lim)
    assert c["ok"] == 1 and "kiosk shells" in c["text"]
    # one lookup + one download, both counted against the API budget, key sent on the download
    assert len(fake_sam) == 2 and http.usage_today("sam_api") == 2
    q = parse_qs(urlsplit(fake_sam[1][0]).query)
    assert q["api_key"] == ["TESTKEY"]
    att = real_notice.execute("SELECT name, status FROM attachments WHERE notice_id='REAL-1'").fetchone()
    assert tuple(att) == ("SOW.txt", "ok")
    # looked up once: a second pass costs no lookup call
    documents.fetch_all(real_notice, "REAL-1", lim)
    assert len(fake_sam) == 2


def test_indexer_stops_when_budget_is_used_up(real_notice, fake_sam):
    settings.set_value("api_daily_limit", 0, real_notice)
    stats = indexer.run(real_notice, limit=5)
    assert stats["notices"] == 0 and any("Stopped" in x for x in stats["limitations"])
    row = real_notice.execute("SELECT docs_indexed_at FROM opportunities WHERE notice_id='REAL-1'").fetchone()
    assert row[0] is None  # tried again another day
    assert fake_sam == []
