"""CivicPlus Agenda Center RSS feed (/RSSFeed.aspx?ModID=65&CID=All-0), for sites whose HTML pages are blocked.
Item titles look like '12/10/2026 Durham City Council Work Session' or 'Board Meeting Agenda - November 4, 2026';
the link ends in PreviousVersions/<agenda id>, which gives the PDF at /AgendaCenter/ViewFile/Agenda/_MMDDYYYY-<id>."""
import html
import re
from datetime import date

MONTHS = ["january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november", "december"]
ITEM_RE = re.compile(r"(?is)<item>(.*?)</item>")
SLASH_RE = re.compile(r"^\s*(\d{1,2})/(\d{1,2})/(\d{4})\s+(.*)$")
WORD_RE = re.compile(r"(?i)^(.*?)\s*[-–]\s*(%s) (\d{1,2}), (\d{4})\s*$" % "|".join(MONTHS))


def tag(block, name):
    m = re.search(rf"(?is)<{name}>(.*?)</{name}>", block)
    return html.unescape(re.sub(r"(?s)^<!\[CDATA\[(.*?)\]\]>$", r"\1", m.group(1).strip())) if m else None


def listings(feed, base, keywords=None):
    out, seen = [], set()
    for block in ITEM_RE.findall(feed):
        title, link = tag(block, "title") or "", tag(block, "link") or ""
        mid = re.search(r"PreviousVersions/(\d+)", link)
        if not mid or mid.group(1) in seen or re.search(r"(?i)minutes|summary", title):
            continue
        m = SLASH_RE.match(title)
        if m:
            d, board = date(int(m.group(3)), int(m.group(1)), int(m.group(2))), m.group(4)
        else:
            m = WORD_RE.match(title)
            if not m:
                continue
            d, board = date(int(m.group(4)), MONTHS.index(m.group(2).lower()) + 1, int(m.group(3))), m.group(1)
        board = board.strip(" ,;")
        board = re.sub(r"(?i)\s*(?:regular\s+)?(?:meeting\s+)?agenda\s*$", "", board).strip() or board
        if keywords and not any(k in board.lower() for k in keywords):
            continue
        seen.add(mid.group(1))
        out.append({"id": f"rss{mid.group(1)}", "board": board, "meeting_date": d.isoformat(), "title": f"{board} {d.isoformat()}",
                    "url": f"{base}/AgendaCenter/ViewFile/Agenda/_{d.strftime('%m%d%Y')}-{mid.group(1)}"})
    return out


def upcoming(items, today):
    return sorted(({"date": a["meeting_date"], "time": None, "title": a["board"], "board": a["board"],
                    "url": a["url"], "canceled": False} for a in items if a["meeting_date"] >= today.isoformat()),
                  key=lambda m: m["date"])
