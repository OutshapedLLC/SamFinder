"""Stage C: attachment discovery, download and text extraction (PDF, DOCX, XLSX, TXT/CSV/HTML, ZIP).

Only run for promising candidates. Every attachment gets a status the user can see:
listed, ok, no_text (probably scanned), unsupported, too_large, restricted, link, failed.
"""
from __future__ import annotations

import io
import logging
import re
import zipfile
from pathlib import Path
from urllib.parse import unquote, urlparse

from . import db, lexicon, paths, scoring, settings, store
from .sam import api as samapi
from .sam import http

log = logging.getLogger(__name__)

SUPPORTED = {".pdf", ".docx", ".xlsx", ".xlsm", ".txt", ".csv", ".htm", ".html", ".rtf", ".zip", ".md"}


def _safe(name: str) -> str:
    return re.sub(r"[^\w.\- ]+", "_", name or "file")[:120]


def extract_text(name: str, data: bytes, depth: int = 0) -> tuple[str, str]:
    """Return (status, text)."""
    ext = Path(name.lower()).suffix
    try:
        if ext == ".pdf" or data[:5] == b"%PDF-":
            from pypdf import PdfReader
            reader = PdfReader(io.BytesIO(data))
            parts = []
            for i, page in enumerate(reader.pages[:400]):
                parts.append(f"[page {i + 1}] " + (page.extract_text() or ""))
            text = "\n".join(parts)
            letters = len(re.findall(r"[A-Za-z]", text))
            if letters < 200 * max(1, min(len(reader.pages), 5)) / 5:
                return "no_text", text
            return "ok", text
        if ext == ".docx" or (data[:2] == b"PK" and b"word/" in data[:4000]):
            import docx
            d = docx.Document(io.BytesIO(data))
            parts = [p.text for p in d.paragraphs]
            for t in d.tables:
                for row in t.rows:
                    parts.append(" | ".join(c.text.strip() for c in row.cells))
            return "ok", "\n".join(parts)
        if ext in (".xlsx", ".xlsm"):
            import openpyxl
            wb = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
            parts = []
            for ws in wb.worksheets:
                parts.append(f"[sheet {ws.title}]")
                for row in ws.iter_rows(values_only=True, max_row=3000):
                    vals = [str(v) for v in row if v not in (None, "")]
                    if vals:
                        parts.append(" | ".join(vals))
            return "ok", "\n".join(parts)
        if ext in (".txt", ".csv", ".md", ".rtf"):
            return "ok", data.decode("utf-8", errors="replace")
        if ext in (".htm", ".html"):
            return "ok", store.html_to_text(data.decode("utf-8", errors="replace"))
        if ext == ".zip" and depth == 0:
            parts, statuses = [], []
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                for info in z.infolist()[:30]:
                    if info.is_dir() or info.file_size > 30 << 20:
                        continue
                    st, tx = extract_text(info.filename, z.read(info), depth + 1)
                    statuses.append(st)
                    if tx:
                        parts.append(f"[{info.filename}]\n{tx}")
            return ("ok" if parts else "unsupported"), "\n\n".join(parts)
    except Exception as e:
        return "failed", f"extract error: {e}"
    return "unsupported", ""


class NeedsApi(Exception):
    """Attachments can't be listed right now: no SAM.gov API key, or today's API budget is used up."""


def discover(conn, notice_id: str, limitations: list) -> list[dict]:
    """List attachments. Real notices are looked up once through the official API (resourceLinks).

    SAM.gov's terms rule out bots on the website, so the website's own attachment endpoints are never used.
    Raises NeedsApi when the lookup is still needed but can't be done today.
    """
    opp = store.get(conn, notice_id) or {}
    if not opp.get("is_synthetic") and not opp.get("attachments_checked_at"):
        if not (settings.get("api_enabled") and settings.get_secret("sam_api_key")):
            raise NeedsApi("Attachments need the official SAM.gov API (add your API key in Settings).")
        try:
            samapi.lookup_attachments(conn, notice_id, opp.get("posted_date"))
        except http.RateLimited as e:
            raise NeedsApi(f"SAM.gov API budget for today is used up ({e}).") from e
        except Exception as e:
            limitations.append(f"{notice_id}: attachment list unavailable ({e}).")
    return db.rows(conn, "SELECT * FROM attachments WHERE notice_id=? ORDER BY id", (notice_id,))


