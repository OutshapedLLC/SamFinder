"""CSV and Excel export of results (same filters as the Results screen)."""
from __future__ import annotations

import csv
import io

from . import services

COLUMNS = [
    ("notice_id", "Notice ID"), ("title", "Title"), ("department", "Department"), ("subtier", "Agency"), ("office", "Office"),
    ("notice_type", "Notice type"), ("posted_date", "Posted"), ("response_deadline", "Response deadline"),
    ("score", "Score"), ("score_kind", "Score basis"), ("confidence", "AI confidence"), ("category", "Manufacturing category"),
    ("delivery", "Capability"), ("prime", "Prime potential"), ("subcontract", "Subcontract potential"),
    ("est_value_text", "Estimated value"), ("est_value_basis", "Value basis"), ("naics", "NAICS"), ("psc", "PSC"),
    ("set_aside", "Set-aside"), ("pop_state", "PoP state"), ("decision", "Decision"), ("solicitation_number", "Solicitation #"),
    ("url", "SAM.gov link"),
]


def _rows(conn, filters):
    rs, total = services.query_results(conn, filters, limit=100000)
    for r in rs:
        r["url"] = f"https://sam.gov/opp/{r['notice_id']}/view"
        if r.get("attachments_reviewed") is not None:
            r["score_kind"] = r["score_kind"] + (" + attachments" if r["attachments_reviewed"] else "")
    return rs


def to_csv(conn, filters) -> bytes:
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow([c[1] for c in COLUMNS])
    for r in _rows(conn, filters):
        w.writerow([r.get(k, "") if r.get(k) is not None else "" for k, _ in COLUMNS])
    return buf.getvalue().encode("utf-8-sig")


def to_xlsx(conn, filters) -> bytes:
    import openpyxl
    from openpyxl.styles import Font
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Opportunities"
    ws.append([c[1] for c in COLUMNS])
    for cell in ws[1]:
        cell.font = Font(bold=True)
    for r in _rows(conn, filters):
        ws.append([r.get(k) for k, _ in COLUMNS])
        link = ws.cell(row=ws.max_row, column=len(COLUMNS))
        link.hyperlink = link.value
    widths = {"Title": 60, "Department": 28, "Agency": 28, "Office": 28, "Manufacturing category": 30, "SAM.gov link": 45}
    for i, (_, h) in enumerate(COLUMNS, 1):
        ws.column_dimensions[openpyxl.utils.get_column_letter(i)].width = widths.get(h, 14)
    ws.freeze_panes = "B2"
    b = io.BytesIO()
    wb.save(b)
    return b.getvalue()
