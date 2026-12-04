"""Zebulon: the town's Interactive Development Map layers (public ArcGIS FeatureServer):
Development (Status 'A Proposed' / 'B Approved' / 'C Under Construction' / 'D Completed') and
Pending_Board_Action (items headed to the Board of Commissioners, shown as Proposed)."""
import re
import urllib.parse

import devmap
import hollymap

BASE = "https://services9.arcgis.com/xhpj9ITJYYzAh542/arcgis/rest/services"
GROUPS = {"residential": ("homes", "Homes"), "commercial": ("business", "Commercial"),
          "industrial": ("business", "Industrial"), "mixed use": ("business", "Mixed use"),
          "institutional": ("business", "Institutional")}
STATUSES = {"proposed": "Proposed", "approved": "Approved", "under construction": "Under Construction",
            "completed": "Completed"}


def query(service, fetch_fn):
    q = urllib.parse.urlencode({"where": "1=1", "outFields": "*", "returnGeometry": "true", "outSR": "4326",
                                "resultRecordCount": "2000", "f": "json"})
    data = fetch_fn(f"{BASE}/{service}/FeatureServer/0/query?{q}")
    if "features" not in data:
        raise RuntimeError(f"{service}: unexpected response {str(data)[:160]}")
    return data["features"]


def norm(name):
    return re.sub(r"[^a-z0-9]+", " ", (name or "").lower()).strip()


def record(f, key, status, pending=False):
    c, a = hollymap.clean, f["attributes"]
    name, phase = c(a.get("Project")), c(a.get("Phase"))
    if not name:
        return None
    group, kind = GROUPS.get((c(a.get("Type")) or "").lower()) or hollymap.classify(c(a.get("Notes")), name)
    lat, lon = hollymap.center(f.get("geometry"))
    desc = " ".join(x for x in [c(a.get("Notes")), f"Location: {c(a['Address'])}." if c(a.get("Address")) else None,
                                "Waiting on a Board of Commissioners decision." if pending else None] if x)
    plans = c(a.get("Plans"))
    return {"key": key, "id": a.get("FID"), "name": f"{name} (phase {phase})" if phase else name, "number": None,
            "link": plans if plans and plans.startswith("http") else None, "link_label": "Plans and details",
            "type": kind, "group": group, "kind": kind, "status": status, "description": desc or None,
            "lots": a.get("ResidentialUnits") if group == "homes" else None, "mf_units": None,
            "non_res_sq_ft": a.get("NonResSqFt"), "lat": lat, "lon": lon, "master_plan": None,
            "dates": {"proposed": None, "approved": None, "construction_start": None, "completed": None},
            "hearing_date": None}


def fetch_projects(fetch_fn=devmap.fetch_json):
    out, seen = [], set()
    for f in query("Development", fetch_fn):
        status = STATUSES.get(re.sub(r"^[A-Z]\s+", "", hollymap.clean(f["attributes"].get("Status")) or "").lower())
        rec = status and record(f, f"dev:{f['attributes'].get('FID')}", status)
        if rec:
            out.append(rec)
            seen.add(norm(f["attributes"].get("Project")))
    for f in query("Pending_Board_Action", fetch_fn):
        rec = record(f, f"pba:{f['attributes'].get('FID')}", "Proposed", pending=True)
        if rec and norm(f["attributes"].get("Project")) not in seen:
            out.append(rec)
    return out
