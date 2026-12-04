"""Clayton (Johnston County): the town's Development_Projects_view layer (public ArcGIS FeatureServer).
Fields: Development_Name, Permit_ID (e.g. 2025-23-CZM), Status (Proposed / Approved / blank), Development_Type,
Location, Description, Application_Type, Submittal_Date, Approved_Date."""
import re
import urllib.parse
from datetime import datetime, timezone

import devmap
import hollymap

LAYER = "https://services2.arcgis.com/3BS2TRsNO0kjX2cV/arcgis/rest/services/Development_Projects_view/FeatureServer/0"
GROUPS = {"residential": ("homes", "Homes"), "commercial": ("business", "Commercial"),
          "industrial": ("business", "Industrial"), "institutional": ("business", "Institutional"),
          "mixed use": ("business", "Mixed use"), "annexation": ("other", "Annexation")}
STATUSES = {"": "Proposed", "proposed": "Proposed", "approved": "Approved", "under construction": "Under Construction",
            "completed": "Completed"}
SKIP = ("denied", "withdrawn", "expired", "cancel")


def to_day(v):
    if v in (None, ""):
        return None
    if isinstance(v, (int, float)):
        return datetime.fromtimestamp(v / 1000, timezone.utc).date().isoformat()
    m = re.match(r"(\d{4})-(\d{2})-(\d{2})", str(v))
    return m.group(0) if m else None


def fetch_projects(fetch_fn=devmap.fetch_json):
    q = urllib.parse.urlencode({"where": "1=1", "outFields": "*", "returnGeometry": "true", "outSR": "4326",
                                "resultRecordCount": "2000", "f": "json"})
    data = fetch_fn(f"{LAYER}/query?{q}")
    if "features" not in data:
        raise RuntimeError(f"clayton layer: unexpected response {str(data)[:160]}")
    c, out = hollymap.clean, []
    for f in data["features"]:
        a = f["attributes"]
        name = c(a.get("Development_Name"))
        raw = (c(a.get("Status")) or "").lower()
        if not name or any(w in raw for w in SKIP) or raw not in STATUSES:
            continue
        status = STATUSES[raw]
        group, kind = GROUPS.get((c(a.get("Development_Type")) or "").lower()) or hollymap.classify(c(a.get("Description")), name)
        lat, lon = hollymap.center(f.get("geometry"))
        desc = " ".join(x for x in [c(a.get("Description")),
                                    f"Location: {c(a['Location'])}." if c(a.get("Location")) else None,
                                    f"Application: {c(a['Application_Type'])}." if c(a.get("Application_Type")) else None] if x)
        units = re.search(r"(\d[\d,]*)\s*(?:residential\s*)?(?:multi-family\s*)?(?:units|lots|homes|dwelling)", c(a.get("Description")) or "", re.I)
        out.append({"key": f"oid:{a.get('OBJECTID')}", "id": a.get("OBJECTID"), "name": name, "number": c(a.get("Permit_ID")),
                    "link": None, "link_label": "Town project page", "type": kind, "group": group, "kind": kind,
                    "status": status, "description": desc or None,
                    "lots": int(units.group(1).replace(",", "")) if units and group == "homes" else None,
                    "mf_units": None, "non_res_sq_ft": None, "lat": lat, "lon": lon, "master_plan": None,
                    "dates": {"proposed": to_day(a.get("Submittal_Date")), "approved": to_day(a.get("Approved_Date")),
                              "construction_start": None, "completed": None},
                    "hearing_date": None})
    return out
