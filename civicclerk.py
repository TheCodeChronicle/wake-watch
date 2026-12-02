"""CivicClerk public API: meetings, categories and published agenda files.

CivicClerk publishes event times as local wall-clock time with a trailing "Z"
(e.g. a 7:00 PM Town Council meeting is "T19:00:00Z"), so we do NOT convert zones.
"""
import json
import urllib.parse
import urllib.request
from datetime import date, timedelta

UA = "wake-watch/0.1 (resident tool)"


def api(tenant):
    return f"https://{tenant}.api.civicclerk.com/v1"


def portal(tenant):
    return f"https://{tenant}.portal.civicclerk.com"


def fetch_json(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read().decode("utf-8", "replace"))


def fetch_events(tenant, since, until, fetch_fn=fetch_json, page=200):
    """All events with startDateTime in [since, until). Skips CivicClerk's far-future test records."""
    flt = f"startDateTime ge {since.isoformat()}T00:00:00Z and startDateTime lt {until.isoformat()}T00:00:00Z"
    out, skip = [], 0
    while skip <= 2000:
        url = (f"{api(tenant)}/Events?$filter={urllib.parse.quote(flt)}"
               f"&$orderby=startDateTime&$top={page}&$skip={skip}")
        data = fetch_fn(url)
        vals = data.get("value")
        if vals is None:
            raise RuntimeError(f"unexpected CivicClerk response: {str(data)[:200]}")
        out += vals
        if not vals:          # the server may cap a page below $top, so only an empty page ends the loop
            break
        skip += len(vals)
    return out


def category(e):
    return (e.get("categoryName") or e.get("eventCategoryName") or "").strip()


def wanted(e, categories):
    name = category(e).lower()
    return e.get("isPublished", "Published") == "Published" and any(c.lower() in name for c in categories)


def is_canceled(e):
    blob = " ".join(str(e.get(k) or "") for k in ("agendaName", "eventName", "eventDescription", "eventNotice"))
    return "cancel" in blob.lower()


def local_when(e):
    s = e.get("startDateTime") or e.get("eventDate") or ""
    return (s[:10], s[11:16] if len(s) >= 16 else None)


def agenda_file(e):
    files = e.get("publishedFiles") or []
    for f in files:
        if str(f.get("type", "")).lower() == "agenda":
            return f
    for f in files:
        t = str(f.get("type", "")).lower()
        if "agenda" in t and "packet" not in t:
            return f
    return None


def file_url(tenant, file_id, plain=False):
    return f"{api(tenant)}/Meetings/GetMeetingFileStream(fileId={file_id},plainText={'true' if plain else 'false'})"


def listings(events, tenant, categories):
    """Agendas that are posted and whose meetings aren't canceled."""
    out = []
    for e in events:
        if not wanted(e, categories) or is_canceled(e):
            continue
        f = agenda_file(e)
        if not f or not f.get("fileId"):
            continue
        d, _ = local_when(e)
        out.append({
            "id": f"cc{e['id']}",
            "board": category(e),
            "meeting_date": d,
            "title": e.get("agendaName") or e.get("eventName") or "",
            "url": f"{portal(tenant)}/event/{e['id']}/files/agenda/{f['fileId']}",
            "file_url": file_url(tenant, f["fileId"]),
            "file_id": f["fileId"],
        })
    return out


def meetings(events, tenant, categories, today, horizon_days=120):
    end = (today + timedelta(days=horizon_days)).isoformat()
    out = []
    for e in events:
        if not wanted(e, categories):
            continue
        d, t = local_when(e)
        if not (today.isoformat() <= d <= end):
            continue
        out.append({"date": d, "time": t, "title": e.get("eventName") or "", "category": category(e),
                    "url": f"{portal(tenant)}/event/{e['id']}/files", "canceled": is_canceled(e)})
    return sorted(out, key=lambda m: (m["date"], m["time"] or ""))
