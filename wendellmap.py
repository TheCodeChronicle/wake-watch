"""Wendell: Granicus agenda feed (townofwendellnc.granicus.com) and the town's
Development_Projects ArcGIS layer (statuses Proposed / Approved / Under Construction / Completed)."""
import html
import re
import urllib.parse
from datetime import date, datetime

import devmap
import hollymap

LAYER = ("https://services5.arcgis.com/eqafRVo2WxMvxwGw/arcgis/rest/services/"
         "Development_Projects_20250808/FeatureServer/0")
ITEM_RE = re.compile(r"(?is)<item>(.*?)</item>")
TITLE_RE = re.compile(r"(?i)^(.*?)\s*-\s*([A-Z][a-z]{2}) (\d{1,2}), (\d{4})\s*$")
MONTHS = {m: i for i, m in enumerate(["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"], 1)}
GROUPS = {"residential": ("homes", "Homes"), "commercial": ("business", "Commercial"),
          "non-residential": ("business", "Non-residential"), "mixed-use": ("business", "Mixed use"),
          "institutional/school": ("business", "Institutional / school")}
STATUSES = {"proposed": "Proposed", "approved": "Approved", "under construction": "Under Construction",
            "completed": "Completed"}


def tag(block, name):
    m = re.search(rf"(?is)<{name}>(.*?)</{name}>", block)
    if not m:
        return None
    v = m.group(1).strip()
    v = re.sub(r"(?s)^<!\[CDATA\[(.*?)\]\]>$", r"\1", v)
    return html.unescape(v)


def packets(feed, since_iso=None):
    """Agenda listings from the Granicus agenda RSS feed (title: 'Board - Mon D, YYYY')."""
    out, seen = [], set()
    for block in ITEM_RE.findall(feed):
        title, link = tag(block, "title"), tag(block, "link")
        m = TITLE_RE.match(title or "")
        if not (m and link):
            continue
        try:
            d = date(int(m.group(4)), MONTHS[m.group(2)], int(m.group(3))).isoformat()
        except (KeyError, ValueError):
            continue
        clip = re.search(r"clip_id=(\d+)", link)
        key = "wd" + (clip.group(1) if clip else d)
        if key in seen or (since_iso and d < since_iso):
            continue
        seen.add(key)
        board = m.group(1).replace("Town Board of Commissioners", "Board of Commissioners").strip()
        out.append({"id": key, "board": board, "meeting_date": d, "title": f"{board} {d}", "url": link})
    return out


def upcoming(listings, today):
    return sorted(({"date": a["meeting_date"], "time": None, "title": a["board"], "board": a["board"],
                    "url": a["url"], "canceled": False} for a in listings if a["meeting_date"] >= today.isoformat()),
                  key=lambda m: m["date"])


def mdy(s):
    try:
        return datetime.strptime((s or "").strip(), "%m/%d/%Y").date().isoformat()
    except ValueError:
        return None


def fetch_projects(fetch_fn=devmap.fetch_json):
    q = urllib.parse.urlencode({"where": "1=1", "outFields": "*", "returnGeometry": "true", "outSR": "4326",
                                "resultRecordCount": "2000", "f": "json"})
    data = fetch_fn(f"{LAYER}/query?{q}")
    if "features" not in data:
        raise RuntimeError(f"wendell layer: unexpected response {str(data)[:160]}")
    c, out = hollymap.clean, []
    for f in data["features"]:
        a = f["attributes"]
        name = c(a.get("PROJECT_NAME"))
        status = STATUSES.get((c(a.get("DEV_STATUS")) or "").lower())
        if not name or not status or (c(a.get("Visible")) or "Y").upper() == "N":
            continue
        group, kind = GROUPS.get((c(a.get("DEV_TYPE")) or "").lower()) or hollymap.classify(c(a.get("DESCRIPTION")), name)
        lat, lon = hollymap.center(f.get("geometry"))
        stage = {"Proposed": "proposed", "Approved": "approved", "Under Construction": "construction_start",
                 "Completed": "completed"}[status]
        dates = {"proposed": None, "approved": None, "construction_start": None, "completed": None,
                 stage: mdy(a.get("UPDATED")) or hollymap.day(a.get("EditDate"))}
        units = a.get("UNIT_NO")
        try:
            lots = int(float(units)) if group == "homes" and units not in (None, "") else None
        except (TypeError, ValueError):
            lots = None
        out.append({"key": f"oid:{a.get('OBJECTID')}", "id": a.get("OBJECTID"), "name": name, "number": None,
                    "link": c(a.get("LINK_PLANS")), "link_label": "Plans and details", "type": kind, "group": group,
                    "kind": kind, "status": status, "description": c(a.get("DESCRIPTION")), "lots": lots,
                    "mf_units": None, "non_res_sq_ft": None, "lat": lat, "lon": lon, "master_plan": None,
                    "dates": dates, "hearing_date": None})
    return out
