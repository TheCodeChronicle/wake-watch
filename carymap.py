"""Cary development data from the town's open data portal (Opendatasoft API):
datasets `developments` (site plans, subdivisions ...) and `rezonings`.

Statuses: In Review, Approved, Active (work underway), Complete, Denied, Withdrawn, Expired.
Only recent, live items are shown: new plans (no revision suffix), not tree permits or revisions.
"""
import re
import urllib.parse
from datetime import date, timedelta

import devmap
import hollymap

BASE = "https://data.townofcary.org/api/explore/v2.1/catalog/datasets"
STATUS = {"in review": "Proposed", "approved": "Approved", "active": "Under Construction"}
NUM_RE = re.compile(r"^\d{2}-([A-Z]+)-\d+$")           # 27-DP-4667 (a revision would end in -A)
SKIP_CODES = {"TP", "SGN", "SIGN", "ZC", "ZV", "TC"}
SKIP_NAME = re.compile(r"revision|tree work|permit|sign\b|wall\b|minor|amendment|re-?approval|extension", re.I)
GROUPS = {"residential": ("homes", "Homes"), "commercial": ("business", "Commercial"),
          "industrial": ("business", "Industrial"), "mixed - commercial/residential": ("business", "Mixed use"),
          "mixed - other": ("business", "Mixed use"), "public/institutional": ("business", "Institutional")}


def query(dataset, where, fetch_fn=devmap.fetch_json, page=100, cap=3000):
    out, offset = [], 0
    while offset < cap:
        q = urllib.parse.urlencode({"where": where, "limit": page, "offset": offset, "order_by": "applicationdate desc"})
        data = fetch_fn(f"{BASE}/{dataset}/records?{q}")
        rows = data.get("results")
        if rows is None:
            raise RuntimeError(f"{dataset}: unexpected response {str(data)[:160]}")
        out += rows
        if len(rows) < page:
            break
        offset += page
    return out


def center(r):
    p = r.get("geo_point_2d") or {}
    return p.get("lat"), p.get("lon")


def development_record(r):
    num, name = r.get("applicationnumber") or "", (r.get("applicationname") or "").strip()
    m = NUM_RE.match(num)
    if not m or m.group(1) in SKIP_CODES or SKIP_NAME.search(name) or not name:
        return None
    status = STATUS.get((r.get("status") or "").lower())
    if not status:
        return None
    ug = (r.get("usegroup") or "").lower()
    group, kind = GROUPS.get(ug) or hollymap.classify(r.get("summarydescription"), name)
    if ug in ("", "undefined") and group == "other":
        group, kind = "other", "Development"
    lat, lon = center(r)
    units = int(r["totalunits"]) if r.get("totalunits") else None
    sqft = int(r["totalsqft"]) if r.get("totalsqft") else None
    acted = r.get("actiondate")
    return {
        "key": f"an:{num.lower()}", "id": r.get("salesforceid"), "name": name, "number": num,
        "link": r.get("idtapplicationurl") or r.get("finalactiondocumenturl"), "link_label": "Town project file",
        "type": r.get("usetype") or kind, "group": group, "kind": kind, "status": status,
        "description": (r.get("summarydescription") or "").strip() or None,
        "lots": units if group == "homes" else None, "mf_units": None,
        "non_res_sq_ft": sqft if group != "homes" else None, "lat": lat, "lon": lon, "master_plan": None,
        "dates": {"proposed": r.get("applicationdate"), "approved": acted if status != "Proposed" else None,
                  "construction_start": None, "completed": None},
        "hearing_date": None,
    }


def rezoning_record(r):
    status = STATUS.get((r.get("status") or "").lower())
    if status not in ("Proposed", "Approved"):
        return None
    lat, lon = center(r)
    bits = [(r.get("summarydescription") or "").strip()]
    if r.get("totalacreage"):
        bits.append(f"About {r['totalacreage']:.1f} acres.")
    return {
        "key": f"rz:{(r.get('applicationnumber') or '').lower()}", "id": r.get("salesforceid"),
        "name": (r.get("applicationname") or r.get("applicationnumber") or "").strip(),
        "number": r.get("applicationnumber"), "link": r.get("finalactiondocumenturl"), "link_label": "Town documents",
        "type": "Rezoning", "group": "other", "kind": "Rezoning", "status": status,
        "description": " ".join(b for b in bits if b) or None, "lots": None, "mf_units": None, "non_res_sq_ft": None,
        "lat": lat, "lon": lon, "master_plan": None,
        "dates": {"proposed": r.get("applicationdate"), "approved": r.get("actiondate") if status == "Approved" else None,
                  "construction_start": None, "completed": None},
        "hearing_date": None,
    }


def fetch_projects(today, fetch_fn=devmap.fetch_json):
    since = (today - timedelta(days=730)).isoformat()
    dev = query("developments",
                f'status in ("In Review","Approved","Active") and applicationdate >= date\'{since}\'', fetch_fn)
    rez_since = (today - timedelta(days=120)).isoformat()
    rez = query("rezonings",
                f'status in ("In Review","Approved") and applicationdate >= date\'{(today - timedelta(days=730)).isoformat()}\''
                f' and (status = "In Review" or actiondate >= date\'{rez_since}\')', fetch_fn)
    out = [p for p in (development_record(r) for r in dev) if p]
    out += [p for p in (rezoning_record(r) for r in rez) if p and p["name"]]
    return out
