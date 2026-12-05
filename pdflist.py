"""Towns that post agenda PDFs on one web page with the meeting date in the file name
(e.g. ORC_9.21.26_Agenda.pdf, ORC_April_21_2025_Agenda.pdf). Names with no resolvable year are skipped."""
import html
import re
import urllib.parse
from datetime import date

MONTHS = {m: i for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}
HREF_RE = re.compile(r'href="([^"]+?\.pdf)"', re.I)
NUM_RE = re.compile(r"(?<!\d)(\d{1,2})\.(\d{1,2})\.(\d{2}|\d{4})(?!\d)")
WORD_RE = re.compile(r"(?i)(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*[_ \-]*(\d{1,2})(?:st|nd|rd|th)?[_ ,\-]+(20\d{2})")


def name_date(name):
    m = NUM_RE.search(name)
    if m:
        y = int(m.group(3))
        parts = (y + 2000 if y < 100 else y, int(m.group(1)), int(m.group(2)))
    else:
        m = WORD_RE.search(name)
        if not m:
            return None
        parts = (int(m.group(3)), MONTHS[m.group(1).lower()], int(m.group(2)))
    try:
        return date(*parts).isoformat()
    except ValueError:
        return None


def listings(page, base, board="Board of Commissioners"):
    out, seen = [], set()
    for href in HREF_RE.findall(page):
        name = urllib.parse.unquote(html.unescape(href)).rsplit("/", 1)[-1]
        if "agenda" not in name.lower() or "minutes" in name.lower():
            continue
        d = name_date(name)
        url = urllib.parse.urljoin(base + "/", html.unescape(href))
        if not d or url in seen:
            continue
        seen.add(url)
        b = f"{board} Special Meeting" if "special" in name.lower() else board
        out.append({"id": "pl" + re.sub(r"\W+", "", name.lower())[:40], "board": b, "meeting_date": d,
                    "title": f"{b} {d}", "url": url})
    return out


def upcoming(items, today):
    return sorted(({"date": a["meeting_date"], "time": None, "title": a["board"], "board": a["board"],
                    "url": a["url"], "canceled": False} for a in items if a["meeting_date"] >= today.isoformat()),
                  key=lambda m: m["date"])
