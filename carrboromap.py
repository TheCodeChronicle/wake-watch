"""Carrboro (Orange County): the town's Active Developments layer (public ArcGIS MapServer, layer 10).
CRMZ = type code (C commercial, R residential, M mixed use, Z rezoning); CRMZStatus = P pending / A approved."""
import re
import urllib.parse

import devmap
import hollymap

LAYER = "https://gis.carrboronc.gov/server/rest/services/SP/CurrentDevelopmentsSP/MapServer/10"
TYPES = {"C": ("business", "Commercial"), "R": ("homes", "Homes"), "M": ("business", "Mixed use"), "Z": ("other", "Rezoning")}
STATUSES = {"P": "Proposed", "A": "Approved"}


def fetch_projects(fetch_fn=devmap.fetch_json):
    q = urllib.parse.urlencode({"where": "1=1", "outFields": "*", "returnGeometry": "true", "outSR": "4326", "f": "json"})
    data = fetch_fn(f"{LAYER}/query?{q}")
    if "features" not in data:
        raise RuntimeError(f"carrboro layer: unexpected response {str(data)[:160]}")
    c, out = hollymap.clean, []
    for f in data["features"]:
        a = f["attributes"]
        name = c(a.get("DevelopmentName"))
        status = STATUSES.get((c(a.get("CRMZStatus")) or "").upper())
        if not name or not status or a.get("InReport") == 0:
            continue
        group, kind = TYPES.get((c(a.get("CRMZ")) or "").upper()) or hollymap.classify(c(a.get("ProjDesc")), name)
        desc = c(a.get("ProjDesc"))
        if group == "other" and desc:  # a rezoning request: say what it is for
            g2, _ = hollymap.classify(desc, name)
            group = g2 if g2 in ("homes", "business") else group
        lat, lon = hollymap.center(f.get("geometry"))
        units = re.search(r"(\d[\d,]*)\s*(?:residential\s*)?(?:units|lots|homes|dwelling)", desc or "", re.I)
        out.append({"key": f"oid:{a.get('OBJECTID')}", "id": a.get("OBJECTID"), "name": name, "number": c(a.get("EnergovID")),
                    "link": c(a.get("URL")), "link_label": "Town project record", "type": kind, "group": group, "kind": kind,
                    "status": status, "description": desc,
                    "lots": int(units.group(1).replace(",", "")) if units and group == "homes" else None,
                    "mf_units": None, "non_res_sq_ft": None, "lat": lat, "lon": lon, "master_plan": None,
                    "dates": {"proposed": None, "approved": None, "construction_start": None, "completed": None},
                    "hearing_date": None})
    return out
