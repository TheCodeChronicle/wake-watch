"""BoardBook Premier public view (meetings.boardbook.org/Public/Organization/<id>).
The organization page lists meetings (date, title, 'Agenda' link); each agenda page is plain HTML."""
import html
import re
from datetime import date

MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"]
DATE_RE = r"(?:%s) \d{1,2}, \d{4}" % "|".join(MONTHS)
MEETING_RE = re.compile(rf"({DATE_RE})(?: at (\d{{1,2}}:\d{{2}} [AP]M))?\s*-?\s*(.*?)\s+Meeting Type:")
LINK_RE = re.compile(r'href="(/Public/Agenda/(\d+)\?meeting=(\d+))"')


def parse_date(s):
    m = re.match(r"(\w+) (\d{1,2}), (\d{4})", s)
    return date(int(m.group(3)), MONTHS.index(m.group(1)) + 1, int(m.group(2))).isoformat()


def clean_title(t, d):
    t = re.sub(rf"\s*{re.escape(d)}\s*$", "", t.strip())
    t = re.sub(r"^Call to Order\s*-\s*", "", t)
    t = re.sub(r"\s+Meeting$", "", t)
    return t.strip() or "Town Council"


def hhmm(t):
    if not t:
        return None
    h, rest = t.split(":")
    h = int(h) % 12 + (12 if rest.endswith("PM") else 0)
    return f"{h:02d}:{rest[:2]}"


def listings(page, base="https://meetings.boardbook.org", prefix=""):
    """Meetings on the organization page, paired with their agenda links in page order."""
    links = LINK_RE.findall(page)
    text = html.unescape(re.sub(r"\s+", " ", re.sub(r"(?s)<[^>]+>", " ", page)))
    out = []
    for (href, org, mid), m in zip(links, MEETING_RE.finditer(text)):
        d = parse_date(m.group(1))
        board = clean_title(m.group(3), m.group(1))
        canceled = bool(re.search(r"(?i)cancel", board))
        board = re.sub(r"(?i)\s*cancel+ed\s*", " ", board).strip()
        if prefix and not re.search(r"(?i)board|council|commission|committee", board):
            board = f"{prefix} {board}"
        out.append({"id": f"bb{mid}", "board": board, "meeting_date": d, "time": hhmm(m.group(2)), "canceled": canceled, "title": f"{board} {d}",
                    "url": base + html.unescape(href)})
    return out


def upcoming(items, today):
    return sorted(({"date": a["meeting_date"], "time": a.get("time"), "title": a["board"], "board": a["board"],
                    "url": a["url"], "canceled": a.get("canceled", False)} for a in items if a["meeting_date"] >= today.isoformat()),
                  key=lambda m: m["date"])
