"""Wake Forest: Board of Commissioners agenda PDFs (listed on one page) and the town's
Development Activity Dashboard layers (public ArcGIS FeatureServer).

Agenda files: /sites/default/files/uploads/agendas/M-D-YY_bocagenda.pdf (regular meeting)
              /sites/default/files/uploads/agendas/M-D-YY_bocwsagenda.pdf (work session)
Layers: Active_Developments_2026 (status Active / Under Review / Closed, development_type
"Approved|Under Review <Kind> Developments"), Under_Construction, Public_Hearing.
"""
import html
import re
import urllib.parse
from datetime import date, timedelta
from urllib.parse import urljoin

import devmap
import hollymap

AGENDA_RE = re.compile(r"""href="([^"]*?/uploads/agendas(?:-files)?/(\d{1,2})-(\d{1,2})-(\d{2})_(boc(?:ws)?agenda)[^"]*\.pdf)\"""", re.I)
BASE = "https://services1.arcgis.com/gqTCvanrwF2z2HEu/arcgis/rest/services"
KINDS = {"residential": ("homes", "Homes"), "commercial": ("business", "Commercial"),
         "mixed-use": ("business", "Mixed use"), "institutional": ("business", "Institutional"),
         "public": ("other", "Public project")}


def packets(page, base, today=None, since_iso=None):
    """Agenda PDFs on the Board of Commissioners page, as listings (regular meetings and work sessions)."""
    out, seen = [], set()
    for href, mo, dy, yr, kind in AGENDA_RE.findall(page):
        try:
            d = date(2000 + int(yr), int(mo), int(dy)).isoformat()
        except ValueError:
            continue
        url = urljoin(base, html.unescape(href))
        if url in seen or (since_iso and d < since_iso):
            continue
        seen.add(url)
        ws = kind.lower() == "bocwsagenda"
        board = "Board of Commissioners Work Session" if ws else "Board of Commissioners"
        out.append({"id": "wf" + url.rsplit("/", 1)[-1].rsplit(".", 1)[0], "board": board, "meeting_date": d,
                    "title": f"{board} {d}", "url": url})
    return out


def upcoming(listings, today):
    """A posted agenda dated today or later is the town's own notice of a coming meeting."""
    return sorted(({"date": a["meeting_date"], "time": None, "title": a["board"], "board": a["board"],
                    "url": a["url"], "canceled": False} for a in listings if a["meeting_date"] >= today.isoformat()),
                  key=lambda m: m["date"])


def query(service, fetch_fn=devmap.fetch_json):
    q = urllib.parse.urlencode({"where": "1=1", "outFields": "*", "returnGeometry": "true", "outSR": "4326",
                                "resultRecordCount": "2000", "f": "json"})
    data = fetch_fn(f"{BASE}/{service}/FeatureServer/0/query?{q}")
    if "features" not in data:
        raise RuntimeError(f"{service}: unexpected response {str(data)[:160]}")
    return data["features"]


def norm(name):
    return re.sub(r"[^a-z0-9]+", " ", (name or "").lower()).strip()


def blank(date_ms):
    return hollymap.day(date_ms)


def base_record(key, oid, name, number, link, label, kind, group, status, desc, f, dates):
    lat, lon = hollymap.center(f.get("geometry"))
    return {"key": key, "id": oid, "name": name, "number": number, "link": link, "link_label": label,
            "type": kind, "group": group, "kind": kind, "status": status, "description": desc,
            "lots": None, "mf_units": None, "non_res_sq_ft": None, "lat": lat, "lon": lon, "master_plan": None,
            "dates": {"proposed": None, "approved": None, "construction_start": None, "completed": None, **dates},
            "hearing_date": None}


def fetch_projects(fetch_fn=devmap.fetch_json):
    c = hollymap.clean
    out, by_name = [], {}
    for f in query("Active_Developments_2026", fetch_fn):
        a = f["attributes"]
        status_raw, typ, name = (c(a.get("status")) or ""), (c(a.get("development_type")) or ""), c(a.get("development_name"))
        if not name or status_raw.lower() not in ("active", "under review"):
            continue
        tl = typ.lower()
        review = tl.startswith("under review") or status_raw.lower() == "under review"
        kind_key = next((k for k in KINDS if k in tl), None)
        group, kind = KINDS.get(kind_key) or hollymap.classify(a.get("description"), name)
        number = c(a.get("case_number"))
        number = None if (number or "").upper() in ("N/A", "NA") else number
        desc = " ".join(x for x in [c(a.get("description")), f"Location: {c(a['location'])}." if c(a.get("location")) else None] if x)
        status = "Proposed" if review else "Approved"
        rec = base_record(f"ad:{a.get('OBJECTID')}", a.get("OBJECTID"), name, number, c(a.get("geocivix_link")),
                          "Town project file", kind, group, status, desc or None, f,
                          {"proposed": blank(a.get("created_date")),
                           "approved": blank(a.get("last_edited_date")) if status == "Approved" else None})
        out.append(rec)
        by_name[norm(name)] = rec
    for f in query("Under_Construction", fetch_fn):
        a = f["attributes"]
        name = c(a.get("development_name"))
        if not name or (c(a.get("Project_Status")) or "").lower() != "open":
            continue
        started = blank(a.get("CreationDate"))
        rec = by_name.get(norm(name))
        if rec:
            rec["status"], rec["dates"]["construction_start"] = "Under Construction", started
            continue
        group, kind = hollymap.classify(a.get("Notes"), name)
        out.append(base_record(f"uc:{a.get('OBJECTID')}", a.get("OBJECTID"), name, None, None, None, kind, group,
                               "Under Construction", c(a.get("Notes")), f, {"construction_start": started}))
    for f in query("Public_Hearing", fetch_fn):
        a = f["attributes"]
        name = c(a.get("development_name"))
        if not name or (c(a.get("Project_Status")) or "").lower() != "open":
            continue
        out.append(base_record(f"ph:{a.get('OBJECTID')}", a.get("OBJECTID"), name, None, c(a.get("Web_Link")),
                               "Town meeting portal", "Public hearing", "other", "Proposed", c(a.get("Notes")), f,
                               {"proposed": blank(a.get("CreationDate"))}))
    return out
