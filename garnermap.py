"""Garner "Development Activity Map" data (public ArcGIS FeatureServer Active_Development_Projects).

Fields: Proj_Name, Phase (Application in Progress / Under Review / Recently Approved /
Under Construction), Type (Residential / Commercial / Mixed Use / Institutional / Industrial),
Use_, TotalUnits, SFR_Units, Townhomes, MF_Units, Rel_Zoning, CaseNumber, LastUpdated,
FirstAdded, COs (certificates of occupancy), CO_Percentage.
"""
import urllib.parse
from datetime import date, datetime, timezone

import devmap
import hollymap

LAYER = ("https://services1.arcgis.com/o3ok0s2woZDh8Saq/ArcGIS/rest/services/"
         "Active_Development_Projects/FeatureServer/0")
PHASE = {"application in progress": "Proposed", "under review": "Proposed",
         "recently approved": "Approved", "under construction": "Under Construction"}
GROUPS = {"residential": ("homes", "Homes"), "commercial": ("business", "Commercial"),
          "mixed use": ("business", "Mixed use"), "industrial": ("business", "Industrial"),
          "institutional": ("business", "Institutional")}


def day(v):
    """DateOnly fields arrive as epoch ms or as a 'YYYY-MM-DD' string."""
    if isinstance(v, (int, float)):
        return datetime.fromtimestamp(v / 1000, tz=timezone.utc).date().isoformat()
    if isinstance(v, str) and len(v) >= 10 and v[4] == "-":
        return v[:10]
    return None


def num(v):
    return v if isinstance(v, (int, float)) and v > 0 else None


def record(f):
    a = f.get("attributes") or {}
    c = hollymap.clean
    group, kind = GROUPS.get((c(a.get("Type")) or "").lower(), ("other", "Other development"))
    raw = c(a.get("Phase"))
    status = PHASE.get((raw or "").lower(), raw)
    units = num(a.get("TotalUnits")) or sum(num(a.get(k)) or 0 for k in ("SFR_Units", "Townhomes", "MF_Units")) or None
    bits = []
    if c(a.get("Use_")):
        bits.append(f"{c(a['Use_'])}.")
    if raw == "Application in Progress":
        bits.append("The application has been filed and is not yet under full review.")
    if units and group == "homes":
        bits.append(f"{units} homes planned.")
    if num(a.get("COs")) and units:
        bits.append(f"{int(a['COs'])} of {units} homes finished so far.")
    first, last = day(a.get("FirstAdded")), day(a.get("LastUpdated"))
    dates = {"proposed": first, "approved": None, "construction_start": None, "completed": None}
    if status == "Approved":
        dates["approved"] = last
    elif status == "Under Construction":
        dates["construction_start"] = last
    case = c(a.get("CaseNumber")) or c(a.get("Rel_Zoning"))
    lat, lon = hollymap.center(f.get("geometry"))
    return {
        "key": f"oid:{a.get('OBJECTID')}", "id": a.get("OBJECTID"), "name": c(a.get("Proj_Name")), "number": case,
        "link": None, "link_label": None, "type": kind, "group": group, "kind": kind, "status": status,
        "description": " ".join(bits) or None, "lots": units if group == "homes" else None, "mf_units": None,
        "non_res_sq_ft": None, "lat": lat, "lon": lon, "master_plan": None, "dates": dates, "hearing_date": None,
    }


def fetch_projects(fetch_fn=devmap.fetch_json):
    q = urllib.parse.urlencode({"where": "1=1", "outFields": "*", "returnGeometry": "true",
                                "outSR": "4326", "resultRecordCount": "2000", "f": "json"})
    data = fetch_fn(f"{LAYER}/query?{q}")
    if "features" not in data:
        raise RuntimeError(f"unexpected response: {str(data)[:200]}")
    return [r for r in (record(f) for f in data["features"]) if r["name"]]
