"""Rolesville: the town's Developments_WFL1 layer (public ArcGIS FeatureServer).
Fields: DevName, Status (In Review / Under Construction / Complete), Case_ (e.g. 'MA 22-10; ANX 22-09'),
Click (HTML link to the town project page), dev_lots, dev_acres, Zoning, CLASS."""
import re
import urllib.parse

import devmap
import hollymap

LAYER = "https://services5.arcgis.com/hWeFCqXp2ayouIVC/arcgis/rest/services/Developments_WFL1/FeatureServer/0"
STATUSES = {"in review": "Proposed", "under construction": "Under Construction", "complete": "Completed"}
RESIDENTIAL = re.compile(r"(?i)\b(?:R-?\d+\w*|R&\s?PUD|R\s?&\s?PUD|RL|RM|RH|R40W?|R30)\b")
HOME_WORDS = re.compile(r"(?i)subdivision|estates|ridge|farm|preserve|crest|falls|pointe?|creek|townhom|apartment|village|landing|run\b")


def lots(v):
    m = re.search(r"\d+", str(v or ""))
    return int(m.group()) if m else None


def fetch_projects(fetch_fn=devmap.fetch_json):
    q = urllib.parse.urlencode({"where": "1=1", "outFields": "*", "returnGeometry": "true", "outSR": "4326",
                                "resultRecordCount": "2000", "f": "json"})
    data = fetch_fn(f"{LAYER}/query?{q}")
    if "features" not in data:
        raise RuntimeError(f"rolesville layer: unexpected response {str(data)[:160]}")
    c, out = hollymap.clean, []
    for f in data["features"]:
        a = f["attributes"]
        name = c(a.get("DevName"))
        status = STATUSES.get((c(a.get("Status")) or "").lower())
        if not name or not status:
            continue
        n_lots = lots(a.get("dev_lots"))
        zoning = " ".join(filter(None, [c(a.get("CLASS")), c(a.get("Zoning"))]))
        if (n_lots and n_lots > 1) or RESIDENTIAL.search(zoning) or HOME_WORDS.search(name):
            group, kind = "homes", "Homes"
        else:
            group, kind = hollymap.classify(zoning, name)
        lat, lon = hollymap.center(f.get("geometry"))
        case = c(a.get("Case_"))
        href = re.search(r'href="([^"]+)"', a.get("Click") or "")
        desc = " ".join(x for x in [f"Zoning: {c(a['Zoning'])}." if c(a.get("Zoning")) else None,
                                    f"{a['dev_acres']} acres." if c(a.get("dev_acres")) else None,
                                    f"Cases: {case}." if case else None] if x)
        out.append({"key": f"oid:{a.get('OBJECTID')}", "id": a.get("OBJECTID"), "name": name,
                    "number": re.split(r"\s*;\s*", case)[0] if case else None,
                    "link": href.group(1) if href else None, "link_label": "Town project page", "type": kind,
                    "group": group, "kind": kind, "status": status, "description": desc or None,
                    "lots": n_lots if group == "homes" else None, "mf_units": None, "non_res_sq_ft": None,
                    "lat": lat, "lon": lon, "master_plan": None,
                    "dates": {"proposed": None, "approved": None, "construction_start": None, "completed": None},
                    "hearing_date": None})
    return out
