"""Legistar Web API (webapi.legistar.com/v1/<client>/events), free and public for many clients."""
import json
import re
import urllib.parse
from datetime import timedelta


def hhmm(t):
    m = re.match(r"\s*(\d{1,2}):(\d{2})\s*([AP]M)", t or "", re.I)
    if not m:
        return None
    h = int(m.group(1)) % 12 + (12 if m.group(3).upper() == "PM" else 0)
    return f"{h:02d}:{m.group(2)}"


def https(u):
    return re.sub(r"^http://", "https://", u) if u else None


def fetch_events(client, today, fetch, before=120, after=120):
    lo = (today - timedelta(days=before)).isoformat()
    hi = (today + timedelta(days=after)).isoformat()
    q = urllib.parse.urlencode({"$filter": f"EventDate ge datetime'{lo}' and EventDate le datetime'{hi}'", "$orderby": "EventDate"},
                               quote_via=urllib.parse.quote)
    data = json.loads(fetch(f"https://webapi.legistar.com/v1/{client}/events?{q}"))
    if not isinstance(data, list):
        raise RuntimeError(f"legistar {client}: unexpected response {str(data)[:120]}")
    return data


def listings(events, keywords=None):
    out = []
    for e in events:
        board = (e.get("EventBodyName") or "").strip()
        if not board or (keywords and not any(k in board.lower() for k in keywords)):
            continue
        d = (e.get("EventDate") or "")[:10]
        if not d:
            continue
        text = " ".join(str(e.get(k) or "") for k in ("EventAgendaStatusName", "EventComment"))
        a = {"id": f"lg{e.get('EventId')}", "board": board, "meeting_date": d, "time": hhmm(e.get("EventTime")),
             "title": f"{board} {d}", "url": https(e.get("EventInSiteURL")) or "",
             "canceled": bool(re.search(r"(?i)cancel", text))}
        if e.get("EventAgendaFile"):
            a["file_url"] = https(e["EventAgendaFile"])
        out.append(a)
    return out


def upcoming(items, today):
    return sorted(({"date": a["meeting_date"], "time": a.get("time"), "title": a["board"], "board": a["board"],
                    "url": a["url"], "canceled": a.get("canceled", False)} for a in items if a["meeting_date"] >= today.isoformat()),
                  key=lambda m: (m["date"], m["time"] or ""))
