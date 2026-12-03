"""IQM2 / Granicus meeting portal (used by Cary): the meeting calendar page lists every meeting
with its board, status and agenda links. No JSON API, so we read the calendar HTML.

Calendar.aspx?From=m/d/yyyy&To=m/d/yyyy  ->  one  <div class="Row MeetingRow"> per meeting:
  title="TUESDAY, DECEMBER 1, 2026 6:00 PM&#13;&#13;Board:&#09;<board>&#13;Type:&#09;<type>&#13;Status:&#09;<status>..."
  <a href="/Citizens/Detail_Meeting.aspx?ID=6087">  and  <a href='FileOpen.aspx?Type=14&ID=2901...'>Agenda</a>
"""
import html
import re
import urllib.request
from datetime import datetime, timedelta

ROW_SPLIT = re.compile(r'<div class="Row MeetingRow')
TITLE_RE = re.compile(r'title="([^"]*Board:[^"]*)"')
ID_RE = re.compile(r"Detail_Meeting\.aspx\?ID=(\d+)")
AGENDA_RE = re.compile(r"""<a href='(File(?:Open|View)\.aspx\?Type=14&(?:amp;)?ID=(\d+))[^']*'[^>]*>\s*Agenda\s*</a>""")
UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"


def fetch_calendar(base, since, until, fetch_fn=None):
    url = f"{base}/Citizens/Calendar.aspx?From={since.month}/{since.day}/{since.year}&To={until.month}/{until.day}/{until.year}"
    if fetch_fn:
        return fetch_fn(url)
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=90) as r:
        return r.read().decode("utf-8", "replace")


def parse_calendar(page):
    out = []
    for chunk in ROW_SPLIT.split(page)[1:]:
        t = TITLE_RE.search(chunk)
        mid = ID_RE.search(chunk)
        if not t or not mid:
            continue
        info = html.unescape(t.group(1)).replace("\t", " ")
        lines = [ln.strip() for ln in re.split(r"[\r\n]+", info) if ln.strip()]
        when = datetime.strptime(re.sub(r"^[A-Za-z]+,\s*", "", lines[0]), "%B %d, %Y %I:%M %p")
        def field(name):
            for ln in lines:
                if ln.startswith(name + ":"):
                    return ln.split(":", 1)[1].strip()
            return ""
        ag = AGENDA_RE.search(chunk)
        out.append({"id": mid.group(1), "date": when.date().isoformat(), "time": when.strftime("%H:%M"),
                    "board": field("Board"), "type": field("Type"), "status": field("Status"),
                    "canceled": "cancel" in field("Status").lower() or "MeetingCancelled" in chunk[:800],
                    "agenda_id": ag.group(2) if ag else None})
    return out


def wanted(m, boards):
    b = m["board"].lower()
    return any(x.lower() in b for x in boards)


def listings(meetings, base, boards):
    out = []
    for m in meetings:
        if not wanted(m, boards) or m["canceled"] or not m["agenda_id"]:
            continue
        out.append({"id": f"iq{m['id']}", "board": m["board"], "meeting_date": m["date"],
                    "title": f"{m['board']} {m['date']}",
                    "url": f"{base}/Citizens/Detail_Meeting.aspx?ID={m['id']}",
                    "file_url": f"{base}/Citizens/FileOpen.aspx?Type=14&ID={m['agenda_id']}",
                    "alt_url": f"{base}/Citizens/Detail_Meeting.aspx?ID={m['id']}"})
    return out


def upcoming(meetings, base, boards, today, horizon_days=120):
    end = (today + timedelta(days=horizon_days)).isoformat()
    return sorted(
        ({"date": m["date"], "time": m["time"], "title": m["board"], "category": m["board"],
          "url": f"{base}/Citizens/Detail_Meeting.aspx?ID={m['id']}", "canceled": m["canceled"]}
         for m in meetings if wanted(m, boards) and today.isoformat() <= m["date"] <= end),
        key=lambda x: (x["date"], x["time"]))