def fetch_all(conn, notice_id: str, limitations: list) -> dict:
    """Download and extract attachments for one notice. Returns counts and combined text.

    Raises NeedsApi when the attachment list can't be fetched today; stops downloading (and leaves
    the rest 'listed' for another day) when the API budget runs out part-way.
    """
    atts = discover(conn, notice_id, limitations)
    max_bytes = settings.get("attachment_max_mb") << 20
    limit = settings.get("attachments_per_notice")
    counts = {"listed": len(atts), "ok": 0, "failed": 0, "unsupported": 0, "skipped": 0}
    texts = []
    for i, a in enumerate(atts):
        if a["status"] == "ok" and a["text_path"] and Path(a["text_path"]).exists():
            counts["ok"] += 1
            texts.append((a["name"], Path(a["text_path"]).read_text(encoding="utf-8", errors="replace")))
            continue
        if a["status"] in ("link", "restricted"):
            counts["unsupported"] += 1
            continue
        if i >= limit:
            _set(conn, a["id"], "skipped", f"over the per-notice limit of {limit}")
            counts["skipped"] += 1
            continue
        if a.get("size") and a["size"] > max_bytes:
            _set(conn, a["id"], "too_large", f"{a['size'] >> 20} MB > {max_bytes >> 20} MB limit")
            counts["skipped"] += 1
            continue
        try:
            data, real_name = _download(a, max_bytes)
        except http.RateLimited as e:
            limitations.append(f"{notice_id}: stopped downloading attachments ({e}); the rest wait for another day.")
            counts["skipped"] += len(atts) - i
            break
        except Exception as e:
            _set(conn, a["id"], "failed", str(e)[:300])
            counts["failed"] += 1
            continue
        name = a["name"] or real_name or f"attachment_{a['id']}"
        status, text = extract_text(name, data)
        folder = paths.ATTACH_DIR / _safe(notice_id)
        folder.mkdir(parents=True, exist_ok=True)
        (folder / _safe(name)).write_bytes(data)
        tpath = folder / (_safe(name) + ".txt")
        tpath.write_text(text or "", encoding="utf-8")
        with db.tx(conn):
            conn.execute("UPDATE attachments SET status=?, error=?, text_path=?, text_chars=?, fetched_at=?, size=COALESCE(size, ?), "
                         "name=COALESCE(name, ?) WHERE id=?",
                         (status, None if status == "ok" else _why(status), str(tpath), len(text or ""), db.now_iso(), len(data),
                          name, a["id"]))
        if status == "ok" or (status == "no_text" and text.strip()):
            texts.append((name, text))
            counts["ok"] += status == "ok"
            counts["unsupported"] += status != "ok"
        elif status == "failed":
            counts["failed"] += 1
        else:
            counts["unsupported"] += 1
    combined = "\n\n".join(f"===== {n} =====\n{t}" for n, t in texts)
    if combined:
        with db.tx(conn):
            store.set_attachment_text(conn, notice_id, combined)
    counts["text"] = combined
    return counts


def _why(status: str) -> str:
    return {"no_text": "little or no extractable text (probably scanned; OCR not available)",
            "unsupported": "file type not supported for text extraction",
            "failed": "could not read the file"}.get(status, status)


def _set(conn, att_id: int, status: str, err: str) -> None:
    with db.tx(conn):
        conn.execute("UPDATE attachments SET status=?, error=? WHERE id=?", (status, err, att_id))


def _download(a: dict, max_bytes: int) -> tuple[bytes, str | None]:
    url = a.get("url") or ""
    if url.startswith("file://"):
        p = Path(unquote(urlparse(url).path.lstrip("/")) if re.match(r"file:///[A-Za-z]:", url) else unquote(urlparse(url).path))
        return p.read_bytes(), None
    host = urlparse(url).hostname or ""
    if host == "sam.gov" or host.endswith(".sam.gov"):
        return samapi.download(url, max_bytes)  # official API link, with your key, counted
    raise ValueError("not a SAM.gov API link; open it in your browser")


def relevant_excerpts(text: str, terms: list[str], max_chars: int) -> str:
    """Pick the passages that matter (plan + capability terms, dimensions), keeping document order.

    Each document's opening is always kept (scope statements usually live there).
    """
    if len(text) <= max_chars:
        return text
    docs = re.split(r"(?m)^===== (.+?) =====$", text)
    chunks: list[tuple[int, int, str, float]] = []  # (doc_index, order, chunk, score)
    all_terms = list(dict.fromkeys(terms + lexicon.CAPABILITY_TERMS))
    idx = 0
    pieces = [("document", docs[0])] if docs[0].strip() else []
    pieces += [(docs[i], docs[i + 1]) for i in range(1, len(docs) - 1, 2)]
    for di, (name, body) in enumerate(pieces):
        paras = [p for p in re.split(r"\n\s*\n|(?<=\.)\n", body) if p.strip()]
        buf = ""
        order = 0
        for p in paras:
            buf += p.strip() + "\n"
            if len(buf) > 900:
                chunks.append((di, order, buf, _chunk_score(buf, all_terms, order)))
                order += 1
                buf = ""
        if buf:
            chunks.append((di, order, buf, _chunk_score(buf, all_terms, order)))
        idx += 1
    chosen, used = [], 0
    for c in sorted(chunks, key=lambda c: -c[3]):
        if used + len(c[2]) > max_chars:
            continue
        chosen.append(c)
        used += len(c[2])
    chosen.sort(key=lambda c: (c[0], c[1]))
    out, last_doc = [], None
    for di, order, chunk, _ in chosen:
        if di != last_doc:
            out.append(f"===== {pieces[di][0]} (excerpts) =====")
            last_doc = di
        out.append(chunk.strip())
    return "\n...\n".join(out)


def _chunk_score(chunk: str, terms: list[str], order: int) -> float:
    s = sum(min(c, 3) for c in scoring.find_terms(chunk, terms).values())
    s += 2 * len(lexicon.parse_dimensions(chunk, limit=5))
    if order < 2:
        s += 4  # openings: scope, background
    return s
