"""Raleigh development data from the city's public ArcGIS services:
Development_Plans (site reviews and subdivisions) and Rezoning_Case_Boundaries_View.
"""
import urllib.parse
from datetime import timedelta

import devmap
import hollymap

BASE = "https://services.arcgis.com/v400IkDOw1ad7Yad/ArcGIS/rest/services"
PLAN_STATUS = {"submitted": "Proposed", "submitted - online": "Proposed", "in review": "Proposed",
               "review complete": "Proposed", "review in progress": "Proposed",
               "ready for issuance": "Approved", "in appeal period": "Approved", "approved": "Approved"}
PLAN_STATUS_SQL = ",".join(f"'{s.title() if s != 'submitted - online' else 'Submitted - Online'}'" for s in PLAN_STATUS)
EG_SEARCH = "https://raleighnc-energovpub.tylerhost.net/apps/selfservice#/search?m=1&fm=1&ps=10&pn=1&em=true&st="


def query(service, where, fetch_fn=devmap.fetch_json, fields="*"):
    q = urllib.parse.urlencode({"where": where, "outFields": fields, "returnGeometry": "true", "outSR": "4326",
                                "resultRecordCount": "2000", "f": "json"})
    data = fetch_fn(f"{BASE}/{service}/FeatureServer/0/query?{q}")
    if "features" not in data:
        raise RuntimeError(f"{service}: unexpected response {str(data)[:160]}")
    return data["features"]


def plan_record(f):
    a = f.get("attributes") or {}
    c = hollymap.clean
    status = PLAN_STATUS.get((c(a.get("status")) or "").lower())
    name = c(a.get("plan_name"))
    if not status or not name:
        return None
    units = a.get("units_req") or a.get("units_apprv") or 0
    sqft = a.get("sq_ft_req") or 0
    ptype = c(a.get("plan_type")) or ""
    if units > 0 or "subdivision" in ptype.lower():
        group, kind = "homes", "Homes"
    elif sqft > 0:
        group, kind = "business", "Commercial"
    else:
        group, kind = hollymap.classify(None, name)
    bits = []
    if "subdivision" in ptype.lower():
        bits.append("Plan to divide land into lots.")
    elif "site review" in ptype.lower():
        bits.append("Site plan for a new building or expansion.")
    if c(a.get("developer")):
        bits.append(f"Developer: {c(a['developer'])}.")
    if c(a.get("major_street")):
        bits.append(f"Near {c(a['major_street']).title()}.")
    lat, lon = hollymap.center(f.get("geometry"))
    num = c(a.get("plan_number"))
    return {
        "key": f"pl:{(num or str(a.get('OBJECTID'))).lower()}", "id": a.get("OBJECTID"), "name": name.title(),
        "number": num, "link": EG_SEARCH + urllib.parse.quote(num) if num else None, "link_label": "City plan record",
        "type": kind, "group": group, "kind": kind, "status": status, "description": " ".join(bits) or None,
        "lots": (a.get("lots_req") or units or None) if group == "homes" else None, "mf_units": None,
        "non_res_sq_ft": sqft or None if group != "homes" else None, "lat": lat, "lon": lon, "master_plan": None,
        "dates": {"proposed": hollymap.day(a.get("submitted")), "approved": hollymap.day(a.get("approved")) if status == "Approved" else None,
                  "construction_start": None, "completed": None},
        "hearing_date": None,
    }


def rezoning_record(f, since_iso):
    a = f.get("attributes") or {}
    c = hollymap.clean
    raw = (c(a.get("STATUS")) or "").lower()
    when = hollymap.day(a.get("StatusDate"))
    if raw == "in process":
        status = "Proposed"
    elif raw == "approved" and when and when >= since_iso:
        status = "Approved"
    else:
        return None
    case = c(a.get("ZONE_CASE"))
    bits = [f"Request to change zoning from {c(a.get('PrevZoning')) or '?'} to {c(a.get('ZON_REQ')) or '?'}."]
    if a.get("Acres"):
        bits.append(f"About {a['Acres']:.1f} acres.")
    lat, lon = hollymap.center(f.get("geometry"))
    return {
        "key": f"rz:{(case or str(a.get('OBJECTID'))).lower()}", "id": a.get("OBJECTID"),
        "name": c(a.get("Location")) or case, "number": case, "link": c(a.get("EG_Link")) or c(a.get("CurrentInfoLink")),
        "link_label": "City case record", "type": "Rezoning", "group": "other", "kind": "Rezoning", "status": status,
        "description": " ".join(bits), "lots": None, "mf_units": None, "non_res_sq_ft": None, "lat": lat, "lon": lon,
        "master_plan": None, "dates": {"proposed": None, "approved": when if status == "Approved" else None,
                                        "construction_start": None, "completed": None}, "hearing_date": None,
    }


def fetch_projects(today, fetch_fn=devmap.fetch_json):
    plans = query("Development_Plans",
                  f"submitted_yr >= {today.year - 1} AND status IN ({PLAN_STATUS_SQL})", fetch_fn)
    rez = query("Rezoning_Case_Boundaries_View",
                f"ZN_CASE_YEAR >= {today.year - 1} AND STATUS IN ('In Process','Approved')", fetch_fn)
    since = (today - timedelta(days=120)).isoformat()
    out = [p for p in (plan_record(f) for f in plans) if p]
    out += [p for p in (rezoning_record(f, since) for f in rez) if p]
    return out
