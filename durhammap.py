"""Durham: city/county Planning FeatureServer, layer 17 'Development Cases' (permit-system export).
Only the cases people care about are kept: rezonings, annexations, special use permits and level 2-4 site plans."""
import re
import urllib.parse
from datetime import date, datetime, timedelta, timezone

import devmap
import hollymap

LAYER = "https://services2.arcgis.com/G5vR3cOjh6g2Ed8E/arcgis/rest/services/Planning/FeatureServer/17"
TYPES = {"Zoning Map Change": "Rezoning", "Initial Zoning Map Change": "Rezoning", "Consolidated Annexation": "Annexation",
         "Minor Special Use Permit": "Special use permit", "Level 2 - Administrative Site Plan": "Site plan",
         "Level 3 - Administrative Site Plan": "Site plan", "Level 4 - Administrative Site Plan": "Site plan"}
PROPOSED = {"under review", "received", "corrections required"}
APPROVED = {"approved", "approved with conditions"}


def day(ms):
    if not isinstance(ms, (int, float)):
        return None
    return datetime.fromtimestamp(ms / 1000, timezone.utc).date().isoformat()


def fetch_projects(fetch_fn=devmap.fetch_json, today=None):
    today = today or date.today()
    types = ",".join("'%s'" % t for t in TYPES)
    where = f"AppType IN ({types}) AND A_DATE >= DATE '{(today - timedelta(days=730)).isoformat()}'"
    recent_approval = (today - timedelta(days=365)).isoformat()
    c, out, offset = hollymap.clean, [], 0
    while True:
        q = urllib.parse.urlencode({"where": where, "outFields": "*", "returnGeometry": "true", "outSR": "4326",
                                    "resultRecordCount": "1000", "resultOffset": str(offset), "orderByFields": "OBJECTID", "f": "json"})
        data = fetch_fn(f"{LAYER}/query?{q}")
        if "features" not in data:
            raise RuntimeError(f"durham layer: unexpected response {str(data)[:160]}")
        for f in data["features"]:
            a = f["attributes"]
            raw, kind = (c(a.get("AppStatus")) or "").lower(), TYPES.get(c(a.get("AppType")))
            name = c(a.get("A_PROJECT_NAME"))
            if not kind or not name:
                continue
            decided = day(a.get("A_STATUS_DATE"))
            if raw in PROPOSED:
                status = "Proposed"
            elif raw in APPROVED and decided and decided >= recent_approval:
                status = "Approved"
            else:
                continue
            desc = c(a.get("A_DESCRIPTION"))
            group, _ = ("other", kind) if kind in ("Rezoning", "Annexation") else hollymap.classify(desc, name)
            lat, lon = hollymap.center(f.get("geometry"))
            out.append({"key": f"case:{c(a.get('A_NUMBER')) or a.get('OBJECTID')}", "id": a.get("OBJECTID"), "name": name,
                        "number": c(a.get("A_NUMBER")), "link": None, "link_label": "Town project page", "type": kind,
                        "group": group, "kind": kind, "status": status,
                        "description": " ".join(x for x in [desc, f"{c(a.get('AppType'))}; planner {c(a['CasePlanner'])}." if c(a.get("CasePlanner")) else f"{c(a.get('AppType'))}."] if x),
                        "lots": None, "mf_units": None, "non_res_sq_ft": None, "lat": lat, "lon": lon, "master_plan": None,
                        "dates": {"proposed": day(a.get("A_DATE")), "approved": decided if status == "Approved" else None,
                                  "construction_start": None, "completed": None}, "hearing_date": None})
        if not data.get("exceededTransferLimit") or not data["features"]:
            break
        offset += len(data["features"])
    return out
