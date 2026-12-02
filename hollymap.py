"""Holly Springs "Interactive Development Map" data (public ArcGIS FeatureServer).

Layers: 0 Project Status (93), 4 Annexation, 5 Public Hearing.
Output records match the shape devmap.py produces so one renderer handles both towns.
"""
import re
import urllib.parse
from datetime import date, datetime, timezone

import devmap

BASE = ("https://gis.hollyspringsnc.us/ths_arcserver/rest/services/"
        "Planning/InteractiveDevelopment/FeatureServer")

CANON_STATUS = {
    "proposed": "Proposed", "approved": "Approved",
    "under construction": "Under Construction", "completed": "Completed",
    "under review": "Proposed", "in review": "Proposed", "submitted": "Proposed", "pending": "Proposed",
    "conditionally approved": "Approved", "construction": "Under Construction",
    "complete": "Completed", "built": "Completed",
}
STATUS_DATE_KEY = {"Proposed": "proposed", "Approved": "approved",
                   "Under Construction": "construction_start", "Completed": "completed"}

BUSINESS = re.compile(
    r"commercial|retail|office|restaurant|\bstores?\b|shopping|industrial|warehouse|hotel|motel|\bbank\b|"
    r"gas station|fuel|medical|hospital|clinic|school|church|daycare|child ?care|self[- ]?storage|"
    r"car ?wash|grocery|flex|non-?residential|business|brewery|fitness|pharmacy|drive[- ]?thru|"
    r"convenience|mixed[- ]?use|institutional|data center|manufactur|distribution|shop(?:s|ping)", re.I)
HOMES = re.compile(
    r"residential|single[- ]?family|townhome|townhouse|multi[- ]?family|apartment|dwelling|\blots?\b|"
    r"subdivision|condo|\bhomes?\b|\bunits?\b|senior living|assisted living", re.I)


def classify(description, name=""):
    text = f"{description or ''} {name or ''}"
    if BUSINESS.search(text):
        return "business", "Commercial"
    if HOMES.search(text):
        return "homes", "Homes"
    return "other", "Other development"


def canon_status(raw):
    s = " ".join((raw or "").split())
    return CANON_STATUS.get(s.lower(), s.title() if s else None)


def day(ms):
    if not isinstance(ms, (int, float)):
        return None
    return datetime.fromtimestamp(ms / 1000, tz=timezone.utc).date().isoformat()


def center(geom):
    """Bounding-box center of a point/polygon/line geometry (lat, lon in WGS84)."""
    if not geom:
        return None, None
    if "x" in geom and "y" in geom:
        return geom["y"], geom["x"]
    pts = []
    for key in ("rings", "paths"):
        for part in geom.get(key) or []:
            pts += part
    if not pts:
        return None, None
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    return round((min(ys) + max(ys)) / 2, 6), round((min(xs) + max(xs)) / 2, 6)


def clean(v):
    if isinstance(v, str):
        v = " ".join(v.split())
        return None if v.lower() in ("", "-", "n/a", "none", "null") else v
    return v


def query(layer, fetch_fn=devmap.fetch_json):
    q = urllib.parse.urlencode({"where": "1=1", "outFields": "*", "returnGeometry": "true",
                                "outSR": "4326", "resultRecordCount": "2000", "f": "json"})
    data = fetch_fn(f"{BASE}/{layer}/query?{q}")
    if "features" not in data:
        raise RuntimeError(f"layer {layer}: unexpected response {str(data)[:160]}")
    return data["features"]


def project_record(f):
    a = f.get("attributes") or {}
    desc = clean(a.get("Description"))
    group, kind = classify(desc, a.get("Name"))
    status = canon_status(clean(a.get("Status")))
    dates = {"proposed": None, "approved": None, "construction_start": None, "completed": None}
    if status in STATUS_DATE_KEY:
        dates[STATUS_DATE_KEY[status]] = day(a.get("Status_Date"))
    lat, lon = center(f.get("geometry"))
    num = clean(a.get("Project_Number"))
    return {
        "key": f"pn:{(num or str(a.get('OBJECTID'))).lower()}",
        "id": a.get("OBJECTID"), "name": clean(a.get("Name")), "number": num,
        "link": clean(a.get("Documentation")), "link_label": "Project documents",
        "type": kind, "group": group, "kind": kind, "status": status, "description": desc,
        "lots": None, "mf_units": None, "non_res_sq_ft": None, "lat": lat, "lon": lon,
        "master_plan": None, "dates": dates, "hearing_date": None,
        "needs_hearing": clean(a.get("Public_Hearing")),
    }


def annexation_record(f):
    a = f.get("attributes") or {}
    lat, lon = center(f.get("geometry"))
    acres = clean(a.get("Acreage"))
    bits = ["Request to bring this land into town limits."]
    if acres:
        bits.append(f"About {acres} acres.")
    if clean(a.get("Public_Hea")):
        bits.append(f"{clean(a.get('Public_Hea'))}.")
    num = clean(a.get("Annexation"))
    return {
        "key": f"anx:{(num or str(a.get('OBJECTID'))).lower()}",
        "id": a.get("OBJECTID"), "name": clean(a.get("Location")) or "Annexation request", "number": num,
        "link": None, "link_label": None, "type": "Annexation", "group": "other", "kind": "Annexation",
        "status": canon_status(clean(a.get("Status"))), "description": " ".join(bits),
        "lots": None, "mf_units": None, "non_res_sq_ft": None, "lat": lat, "lon": lon,
        "master_plan": None, "dates": {"proposed": None, "approved": None,
                                       "construction_start": None, "completed": None},
        "hearing_date": None,
    }


def fetch_projects(today, fetch_fn=devmap.fetch_json):
    projects = [project_record(f) for f in query(0, fetch_fn)]
    projects = [p for p in projects if p["name"]]
    annex = [annexation_record(f) for f in query(4, fetch_fn)]
    hearings = {}
    for f in query(5, fetch_fn):
        a = f.get("attributes") or {}
        num, d = clean(a.get("Project_Number")), day(a.get("Public_Hearing_Date"))
        if num and d:
            hearings[num.lower()] = (d, clean(a.get("Name")), f)
    by_num = {(p["number"] or "").lower(): p for p in projects}
    for num, (d, name, f) in hearings.items():
        if num in by_num:
            by_num[num]["hearing_date"] = d
        elif d >= today.isoformat():
            lat, lon = center(f.get("geometry"))
            projects.append({
                "key": f"pn:{num}", "id": None, "name": name or num, "number": num.upper(),
                "link": None, "link_label": None, "type": "Rezoning", "group": "other", "kind": "Rezoning",
                "status": "Proposed", "description": "Public hearing scheduled before the Town Council.",
                "lots": None, "mf_units": None, "non_res_sq_ft": None, "lat": lat, "lon": lon,
                "master_plan": None, "dates": {"proposed": None, "approved": None,
                                               "construction_start": None, "completed": None},
                "hearing_date": d})
    return projects + [a for a in annex if a["name"]]
