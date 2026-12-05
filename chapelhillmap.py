"""Chapel Hill (Orange County): the town's CurrentDevelopmentActivity layer (public ArcGIS FeatureServer).
Fields: ProjectID, ProjectName, ProjectType, ProjectWebPage, StreetAddress, ProjectOverallStatus,
Application1..4 (+ ReviewStatus / ApprovalDate)."""
import re
import urllib.parse
from datetime import datetime, timezone

import devmap
import hollymap

LAYER = "https://gisweb.townofchapelhill.org/arcgis/rest/services/MapServices/CurrentDevelopmentActivity/FeatureServer/0"
STATUSES = {"": "Proposed", "concept plan": "Proposed", "formal development application under review": "Proposed",
            "zoning compliance, permitting and construction": "Under Construction", "development complete": "Completed"}
SKIP = ("withdrawn", "denied")


def to_day(v):
    if isinstance(v, (int, float)):
        return datetime.fromtimestamp(v / 1000, timezone.utc).date().isoformat()
    return None


def group_for(ptype, desc, name):
    t = (ptype or "").lower()
    if t.startswith("residential"):
        return "homes", "Homes"
    if t.startswith("mixed"):
        return "business", "Mixed use"
    if "retail" in t:
        return "business", "Retail"
    if "office" in t:
        return "business", "Office"
    if "industrial" in t:
        return "business", "Industrial"
    if "institutional" in t:
        return "business", "Institutional"
    if "park" in t:
        return "other", "Parks / open space"
    return hollymap.classify(desc, name)


def fetch_projects(fetch_fn=devmap.fetch_json):
    q = urllib.parse.urlencode({"where": "1=1", "outFields": "*", "returnGeometry": "true", "outSR": "4326",
                                "resultRecordCount": "2000", "f": "json"})
    data = fetch_fn(f"{LAYER}/query?{q}")
    if "features" not in data:
        raise RuntimeError(f"chapel hill layer: unexpected response {str(data)[:160]}")
    c, out = hollymap.clean, []
    for f in data["features"]:
        a = f["attributes"]
        name = c(a.get("ProjectName"))
        raw = (c(a.get("ProjectOverallStatus")) or "").lower()
        if not name or any(w in raw for w in SKIP) or raw not in STATUSES:
            continue
        status = STATUSES[raw]
        apps, approved = [], []
        for n in range(1, 5):
            an = c(a.get(f"Application{n}"))
            if not an:
                continue
            rs = c(a.get(f"Application{n}ReviewStatus"))
            apps.append(f"{an} ({rs})" if rs else an)
            d = to_day(a.get(f"Application{n}ApprovalDate"))
            if d and (rs or "").lower() == "approved":
                approved.append(d)
        group, kind = group_for(c(a.get("ProjectType")), None, name)
        lat, lon = hollymap.center(f.get("geometry"))
        desc = " ".join(x for x in [f"{c(a['ProjectType'])}." if c(a.get("ProjectType")) else None,
                                    f"Location: {c(a['StreetAddress'])}." if c(a.get("StreetAddress")) else None,
                                    f"Applications: {'; '.join(apps)}." if apps else None] if x)
        out.append({"key": f"pid:{c(a.get('ProjectID')) or a.get('OBJECTID')}", "id": a.get("ProjectID") or a.get("OBJECTID"),
                    "name": name, "number": c(a.get("ProjectID")), "link": c(a.get("ProjectWebPage")),
                    "link_label": "Town project page", "type": kind, "group": group, "kind": kind, "status": status,
                    "description": desc or None, "lots": None, "mf_units": None, "non_res_sq_ft": None,
                    "lat": lat, "lon": lon, "master_plan": None,
                    "dates": {"proposed": None, "approved": max(approved) if approved else None,
                              "construction_start": None, "completed": None},
                    "hearing_date": None})
    return out
