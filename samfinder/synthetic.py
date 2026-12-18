"""Synthetic test opportunities. Kept separate from real SAM.gov data:
notice IDs start with 'SYN-', is_synthetic=1, and every screen excludes them unless you ask for the
"Synthetic test data" view. Several titles deliberately avoid the matching keywords, so discovery has
to come from descriptions or attachments.
"""
from __future__ import annotations

import io
from datetime import date, timedelta
from pathlib import Path

from . import db, paths, store

D = lambda days: (date.today() + timedelta(days=days)).isoformat()  # noqa: E731

RECORDS = [
    {"notice_id": "SYN-001", "title": "Weather protection for antenna pedestals, Site 4",
     "notice_type": "Combined Synopsis/Solicitation", "naics": "334220", "psc": "5985", "department": "DEPT OF DEFENSE",
     "subtier": "DEPT OF THE AIR FORCE", "pop_state": "ND", "response_deadline": D(21),
     "description": "The government requires three (3) protective covers for existing satellite antenna pedestals. Each cover is "
                    "a shallow circular shell approximately 72-inch diameter and 14 inches tall, removable, non-structural, "
                    "UV stable, light gray. Contractor shall provide shop drawings for approval, fabricate, and deliver FOB destination. "
                    "Material may be FRP or equivalent molded composite.",
     "expect": {"relevant": True, "family": "enclosure"}},
    {"notice_id": "SYN-002", "title": "Replacement housings - coastal monitoring stations",
     "notice_type": "Solicitation", "naics": "334519", "psc": "6665", "department": "DEPT OF COMMERCE", "subtier": "NOAA",
     "pop_state": "OR", "response_deadline": D(30),
     "description": "NOAA requires replacement equipment housings for 12 coastal monitoring stations. See the attached Statement of Work "
                    "for requirements.",
     "attachments": [("SOW_station_housings.docx", "docx",
                      "STATEMENT OF WORK\n1. Scope: Provide 12 replacement instrument enclosures (housings) for coastal stations.\n"
                      "2. Each enclosure: 30 in x 24 in x 18 in, lightweight, impact resistant, open-face molded polyurethane or "
                      "polyurea shell over a foam core is acceptable. Mounting bosses per drawing D-102.\n"
                      "3. Finish: white, UV resistant coating. 4. Delivery within 90 days ARO.")],
     "expect": {"relevant": True, "family": "enclosure", "needs_attachment": True}},
    {"notice_id": "SYN-003", "title": "Visitor center enhancement - bison feature",
     "notice_type": "Sources Sought", "naics": "711510", "psc": "9905", "department": "DEPT OF THE INTERIOR",
     "subtier": "NATIONAL PARK SERVICE", "pop_state": "SD", "response_deadline": D(14),
     "description": "Sources sought for design and fabrication of a life-size bison figure (approx. 11 ft long, 6 ft tall) for the "
                    "visitor center lobby. Lightweight core with durable hard-coated finish, realistic painting, anchored to base. "
                    "Respondents should describe sculpting and finishing capability.",
     "expect": {"relevant": True, "family": "sculpture"}},
    {"notice_id": "SYN-004", "title": "Interpretive gallery renovation, Building 12",
     "notice_type": "Presolicitation", "naics": "541490", "psc": "R499", "department": "SMITHSONIAN INSTITUTION",
     "subtier": "SMITHSONIAN INSTITUTION", "pop_state": "DC", "response_deadline": D(40),
     "description": "Presolicitation for interpretive gallery renovation including exhibit design development, fabrication and "
                    "installation of exhibit elements: casework, a tactile topographic model of the watershed (8 ft x 5 ft), two "
                    "dioramas, graphic panels, and a replica artifact cast.",
     "expect": {"relevant": True, "family": "exhibit"}},
    {"notice_id": "SYN-005", "title": "Foundry tooling support",
     "notice_type": "Solicitation", "naics": "333511", "psc": "3460", "department": "DEPT OF DEFENSE",
     "subtier": "DEPT OF THE NAVY", "pop_state": "VA", "response_deadline": D(25),
     "description": "Provide one (1) CNC-machined wood or urethane board match-plate pattern and core boxes for a sand-cast pump volute, "
                    "approximately 5 ft long, per government CAD model. Pattern shall include draft and shrink allowance.",
     "expect": {"relevant": True, "family": "composite"}},
    {"notice_id": "SYN-006", "title": "Airframe component evaluation articles",
     "notice_type": "Combined Synopsis/Solicitation", "naics": "541715", "psc": "AC13", "department": "DEPT OF DEFENSE",
     "subtier": "DEPT OF THE ARMY", "pop_state": "AL", "response_deadline": D(18),
     "description": "Requirement for two full-scale fit-check articles of an aircraft sponson fairing (approx. 7 ft x 3 ft x 2 ft) produced "
                    "by large-format additive manufacturing from supplied STEP files; non-flight, for form/fit evaluation only.",
     "expect": {"relevant": True, "family": "additive"}},
    {"notice_id": "SYN-007", "title": "Bridge abutment architectural treatment, Route 9",
     "notice_type": "Solicitation", "naics": "327390", "psc": "5610", "department": "DEPT OF TRANSPORTATION",
     "subtier": "FEDERAL HIGHWAY ADMINISTRATION", "pop_state": "MT", "response_deadline": D(35),
     "description": "Furnish custom formliners producing a mountain-and-elk relief on cast-in-place abutment walls, 4 panels at "
                    "12 ft x 20 ft, artwork provided by the agency; contractor to develop 3D model, produce masters and liners.",
     "expect": {"relevant": True, "family": "precast"}},
    {"notice_id": "SYN-008", "title": "Barracks renovation, Building 210",
     "notice_type": "Solicitation", "naics": "236220", "psc": "Z2AA", "department": "DEPT OF DEFENSE",
     "subtier": "DEPT OF THE ARMY", "pop_state": "TX", "response_deadline": D(28),
     "description": "Renovation of barracks building including HVAC replacement, roofing, drywall, plumbing fixtures, electrical "
                    "upgrades, painting and flooring. Bonding required. General construction.",
     "expect": {"relevant": False}},
    {"notice_id": "SYN-009", "title": "Hydraulic fittings, machined",
     "notice_type": "Solicitation", "naics": "332710", "psc": "4730", "department": "DEFENSE LOGISTICS AGENCY",
     "subtier": "DLA LAND AND MARITIME", "pop_state": "OH", "response_deadline": D(10),
     "description": "Quantity 4,000 machined 316 stainless steel hydraulic fittings per drawing, tolerance +/-0.0005 in, AS9100 "
                    "certified source required, first article testing.",
     "expect": {"relevant": False}},
    {"notice_id": "SYN-010", "title": "Base operations support services",
     "notice_type": "Solicitation", "naics": "561210", "psc": "S216", "department": "DEPT OF DEFENSE",
     "subtier": "DEPT OF THE ARMY", "pop_state": "NC", "response_deadline": D(45),
     "description": "Base operations support services. See attached Performance Work Statement for all requirements.",
     "attachments": [("PWS_BOS.pdf", "pdf",
                      "PERFORMANCE WORK STATEMENT. Section 1 facilities management. Section 2 custodial. Section 3 grounds. "
                      "Section 7.4 Training Support: the contractor shall fabricate and deliver twelve (12) lightweight fiberglass "
                      "kiosk shells and four (4) full-scale vehicle mock-ups for the urban training site, foam core with "
                      "hard-coated finish, repainted annually. Subcontracting of specialty fabrication is permitted.")],
     "expect": {"relevant": True, "family": "training", "needs_attachment": True, "subcontract": True}},
]


