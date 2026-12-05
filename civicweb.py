"""CivicWeb portal (iCompass / Diligent, <town>.civicweb.net/Portal).
MeetingTypeList.aspx lists recent meetings per board; each MeetingInformation page links the agenda PDF."""
import html
import re
from datetime import date, timedelta

MONTHS = {m: i for i, m in enumerate(["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"], 1)}
LINK_RE = re.compile(r'(?is)<a[^>]+href="([^"]*MeetingInformation\.aspx\?Id=(\d+))"[^>]*>(.*?)</a>')
TITLE_RE = re.compile(r"^(.*?)\s+-\s+(?:[A-Z][a-z]+, )?(\d{1,2}) ([A-Z][a-z]{2}) (\d{4})(?:\s+-\s+.*)?$")
DOC_RE = re.compile(r'href="(/document/\d+/[^"]+?\.pdf[^"]*)"', re.I)


def listings(page, base):
    out, seen = [], set()
    for href, mid, label in LINK_RE.findall(page):
        text = html.unescape(re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", label))).strip()
        m = TITLE_RE.match(text)
        if not m or mid in seen or m.group(3) not in MONTHS:
            continue
        seen.add(mid)
        d = date(int(m.group(4)), MONTHS[m.group(3)], int(m.group(2))).isoformat()
        out.append({"id": f"cw{mid}", "board": m.group(1).strip(), "meeting_date": d, "title": text,
                    "url": f"{base}/Portal/MeetingInformation.aspx?Id={mid}"})
    return out


def agenda_link(page, base):
    """First non-minutes PDF on a meeting page."""
    for href in DOC_RE.findall(page):
        if "minutes" not in href.lower():
            return base + html.unescape(href)
    return None


def attach_files(items, fetch, base, today, before=60, after=45):
    """Look up each recent meeting's agenda PDF; leaves url as the meeting page if none is posted."""
    lo, hi = (today - timedelta(days=before)).isoformat(), (today + timedelta(days=after)).isoformat()
    for a in items:
        if lo <= a["meeting_date"] <= hi:
            try:
                link = agenda_link(fetch(a["url"]).decode("utf-8", "replace"), base)
            except Exception:
                link = None
            if link:
                a["file_url"] = link
    return items


def upcoming(items, today):
    return sorted(({"date": a["meeting_date"], "time": None, "title": a["board"], "board": a["board"],
                    "url": a["url"], "canceled": False} for a in items if a["meeting_date"] >= today.isoformat()),
                  key=lambda m: m["date"])
