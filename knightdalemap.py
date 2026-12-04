"""Knightdale: the town's Interactive Development Map points (public ArcGIS FeatureServer).
Fields: ProjectNam, Type, Links, DevStatus (Proposed / Approved / Under Construction / Completed / Do Not Display),
Status (detail such as 'Master Plan Under Review'), Descriptio, Units, Acres, Timeline."""
import re
import urllib.parse

import devmap
import hollymap

LAYER = "https://services9.arcgis.com/UZlevBDX5L87Y9kg/arcgis/rest/services/development_points/FeatureServer/0"
GROUPS = {"residential": ("homes", "Homes"), "commercial": ("business", "Commercial"),
          "mixed use": ("business", "Mixed use"), "industrial": ("business", "Industrial"),
          "institutional": ("business", "Institutional"), "public facility": ("other", "Public facility"),
          "utility": ("other", "Utility")}
STATUSES = {"proposed": "Proposed", "approved": "Approved", "under construction": "Under Construction",
            "completed": "Completed"}


def fetch_projects(fetch_fn=devmap.fetch_json):
    q = urllib.parse.urlencode({"where": "1=1", "outFields": "*", "returnGeometry": "true", "outSR": "4326",
                                "resultRecordCount": "2000", "f": "json"})
    data = fetch_fn(f"{LAYER}/query?{q}")
    if "features" not in data:
        raise RuntimeError(f"knightdale layer: unexpected response {str(data)[:160]}")
    c, out = hollymap.clean, []
    for f in data["features"]:
        a = f["attributes"]
        name = c(a.get("ProjectNam"))
        status = STATUSES.get((c(a.get("DevStatus")) or "").lower())
        if not name or not status:  # includes "Do Not Display"
            continue
        group, kind = GROUPS.get((c(a.get("Type")) or "").lower()) or hollymap.classify(c(a.get("Descriptio")), name)
        lat, lon = hollymap.center(f.get("geometry"))
        detail = c(a.get("Status"))
        desc = " ".join(x for x in [c(a.get("Descriptio")),
                                    f"Stage: {detail}." if detail and detail.lower() != status.lower() else None,
                                    f"Timeline: {c(a.get('Timeline'))}." if re.search(r"\d{4}", c(a.get("Timeline")) or "") else None] if x)
        m = re.search(r"\d+", c(a.get("Units")) or "")
        link = c(a.get("Links"))
        out.append({"key": f"fid:{a.get('FID')}", "id": a.get("FID"), "name": name, "number": None,
                    "link": link if link and link.startswith("http") else None, "link_label": "Town project page",
                    "type": kind, "group": group, "kind": kind, "status": status, "description": desc or None,
                    "lots": int(m.group()) if m and group == "homes" else None, "mf_units": None,
                    "non_res_sq_ft": None, "lat": lat, "lon": lon, "master_plan": None,
                    "dates": {"proposed": None, "approved": None, "construction_start": None, "completed": None},
                    "hearing_date": None})
    return out
