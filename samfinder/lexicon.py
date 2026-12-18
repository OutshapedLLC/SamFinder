"""Deterministic terminology knowledge: concept families, procurement synonyms, NAICS/PSC hints,
poor-fit signals, and dimension handling.

This lets the app plan and pre-score searches without any AI (the app must work without AI), and it
gives the AI planner a vocabulary to build on. NAICS/PSC suggestions are starting points to verify,
not authoritative classifications; the UI shows how many local opportunities actually carry each code.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass, field


@dataclass
class Family:
    key: str
    label: str
    triggers: list[str]
    terms: list[str]
    naics: list[tuple[str, str]] = field(default_factory=list)
    psc: list[tuple[str, str]] = field(default_factory=list)
    materials: list[str] = field(default_factory=list)
    processes: list[str] = field(default_factory=list)
    queries: list[str] = field(default_factory=list)


N = {
    "326150": "Urethane and Other Foam Product (except Polystyrene) Manufacturing",
    "326140": "Polystyrene Foam Product Manufacturing",
    "326199": "All Other Plastics Product Manufacturing",
    "326130": "Laminated Plastics Plate, Sheet (except Packaging), and Shape Manufacturing",
    "333511": "Industrial Mold Manufacturing",
    "333514": "Special Die and Tool, Die Set, Jig, and Fixture Manufacturing",
    "339950": "Sign Manufacturing",
    "339999": "All Other Miscellaneous Manufacturing",
    "327390": "Other Concrete Product Manufacturing",
    "327999": "All Other Miscellaneous Nonmetallic Mineral Product Manufacturing",
    "541490": "Other Specialized Design Services",
    "541420": "Industrial Design Services",
    "541330": "Engineering Services",
    "541715": "Research and Development in the Physical, Engineering, and Life Sciences",
    "711510": "Independent Artists, Writers, and Performers",
    "712110": "Museums",
    "337215": "Showcase, Partition, Shelving, and Locker Manufacturing",
    "337212": "Custom Architectural Woodwork and Millwork Manufacturing",
    "336413": "Other Aircraft Parts and Auxiliary Equipment Manufacturing",
    "336612": "Boat Building",
    "238390": "Other Building Finishing Contractors",
    "238990": "All Other Specialty Trade Contractors",
    "561920": "Convention and Trade Show Organizers",
    "541850": "Indoor and Outdoor Display Advertising",
    "339920": "Sporting and Athletic Goods Manufacturing",
}
P = {
    "9330": "Plastics Fabricated Materials",
    "9390": "Miscellaneous Fabricated Nonmetallic Materials",
    "9340": "Glass Fabricated Materials",
    "6910": "Training Aids",
    "6920": "Armament Training Devices",
    "6930": "Operation Training Devices",
    "9905": "Signs, Advertising Displays, and Identification Plates",
    "7195": "Miscellaneous Furniture and Fixtures",
    "8145": "Specialized Shipping and Storage Containers",
    "5410": "Prefabricated and Portable Buildings",
    "5680": "Miscellaneous Construction Materials",
    "5610": "Mineral Construction Materials, Bulk",
    "1560": "Airframe Structural Components",
    "5985": "Antennas, Waveguides, and Related Equipment",
    "5975": "Electrical Hardware and Supplies",
    "8340": "Tents and Tarpaulins",
    "9999": "Miscellaneous Items",
    "R425": "Support - Professional: Engineering/Technical",
    "R499": "Support - Professional: Other",
    "T001": "Support - Arts/Graphics",
}


def _n(*codes):
    return [(c, N[c]) for c in codes]


def _p(*codes):
    return [(c, P[c]) for c in codes]


FAMILIES: list[Family] = [
    Family(
        "enclosure", "Covers, caps, domes, shells, housings and enclosures",
        triggers=["cover", "cap", "dome", "housing", "enclosure", "shroud", "shell", "lid", "hood", "canopy",
                  "radome", "fairing", "cowling", "hemisphere", "bubble"],
        terms=["cover", "protective cover", "equipment cover", "weather cover", "dust cover", "cap", "end cap",
               "dome", "radome", "antenna cover", "sensor housing", "housing", "enclosure", "molded enclosure",
               "custom enclosure", "shroud", "equipment shroud", "shell", "fabricated shell", "lid", "hood",
               "canopy", "fairing", "cowling", "nacelle", "bonnet", "skylight dome", "hatch cover", "tank lid",
               "fiberglass cover", "frp cover", "frp enclosure", "fiberglass enclosure", "fiberglass housing",
               "fiberglass dome", "plastic cover", "molded cover", "composite cover", "composite housing"],
        naics=_n("326199", "326130", "336413", "326150"),
        psc=_p("9330", "9390", "5985", "1560", "5975", "8145"),
        materials=["fiberglass", "frp", "grp", "composite", "polyurethane", "polyurea", "plastic", "thermoformed"],
        processes=["molding", "open-face molding", "lamination", "thermoforming", "cnc machining"],
        queries=["fiberglass cover", "radome", "protective dome", "equipment shroud", "molded enclosure",
                 "frp enclosure", "fiberglass housing", "custom cover fabricate"],
    ),
    Family(
        "sculpture", "Sculptures, monuments, dimensional objects and architectural features",
        triggers=["sculpture", "statue", "monument", "memorial", "dimensional", "architectural feature",
                  "public art", "art", "replica", "mascot", "landmark"],
        terms=["sculpture", "statue", "monument", "memorial", "public art", "artwork", "art installation",
               "replica", "dimensional letters", "dimensional sign", "dimensional object", "architectural feature",
               "architectural element", "ornamental", "decorative", "relief", "bas-relief", "mural relief",
               "mascot", "giant", "oversized", "life-size", "larger than life", "art core", "facade element",
               "column cover", "cornice", "medallion", "seal replica", "emblem", "plaque", "gateway sign"],
        naics=_n("711510", "339999", "339950", "327390", "541490"),
        psc=_p("9905", "9390", "T001", "5680"),
        materials=["foam", "eps", "hdu", "fiberglass", "bronze", "gfrc", "concrete", "resin"],
        processes=["sculpting", "cnc carving", "hardcoating", "casting", "molding", "finishing"],
        queries=["sculpture", "monument", "public art", "replica", "dimensional letters", "architectural feature",
                 "memorial", "statue fabrication"],
    ),
    Family(
        "exhibit", "Museum, visitor-center and display exhibits, props, themed environments",
        triggers=["exhibit", "museum", "display", "visitor center", "interpretive", "trade show", "diorama",
                  "prop", "themed", "kiosk", "showcase"],
        terms=["exhibit", "exhibits", "exhibit fabrication", "exhibit design", "museum", "visitor center",
               "interpretive", "interpretive exhibit", "interpretive display", "diorama", "display", "display case",
               "trade show booth", "trade show exhibit", "kiosk", "prop", "props", "themed environment",
               "scenic", "set fabrication", "model", "scale model", "physical model", "topographic model",
               "tactile model", "touchable", "hands-on exhibit", "wayside exhibit", "graphic panel", "mock-up",
               "mockup", "replica artifact"],
        naics=_n("541490", "337215", "339999", "712110", "561920", "541850", "238390"),
        psc=_p("9905", "7195", "T001", "R499"),
        materials=["foam", "fiberglass", "acrylic", "wood", "hdu", "resin"],
        processes=["exhibit fabrication", "cnc", "3d printing", "finishing", "installation"],
        queries=["exhibit fabrication", "interpretive exhibit", "museum exhibit", "diorama", "scale model",
                 "visitor center exhibits", "tactile model", "trade show display"],
    ),
    Family(
        "foam", "Large custom foam components",
        triggers=["foam", "eps", "xps", "styrofoam", "polystyrene", "urethane foam", "hdu"],
        terms=["foam", "eps", "expanded polystyrene", "xps", "extruded polystyrene", "styrofoam", "polystyrene",
               "urethane foam", "polyurethane foam", "high density urethane", "hdu", "foam core", "foam block",
               "foam shape", "foam fabrication", "foam cutting", "hot wire", "foam insert", "foam form",
               "geofoam", "foam blocks", "lightweight fill", "void form", "foam target", "foam mockup",
               "foam model", "foam prop", "foam sculpture", "hardcoat", "hard coat", "foam coating"],
        naics=_n("326140", "326150", "339999"),
        psc=_p("9330", "9390", "5680", "6910"),
        materials=["eps", "xps", "hdu", "polyurethane foam", "styling board"],
        processes=["cnc foam machining", "hotwire cutting", "hardcoating"],
        queries=["foam", "eps foam", "geofoam", "foam blocks", "polystyrene foam", "foam fabrication",
                 "urethane foam", "foam target"],
    ),
    Family(
        "composite", "Fiberglass and composite parts, molds, patterns, plugs and tooling",
        triggers=["fiberglass", "frp", "grp", "composite", "mold", "mould", "pattern", "plug", "tooling",
                  "master", "laminate", "gelcoat"],
        terms=["fiberglass", "fibreglass", "frp", "fiber reinforced plastic", "fiberglass reinforced plastic",
               "grp", "glass reinforced", "composite", "composites", "gelcoat", "laminate", "layup", "lay-up",
               "mold", "molds", "mould", "pattern", "patterns", "plug", "master pattern", "tooling",
               "composite tooling", "mold making", "pattern making", "casting pattern", "foundry pattern",
               "mold fabrication", "male mold", "female mold", "fiberglass part", "fiberglass parts",
               "fiberglass panel", "fiberglass repair"],
        naics=_n("333511", "326199", "326130", "336612", "333514"),
        psc=_p("9330", "9340", "9390"),
        materials=["fiberglass", "frp", "epoxy", "polyester resin", "vinyl ester", "gelcoat", "carbon fiber"],
        processes=["pattern making", "mold making", "lamination", "cnc machining", "finishing"],
        queries=["fiberglass", "frp", "composite tooling", "mold fabrication", "pattern making",
                 "foundry pattern", "fiberglass panel", "gelcoat"],
    ),
    Family(
        "molded_pu", "Open-face molded polyurethane / polyurea parts",
        triggers=["polyurethane", "urethane", "polyurea", "cast", "molded", "rubber", "elastomer"],
        terms=["polyurethane", "urethane", "polyurea", "cast urethane", "molded urethane", "urethane casting",
               "elastomer", "molded part", "molded parts", "cast part", "spray polyurea", "coated foam",
               "protective coating", "bumper", "fender", "pad", "guard", "custom molded"],
        naics=_n("326150", "326199", "326130"),
        psc=_p("9330", "9390"),
        materials=["polyurethane", "polyurea", "elastomer"],
        processes=["open-face molding", "casting", "spraying"],
        queries=["cast urethane", "polyurea", "molded polyurethane", "urethane parts", "custom molded"],
    ),
    Family(
        "thermoform", "Thermoforming patterns, tooling and formed panels",
        triggers=["thermoform", "vacuum form", "vacuum-form", "formed plastic", "abs", "hdpe", "kydex"],
        terms=["thermoform", "thermoformed", "thermoforming", "vacuum formed", "vacuum forming", "vacuum-formed",
               "formed plastic", "plastic panel", "abs panel", "kydex", "pressure formed", "forming tool",
               "thermoforming mold"],
        naics=_n("326199", "333511"),
        psc=_p("9330"),
        materials=["abs", "hdpe", "petg", "acrylic", "polycarbonate", "kydex"],
        processes=["thermoforming tooling", "cnc machining"],
        queries=["thermoformed", "vacuum formed", "thermoforming mold", "formed plastic panel"],
    ),
    Family(
        "additive", "3D printing, prototypes, models and one-off products",
        triggers=["3d print", "3-d print", "additive", "prototype", "rapid prototyp", "model", "mock-up",
                  "mockup", "first article", "one-off", "custom part", "replacement part"],
        terms=["3d printing", "3d printed", "3-d printed", "additive manufacturing", "additively manufactured",
               "rapid prototyping", "prototype", "prototypes", "prototyping", "proof of concept", "mock-up",
               "mockup", "mock up", "physical model", "scale model", "form fit", "fit check", "first article",
               "one-off", "one of a kind", "custom fabricated", "custom fabrication", "reverse engineer",
               "reverse engineering", "3d scan", "obsolete part", "replacement part", "low volume",
               "fixture", "jig"],
        naics=_n("541715", "541420", "339999", "333514", "541330"),
        psc=_p("9390", "9330", "6910", "R425"),
        materials=["asa", "abs", "petg", "nylon", "pla", "resin"],
        processes=["3d printing", "large-format 3d printing", "cnc machining", "design development"],
        queries=["3d printing", "additive manufacturing", "prototype fabrication", "mock-up", "scale model",
                 "reverse engineering", "rapid prototyping", "physical model"],
    ),
    Family(
        "precast", "Precast concrete molds, patterns and formliners",
        triggers=["precast", "formliner", "form liner", "concrete form", "architectural concrete", "gfrc",
                  "cast stone", "textured concrete", "concrete relief"],
        terms=["precast", "precast concrete", "formliner", "form liner", "formliners", "concrete form",
               "architectural precast", "architectural concrete", "textured concrete", "concrete texture",
               "gfrc", "glass fiber reinforced concrete", "cast stone", "concrete relief", "simulated stone",
               "rock texture", "concrete mold", "custom form", "decorative concrete", "stamped concrete"],
        naics=_n("327390", "333511", "327999", "238990"),
        psc=_p("5610", "5680", "9390"),
        materials=["concrete", "gfrc", "urethane rubber", "foam"],
        processes=["pattern making", "mold making", "cnc machining"],
        queries=["formliner", "form liner", "architectural precast", "concrete texture", "gfrc",
                 "precast mold", "cast stone"],
    ),
    Family(
        "training", "Training aids, mock-ups, targets and simulators (physical)",
        triggers=["training aid", "training device", "target", "simulator", "mock", "mannequin", "trainer",
                  "range", "replica weapon", "inert", "decoy"],
        terms=["training aid", "training aids", "training device", "mock-up", "mockup", "trainer", "target",
               "3d target", "pop-up target", "silhouette", "decoy", "mannequin", "manikin", "simulator shell",
               "replica", "inert", "dummy", "cutaway", "cut-away", "training prop", "facade", "shoot house",
               "range target", "vehicle target", "vehicle mockup", "aircraft mockup", "breaching door"],
        naics=_n("339999", "339920", "326150", "541330"),
        psc=_p("6910", "6920", "6930", "9390"),
        materials=["foam", "fiberglass", "plastic", "polyurea"],
        processes=["fabrication", "cnc", "molding", "painting"],
        queries=["training aid", "mock-up", "3d target", "vehicle mockup", "training device fabrication",
                 "decoy", "replica"],
    ),
    Family(
        "signage", "Dimensional signage and branded objects",
        triggers=["sign", "signage", "letters", "logo", "seal", "emblem", "wayfinding", "monument sign"],
        terms=["sign", "signs", "signage", "monument sign", "dimensional letters", "channel letters", "logo",
               "seal", "emblem", "wayfinding", "entrance sign", "carved sign", "sandblasted sign", "hdu sign",
               "foam sign", "routed sign", "plaque"],
        naics=_n("339950", "541850", "339999"),
        psc=_p("9905"),
        materials=["hdu", "foam", "aluminum", "acrylic", "pvc"],
        processes=["cnc routing", "carving", "painting"],
        queries=["monument sign", "dimensional letters", "carved sign", "hdu sign", "entrance sign"],
    ),
]

# Always useful broadening terms (generic custom-fabrication language).
GENERAL_TERMS = ["custom fabricate", "custom fabricated", "custom fabrication", "fabricate and deliver",
                 "fabricate and install", "design and fabricate", "design, fabricate", "one-of-a-kind",
                 "non-standard", "nonstandard", "bespoke", "fabrication services", "manufacture and deliver",
                 "cnc", "cnc machining", "cnc router", "5-axis", "machined", "molded", "cast"]

GENERAL_QUERIES = ["design and fabricate", "custom fabrication", "fabricate and install"]

# Capability vocabulary drawn from OUTSHAPED_CAPABILITIES.md (used in pre-scoring).
CAPABILITY_TERMS = [
    "foam", "eps", "xps", "hdu", "urethane foam", "hardcoat", "fiberglass", "frp", "composite", "mold", "pattern",
    "plug", "tooling", "master", "polyurethane", "polyurea", "thermoform", "vacuum form", "3d print", "additive",
    "prototype", "mock-up", "mockup", "model", "sculpture", "monument", "exhibit", "display", "diorama", "replica",
    "formliner", "form liner", "precast", "gfrc", "cnc", "5-axis", "router", "hot wire", "dome", "radome",
    "enclosure", "housing", "shroud", "cover", "shell", "fairing", "prop", "sign", "dimensional", "art",
    "custom fabricat", "one-off", "one of a kind", "training aid", "target",
]

# Poor-fit signals (screening considerations, never automatic exclusions).
POOR_FIT_TERMS = {
    "janitorial": 6, "custodial": 6, "mowing": 6, "landscaping": 4, "grounds maintenance": 5, "snow removal": 5,
    "hvac": 3, "plumbing": 3, "roofing": 3, "paving": 4, "asphalt": 4, "dredging": 5, "demolition": 3,
    "staffing": 5, "temporary personnel": 5, "software": 4, "it services": 5, "cybersecurity": 5,
    "telecommunications": 3, "laboratory testing": 3, "medical": 3, "pharmaceutical": 6, "dental": 5,
    "food service": 6, "catering": 5, "fuel": 4, "ammunition": 4, "repair parts": 3, "overhaul": 3,
    "maintenance and repair": 4, "preventive maintenance": 4, "inspection services": 3, "lease": 3,
    "rental": 3, "transportation services": 4, "freight": 4, "moving services": 4, "training course": 3,
    "consulting": 2, "subscription": 5, "license renewal": 5, "sheet metal": 2, "weld": 2, "welding": 2,
    "forging": 4, "castings, steel": 4, "bearing": 4, "o-ring": 4, "gasket": 3, "valve": 2, "pump": 2,
    "battery": 3, "tire": 4, "uniform": 4, "furniture": 2, "carpet": 4, "painting services": 2,
}

# PSC prefixes that are usually poor fits (services, IT, medical, food, fuel, ...).
POOR_FIT_PSC_PREFIXES = {
    "J": "Maintenance/repair/rebuilding of equipment", "K": "Modification of equipment",
    "S": "Utilities and housekeeping", "D": "IT and telecom services", "7A": "IT", "7B": "IT", "7E": "IT",
    "7F": "IT", "7G": "IT", "7H": "IT", "7J": "IT", "65": "Medical/dental/vet supplies", "89": "Subsistence (food)",
    "91": "Fuels and lubricants", "Q": "Medical services", "V": "Transportation/travel", "W": "Lease/rental of equipment",
    "13": "Ammunition and explosives", "31": "Bearings", "53": "Hardware and abrasives",
}

# DLA/Navy automated buys: titles like "59--CABLE ASSY" (FSC prefix + item name).
DLA_PART_TITLE = re.compile(r"^\s*\d{2}--")

GOOD_FIT_NAICS = set(N)
GOOD_FIT_PSC = set(P) - {"9999", "R499", "R425"}


def families_for(text: str) -> list[Family]:
    t = text.lower()
    hits = [f for f in FAMILIES if any(tr in t for tr in f.triggers)]
    return hits


# ---------------------------------------------------------------- dimensions

_UNIT = {
    "ft": 12.0, "feet": 12.0, "foot": 12.0, "'": 12.0, "in": 1.0, "inch": 1.0, "inches": 1.0, '"': 1.0,
    "m": 39.3701, "meter": 39.3701, "meters": 39.3701, "metre": 39.3701, "metres": 39.3701,
    "cm": 0.393701, "mm": 0.0393701, "yd": 36.0, "yard": 36.0, "yards": 36.0,
}
_NUM = r"(\d+(?:\.\d+)?)"
_UNITS_RE = r"(feet|foot|ft\.?|inches|inch|in\.|in\b|meters|meter|metres|metre|m\b|cm|mm|yards|yard|yd|'|\")"
_DIM_RE = re.compile(_NUM + r"\s*(?:-|to|–)?\s*(?:" + _NUM + r")?\s*" + _UNITS_RE, re.I)
_DIM_WORD_RE = re.compile(r"(diameter|dia\.?|wide|width|tall|height|high|long|length|deep|depth|thick|radius)", re.I)


def parse_dimensions(text: str, limit: int = 60) -> list[dict]:
    """Find measurements in text and convert to inches. Returns [{inches, raw, kind}]."""
    out = []
    for m in _DIM_RE.finditer(text or ""):
        unit = m.group(3).lower().rstrip(".")
        if unit == "in" and not re.search(r"\d\s*in(\.|ch)", m.group(0), re.I):
            # bare "in" is usually the preposition ("3 in the room"); accept it only before a size word or "x"
            after = (text or "")[m.end(): m.end() + 14].lower()
            if not re.match(r"\s*(x\b|by\b|tall|wide|high|long|deep|thick|dia|diameter|square|sq\b|\)|,|$)", after):
                continue
        factor = _UNIT.get(unit)
        if not factor:
            continue
        a = float(m.group(1))
        b = float(m.group(2)) if m.group(2) else None
        ctx = text[m.end(): m.end() + 25] + " " + text[max(0, m.start() - 25): m.start()]
        kind = (_DIM_WORD_RE.search(ctx).group(1).lower() if _DIM_WORD_RE.search(ctx) else "")
        for v in ([a, b] if b else [a]):
            out.append({"inches": round(v * factor, 2), "raw": m.group(0).strip(), "kind": kind})
        if len(out) >= limit:
            break
    return out


def dimension_terms(min_in: float, max_in: float) -> list[str]:
    """Equivalent ways a size range may be written (feet, inches, meters)."""
    terms = set()
    lo_ft, hi_ft = math.floor(min_in / 12), math.ceil(max_in / 12)
    for ft in range(max(1, lo_ft), hi_ft + 1):
        terms.update({f"{ft} ft", f"{ft}-foot", f"{ft * 12} inch", f"{ft * 12}\""})
    lo_m, hi_m = min_in / 39.37, max_in / 39.37
    m = round(lo_m, 1)
    while m <= hi_m + 0.05:
        terms.add(f"{m:g} m")
        m = round(m + 0.3, 1)
    return sorted(terms)


def dimension_match(found: list[dict], min_in: float | None, max_in: float | None, tol: float = 0.25) -> list[dict]:
    if not min_in and not max_in:
        return []
    lo = (min_in or 0) * (1 - tol)
    hi = (max_in or min_in or 0) * (1 + tol)
    return [d for d in found if lo <= d["inches"] <= hi]


def parse_user_dimensions(text: str) -> dict | None:
    """Rough deterministic reading of sizes in a user's description (AI does this better)."""
    dims = parse_dimensions(text)
    if not dims:
        return None
    vals = [d["inches"] for d in dims]
    return {"min_in": min(vals), "max_in": max(vals),
            "notes": "Parsed from your description: " + ", ".join(sorted({d["raw"] for d in dims}))}
