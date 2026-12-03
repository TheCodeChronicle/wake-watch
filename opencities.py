"""Granicus OpenCities town websites (used by Morrisville).

* Council agenda packets are listed on one page as links like
  <a href="/files/assets/town/v/1/admin/agendas/20260811a-packet-1.pdf">Agenda Packet - August 11, 2026</a>
* The council's events page shows "Next date: Tuesday, December 08, 2026 | 06:00 PM to 10:00 PM".
"""
import html
import re
from datetime import datetime, timedelta
from urllib.parse import urljoin

PACKET_RE = re.compile(
    r"""<a[^>]+href="([^"]+\.pdf)"[^>]*>(?:<i[^>]*></i>)?\s*Agenda Packet\s*-\s*([A-Za-z]+ \d{1,2}, \d{4})""", re.I)
NEXT_RE = re.compile(r"Next date:(?:&nbsp;|\s)*([A-Za-z]+, [A-Za-z]+ \d{1,2}, \d{4})\s*\|\s*(\d{1,2}:\d{2} [AP]M)", re.I)


def packets(page, base, board, since_iso=None):
    out, seen = [], set()
    for href, label in PACKET_RE.findall(page):
        try:
            d = datetime.strptime(label.strip(), "%B %d, %Y").date().isoformat()
        except ValueError:
            continue
        url = urljoin(base, html.unescape(href))
        if url in seen or (since_iso and d < since_iso):
            continue
        seen.add(url)
        out.append({"id": "oc" + url.rsplit("/", 1)[-1].rsplit(".", 1)[0], "board": board, "meeting_date": d,
                    "title": f"{board} {d}", "url": url})
    return out


def next_meeting(page, board, url):
    m = NEXT_RE.search(html.unescape(page))
    if not m:
        return []
    when = datetime.strptime(f"{m.group(1)} {m.group(2)}", "%A, %B %d, %Y %I:%M %p")
    return [{"date": when.date().isoformat(), "time": when.strftime("%H:%M"), "title": board, "board": board,
             "url": url, "canceled": False}]