def _docx_bytes(text: str) -> bytes:
    import docx
    d = docx.Document()
    for line in text.split("\n"):
        d.add_paragraph(line)
    b = io.BytesIO()
    d.save(b)
    return b.getvalue()


def _pdf_bytes(text: str) -> bytes:
    """Tiny valid one-page PDF with the given text (Helvetica, wrapped)."""
    words, lines, cur = text.split(), [], ""
    for w in words:
        if len(cur) + len(w) > 90:
            lines.append(cur)
            cur = w
        else:
            cur = (cur + " " + w).strip()
    lines.append(cur)
    esc = lambda s: s.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")  # noqa: E731
    stream = "BT /F1 10 Tf 40 760 Td 12 TL " + " ".join(f"({esc(l)}) Tj T*" for l in lines) + " ET"
    objs = ["<< /Type /Catalog /Pages 2 0 R >>", "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 5 0 R >> >> /Contents 4 0 R >>",
            f"<< /Length {len(stream)} >>\nstream\n{stream}\nendstream",
            "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for i, o in enumerate(objs, 1):
        offsets.append(len(out))
        out += f"{i} 0 obj\n{o}\nendobj\n".encode("latin-1")
    xref = len(out)
    out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode()
    for off in offsets:
        out += f"{off:010d} 00000 n \n".encode()
    out += f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF".encode()
    return bytes(out)


def load(conn=None) -> int:
    """Insert or refresh the synthetic set. Returns number of records."""
    conn = conn or db.get_conn()
    folder = paths.DATA_DIR / "synthetic_files"
    folder.mkdir(parents=True, exist_ok=True)
    with db.tx(conn):
        for r in RECORDS:
            rec = {k: v for k, v in r.items() if k not in ("attachments", "expect")}
            rec.update(is_synthetic=True, active="Yes", posted_date=D(-3), ui_link="")
            store.upsert(conn, rec, "synthetic")
            for name, kind, text in r.get("attachments", []):
                data = _docx_bytes(text) if kind == "docx" else _pdf_bytes(text)
                p = folder / f"{r['notice_id']}_{name}"
                p.write_bytes(data)
                conn.execute("INSERT OR IGNORE INTO attachments(notice_id, resource_id, name, url, size, status) VALUES (?,?,?,?,?, 'listed')",
                             (r["notice_id"], f"{r['notice_id']}-{name}", name, Path(p).resolve().as_uri(), len(data)))
    return len(RECORDS)


def revise(conn=None) -> str:
    """Simulate an amendment: SYN-001's deadline moves and quantity changes."""
    conn = conn or db.get_conn()
    r = dict(RECORDS[0])
    rec = {k: v for k, v in r.items() if k not in ("attachments", "expect")}
    rec.update(is_synthetic=True, response_deadline=D(35),
               description=r["description"].replace("three (3)", "five (5)"))
    with db.tx(conn):
        return store.upsert(conn, rec, "synthetic")


EXAMPLE_SEARCHES = [
    "Find projects that need some kind of cover, cap, dome, housing or enclosure approximately 4-8 feet in diameter and 1 foot tall. Material doesn't matter. We could manufacture it from foam, fiberglass, polyurethane or another suitable material.",
    "Find opportunities for large custom fabricated sculptures, monuments, dimensional objects or architectural features.",
    "Find projects that require large custom foam components, even if the government doesn't specifically mention foam.",
    "Find contracts that need custom fiberglass parts, molds, patterns, plugs or tooling.",
    "Find opportunities where a larger government contractor might need a subcontractor capable of producing unusual custom fabricated components.",
    "Find physical prototypes, custom models, large-scale 3D printed components, or one-off manufactured products.",
]
