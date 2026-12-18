"""Shared HTTP: retries with exponential backoff, 429 handling, daily usage counting."""
from __future__ import annotations

import logging
import random
import time
from datetime import date

import requests

from .. import db, settings

log = logging.getLogger(__name__)

USER_AGENT = "SamFinder/0.1 (opportunity discovery tool)"


class RateLimited(Exception):
    """The daily budget for a channel is used up, or the server keeps answering 429."""


class HttpError(Exception):
    def __init__(self, msg: str, status: int | None = None):
        super().__init__(msg)
        self.status = status


_session: requests.Session | None = None


def session() -> requests.Session:
    global _session
    if _session is None:
        _session = requests.Session()
        _session.headers["User-Agent"] = USER_AGENT
    return _session


def usage_today(channel: str, conn=None) -> int:
    conn = conn or db.get_conn()
    r = conn.execute("SELECT calls FROM api_usage WHERE day=? AND channel=?", (date.today().isoformat(), channel)).fetchone()
    return r[0] if r else 0


def _count(channel: str, conn=None) -> None:
    conn = conn or db.get_conn()
    with db.tx(conn):
        conn.execute(
            "INSERT INTO api_usage(day, channel, calls) VALUES (?,?,1) "
            "ON CONFLICT(day, channel) DO UPDATE SET calls=calls+1",
            (date.today().isoformat(), channel),
        )


def request(method: str, url: str, *, channel: str, params=None, stream=False, budget: int | None = None,
            timeout: int | None = None, allow_404: bool = False) -> requests.Response:
    """Send a request with retries. Counts every attempt against the channel's daily usage.

    budget: if given, refuse (RateLimited) once today's count reaches it.
    """
    retries = settings.get("http_retries")
    timeout = timeout or settings.get("http_timeout")
    last_err: Exception | None = None
    for attempt in range(retries + 1):
        if budget is not None and usage_today(channel) >= budget:
            raise RateLimited(f"Daily budget for {channel} reached ({budget} requests).")
        _count(channel)
        try:
            resp = session().request(method, url, params=params, stream=stream, timeout=timeout)
        except requests.RequestException as e:
            last_err = e
            _sleep(attempt)
            continue
        if resp.status_code == 429:
            wait = resp.headers.get("Retry-After")
            if attempt >= retries:
                raise RateLimited(f"{channel}: HTTP 429 Too Many Requests")
            _sleep(attempt, float(wait) if wait and wait.isdigit() else None)
            continue
        if resp.status_code >= 500:
            last_err = HttpError(f"{channel}: HTTP {resp.status_code}", resp.status_code)
            _sleep(attempt)
            continue
        if resp.status_code == 404 and allow_404:
            return resp
        if resp.status_code >= 400:
            body = resp.text[:300].replace("\n", " ")
            raise HttpError(f"{channel}: HTTP {resp.status_code}: {body}", resp.status_code)
        return resp
    raise HttpError(f"{channel}: failed after {retries + 1} attempts: {last_err}")


def _sleep(attempt: int, seconds: float | None = None) -> None:
    delay = seconds if seconds is not None else min(60.0, (2 ** attempt) + random.random())
    time.sleep(delay)
