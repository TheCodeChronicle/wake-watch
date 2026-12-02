"""The town's own "What's Coming to Fuquay?" development map, read from its public
ArcGIS layer: one record per project with a type, a status (proposed, approved,
under construction, completed), a plain-English description and key dates.

We keep a history so the page can say "moved to Under Construction on <date>".
"""
import json
import urllib.parse
import urllib.request
from collections import Counter
from datetime import datetime, timezone

LAYER = ("https://gis1.fuquay-varina.org/server/rest/services/Public/"
         "Town_Information/MapServer/152")
UA = "wake-watch/0.1 (resident tool)"
BLANKS = {"", "-", "n/a", "none", "null"}


def fetch_json(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read().decode("utf-8", "replace"))


def _clean(v):
    if v is None:
        return None
    if isinstance(v, str):
        v = " ".join(v.split())
        return None if v.lower() in BLANKS else v
    return v


def _day(ms):
    """ArcGIS dates are epoch milliseconds (UTC midnight)."""
    if not isinstance(ms, (int, float)):
        return None
    return datetime.fromtimestamp(ms / 1000, tz=timezone.utc).date().isoformat()


def normalize(a):
    typ = _clean(a.get("development_type"))
    return {
        "id": a.get("objectid"),
        "group": "business" if typ in ("Non-Residential", "Business & Expansion") else "homes",
        "link_label": "Town project page",
        "name": _clean(a.get("project_name")),
        "link": _clean(a.get("project_link")),
        "type": _clean(a.get("development_type")),
        "status": _clean(a.get("development_status")),
        "description": _clean(a.get("development_description")),
        "lots": _clean(a.get("lots")),
        "mf_units": _clean(a.get("mf_units")),
        "non_res_sq_ft": _clean(a.get("non_res_sq_ft")),
        "lat": a.get("lat_y_inside"),
        "lon": a.get("lon_x_inside"),
        "master_plan": _clean(a.get("master_plan")),
        "dates": {
            "proposed": _day(a.get("date_proposed")),
            "approved": _day(a.get("date_approved")),
            "construction_start": _day(a.get("date_construction_start")),
            "completed": _day(a.get("date_completed")),
        },
    }


def fetch_projects(fetch_fn=fetch_json):
    q = urllib.parse.urlencode({"where": "1=1", "outFields": "*", "returnGeometry": "false",
                                "resultRecordCount": "2000", "f": "json"})
    data = fetch_fn(f"{LAYER}/query?{q}")
    feats = data.get("features")
    if feats is None:
        raise RuntimeError(f"unexpected response: {str(data)[:200]}")
    out = [normalize(f.get("attributes") or {}) for f in feats]
    return [p for p in out if p["name"]]


def key_of(p):
    return p.get("key") or " ".join((p["name"] or "").lower().split())


def merge(prev, current, today):
    """Update the stored project history from a fresh pull.

    Returns (projects_by_key, events). Each stored project keeps first_seen,
    the previous status and when the status last changed. The very first pull is
    a baseline: nothing in it counts as new or changed.
    """
    baseline = not prev
    now = today.isoformat()
    out, events = {}, []
    for p in current:
        k = key_of(p)
        old = prev.get(k)
        rec = dict(p)
        if old is None:
            rec["first_seen"] = now
            rec["baseline"] = baseline
            rec["status_changed"] = None
            rec["previous_status"] = None
            if not baseline:
                events.append({"kind": "new", "name": p["name"], "status": p["status"], "date": now})
        else:
            rec["first_seen"] = old.get("first_seen", now)
            rec["baseline"] = old.get("baseline", False)
            rec["status_changed"] = old.get("status_changed")
            rec["previous_status"] = old.get("previous_status")
            if old.get("status") != p["status"]:
                rec["previous_status"], rec["status_changed"] = old.get("status"), now
                events.append({"kind": "status", "name": p["name"], "from": old.get("status"),
                               "to": p["status"], "date": now})
        out[k] = rec
    return out, events


def summarize(projects):
    return (Counter(p["type"] for p in projects), Counter(p["status"] for p in projects))
