"""Apex "Interactive Development Map" data (public ArcGIS FeatureServer, layer 0).

Fields: Name, Type (Residential / Non-Residential / Mixed Use / Public), Status (Proposed,
Approved, Under Construction, Under Study), More_Info (plans link), Submittal_Date,
Action_Date, Action_Taken (e.g. "TRC Approved", "Town Council Approved"), Planner.
Output records match devmap.py so one renderer handles every town.
"""
import urllib.parse

import devmap
import hollymap

LAYER = ("https://services1.arcgis.com/nry3yyvaEfskMEXA/ArcGIS/rest/services/"
         "Development/FeatureServer/0")

GROUPS = {"residential": ("homes", "Homes"), "non-residential": ("business", "Commercial"),
          "mixed use": ("business", "Mixed use"), "mixed-use": ("business", "Mixed use"),
          "public": ("other", "Public project")}
STATUS = {"proposed": "Proposed", "under study": "Proposed", "approved": "Approved",
          "under construction": "Under Construction", "completed": "Completed"}


def record(f):
    a = f.get("attributes") or {}
    c = hollymap.clean
    group, kind = GROUPS.get((c(a.get("Type")) or "").lower(), ("other", "Other development"))
    raw = c(a.get("Status"))
    status = STATUS.get((raw or "").lower(), raw)
    acted = hollymap.day(a.get("Action_Date"))
    dates = {"proposed": hollymap.day(a.get("Submittal_Date")), "approved": None,
             "construction_start": None, "completed": None}
    if status in ("Approved", "Under Construction"):
        dates["approved"] = acted
    bits = []
    if c(a.get("Action_Taken")):
        bits.append(f"Latest action: {c(a['Action_Taken'])}" + (f" ({acted})." if acted else "."))
    if status == "Proposed" and raw and raw.lower() == "under study":
        bits.append("Still being studied by the town.")
    if c(a.get("Planner")):
        bits.append(f"Town planner: {c(a['Planner'])}.")
    lat, lon = hollymap.center(f.get("geometry"))
    return {
        "key": f"fid:{a.get('FID')}", "id": a.get("FID"), "name": c(a.get("Name")), "number": None,
        "link": c(a.get("More_Info")), "link_label": "Plans and details",
        "type": kind, "group": group, "kind": kind, "status": status,
        "description": " ".join(bits) or None, "lots": None, "mf_units": None, "non_res_sq_ft": None,
        "lat": lat, "lon": lon, "master_plan": None, "dates": dates, "hearing_date": None,
    }


def fetch_projects(fetch_fn=devmap.fetch_json):
    q = urllib.parse.urlencode({"where": "1=1", "outFields": "*", "returnGeometry": "true",
                                "outSR": "4326", "resultRecordCount": "2000", "f": "json"})
    data = fetch_fn(f"{LAYER}/query?{q}")
    if "features" not in data:
        raise RuntimeError(f"unexpected response: {str(data)[:200]}")
    return [r for r in (record(f) for f in data["features"]) if r["name"]]
