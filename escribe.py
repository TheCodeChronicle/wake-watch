"""eSCRIBE public meeting portal (used by Garner): meetings and posted agenda PDFs.

POST {portal}/MeetingsCalendarView.aspx/GetCalendarMeetings  {"calendarStartDate","calendarEndDate"}
returns {"d": [meeting, ...]}. StartDate is local wall-clock time ("2026/12/14 19:00:19").
A canceled meeting has " - CANCELED" appended to its MeetingType.
"""
import html
import json
import urllib.request
from datetime import timedelta

UA = "wake-watch/0.1 (resident tool)"


def post_json(url, body):
    req = urllib.request.Request(url, data=json.dumps(body).encode(), headers={
        "User-Agent": UA, "Content-Type": "application/json; charset=utf-8", "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read().decode("utf-8", "replace"))


def fetch_meetings(base, since, until, post_fn=post_json):
    body = {"calendarStartDate": f"{since.isoformat()}T00:00:00-05:00",
            "calendarEndDate": f"{until.isoformat()}T00:00:00-05:00"}
    data = post_fn(f"{base}/MeetingsCalendarView.aspx/GetCalendarMeetings", body)
    if not isinstance(data, dict) or "d" not in data:
        raise RuntimeError(f"unexpected eSCRIBE response: {str(data)[:200]}")
    return data["d"]


def name(m):
    return html.unescape((m.get("MeetingType") or m.get("MeetingName") or "")).strip()


def is_canceled(m):
    return "cancel" in name(m).lower() or "cancel" in (m.get("MeetingName") or "").lower()


def board(m):
    n = name(m)
    for sep in (" - CANCELED", " - CANCELLED"):
        n = n.replace(sep, "").replace(sep.lower(), "")
    return n.strip()


def wanted(m, categories):
    b = board(m).lower()
    return any(c.lower() in b for c in categories)


def when(m):
    s = m.get("StartDate") or ""
    return s[:10].replace("/", "-"), (s[11:16] if len(s) >= 16 else None)


def agenda_doc(m):
    docs = m.get("MeetingDocumentLink") or []
    for d in docs:
        if str(d.get("Type", "")).lower() == "agenda" and d.get("Url"):
            return d
    for d in docs:
        t = f"{d.get('Type', '')} {d.get('Title', '')}".lower()
        if "agenda" in t and "addendum" not in t and d.get("Url"):
            return d
    return None


def listings(meetings, base, categories):
    out = []
    for m in meetings:
        if not wanted(m, categories) or is_canceled(m):
            continue
        d = agenda_doc(m)
        if not d:
            continue
        day, _ = when(m)
        out.append({"id": f"es{m['ID']}", "board": board(m), "meeting_date": day,
                    "title": f"{board(m)} {day}", "url": base + d["Url"],
                    "alt_url": f"{base}/Meeting.aspx?Id={m['ID']}&Agenda=Agenda&lang=English"})
    return out


def upcoming(meetings, base, categories, today, horizon_days=120):
    end = (today + timedelta(days=horizon_days)).isoformat()
    out = []
    for m in meetings:
        if not wanted(m, categories):
            continue
        day, t = when(m)
        if today.isoformat() <= day <= end:
            out.append({"date": day, "time": t, "title": board(m), "category": board(m),
                        "url": f"{base}/Meeting.aspx?Id={m['ID']}&lang=English", "canceled": is_canceled(m)})
    return sorted(out, key=lambda x: (x["date"], x["time"] or ""))
