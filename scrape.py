#!/usr/bin/env python3
"""Watch a CivicPlus Agenda Center for new agendas, pull development cases
(rezonings, site plans, special use permits) out of the PDFs, and build a
static "what's coming" page.

Standard library only; PDF text comes from the `pdftotext` command (poppler).

Usage:
    python3 scrape.py            # fetch, diff, write data/ and docs/
"""
import html
import json
import re
import subprocess
import sys
import tempfile
import urllib.request
from datetime import date, datetime, timedelta
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin
from zoneinfo import ZoneInfo

import devmap
from render import canon_board, render_page

HERE = Path(__file__).parent
CONFIG = HERE / "config.json"
STATE = HERE / "data" / "state.json"
PROJECTS = HERE / "data" / "projects.json"
PAGE = HERE / "docs" / "index.html"

UA = "wake-watch/0.1 (resident tool; contact: see repo)"
MAX_PDFS_PER_RUN = 80
NEW_BADGE_DAYS = 7

# ---------------------------------------------------------------- parsing

# CivicPlus agenda links look like /AgendaCenter/ViewFile/Agenda/_12152025-1234
LINK_RE = re.compile(r"/AgendaCenter/ViewFile/(Agenda|Minutes)/_(\d{8})-(\d+)", re.I)

CASE_RE = re.compile(
    r"\b(REZ|SUP|SD|SP|SUB|PUD|CUP|VAR|ANX|TCA|MSP)[\s-]?(\d{4})\s?-\s?(\d{1,3})\b",
    re.I,
)
PIN_RE = re.compile(r"\b\d{10}\b")
# Agenda item markers at line start: "4.A:", "a.", "7."
ITEM_RE = re.compile(r"(?m)^\s*(?:\d{1,2}\.[A-Za-z]?|[A-Za-z]\.)[.:]?\s")
ADDR_RE = re.compile(
    r"\b\d{2,5}\s+(?:[NSEW]\.?\s+)?[A-Z][A-Za-z0-9.'-]*(?:\s+[A-Z][A-Za-z0-9.'-]*){0,3}"
    r"\s+(?:Road|Rd|Street|St|Drive|Dr|Avenue|Ave|Lane|Ln|Boulevard|Blvd|Parkway|"
    r"Pkwy|Way|Court|Ct|Circle|Cir|Trail|Highway|Hwy)\b\.?"
)
ACRES_RE = re.compile(r"(\d+(?:\.\d+)?)\s*(?:\+/-\s*)?acres?\b", re.I)


class AgendaParser(HTMLParser):
    """Collect agenda links plus the nearest preceding heading (the board)."""

    def __init__(self):
        super().__init__()
        self.heading = ""
        self._in_heading = False
        self._heading_buf = []
        self._href = None
        self._link_buf = []
        self.links = []

    def handle_starttag(self, tag, attrs):
        if tag in ("h2", "h3"):
            self._in_heading, self._heading_buf = True, []
        elif tag == "a":
            href = dict(attrs).get("href") or ""
            if LINK_RE.search(href):
                self._href, self._link_buf = href, []

    def handle_endtag(self, tag):
        if tag in ("h2", "h3") and self._in_heading:
            self._in_heading = False
            text = " ".join("".join(self._heading_buf).split())
            # Date lines ("Nov 17, 2026 — Posted ...") are also headings; skip them.
            if text and not re.search(r"\b(19|20)\d\d\b|Posted", text):
                self.heading = text
        elif tag == "a" and self._href:
            m = LINK_RE.search(self._href)
            self.links.append(
                {
                    "kind": m.group(1).title(),
                    "date_raw": m.group(2),
                    "id": m.group(3),
                    "href": self._href,
                    "text": " ".join("".join(self._link_buf).split()),
                    "board": self.heading,
                }
            )
            self._href = None

    def handle_data(self, data):
        if self._in_heading:
            self._heading_buf.append(data)
        if self._href:
            self._link_buf.append(data)


def parse_listing(page_html, base_url):
    """Return a list of agenda dicts found on a listing page."""
    p = AgendaParser()
    p.feed(page_html)
    out, seen = [], set()
    for l in p.links:
        if l["kind"] != "Agenda" or l["id"] in seen:
            continue
        try:
            meeting = datetime.strptime(l["date_raw"], "%m%d%Y").date()
        except ValueError:
            continue
        seen.add(l["id"])
        # Drop any ?html=true so we get the PDF.
        url = urljoin(base_url, l["href"].split("?")[0])
        out.append(
            {
                "id": l["id"],
                "board": l["board"],
                "meeting_date": meeting.isoformat(),
                "title": l["text"],
                "url": url,
            }
        )
    return out


def norm(text):
    return re.sub(r"[‐-―−]", "-", text)


def extract_items(text):
    """Find case numbers in agenda text, with address/acreage when nearby."""
    text = norm(text)
    items = {}
    matches = list(CASE_RE.finditer(text))
    starts = [m.end() for m in ITEM_RE.finditer(text)]  # where agenda items begin
    prev_end = 0
    for n, m in enumerate(matches):
        case = f"{m.group(1).upper()} {m.group(2)}-{int(m.group(3)):02d}"
        # Fuquay-Varina writes "<type> - <applicant> - <address> - <PINs> - REZ-2026-10",
        # so the details sit BEFORE the case number. Older formats put them after.
        # Bound both sides by the item markers and neighbouring case numbers so a
        # case never borrows another item's address.
        lo = max([s for s in starts if s <= m.start()] + [prev_end, m.start() - 400])
        nxt = [s for s in starts if s > m.end()]
        hi = min(
            nxt[0] - 4 if nxt else len(text),
            matches[n + 1].start() if n + 1 < len(matches) else len(text),
            m.end() + 200,
        )
        before = " ".join(text[lo : m.start()].split())
        after = " ".join(text[m.end() : max(hi, m.end())].split())
        prev_end = m.end()

        ctx = f"{before} {m.group(0)} {after}".strip()
        item = items.setdefault(
            case,
            {"case": case, "address": None, "acres": None, "pins": [], "context": ctx[:300]},
        )
        for part in (before, after):
            if item["address"] is None and (a := ADDR_RE.search(part)):
                item["address"] = a.group(0).rstrip(".")
                item["context"] = ctx[:300]
            if item["acres"] is None and (ac := ACRES_RE.search(part)):
                item["acres"] = ac.group(1)
            for pin in PIN_RE.findall(part):
                if pin not in item["pins"]:
                    item["pins"].append(pin)
    return sorted(items.values(), key=lambda i: i["case"])


# ---------------------------------------------------------------- calendar

LOCAL_TZ = ZoneInfo("America/New_York")


def _ics_unescape(v):
    return v.replace("\\n", " ").replace("\\,", ",").replace("\\;", ";").replace("\\\\", "\\")


def parse_ics(text):
    """Minimal iCalendar reader: returns [{date, time, title, location, url}]."""
    text = re.sub(r"\r?\n[ \t]", "", text)  # unfold wrapped lines
    events = []
    for block in re.findall(r"BEGIN:VEVENT(.*?)END:VEVENT", text, re.S):
        props = {}
        for line in block.strip().splitlines():
            if ":" in line:
                key, val = line.split(":", 1)
                props.setdefault(key.split(";")[0].upper(), (key, val.strip()))
        if "DTSTART" not in props or "SUMMARY" not in props:
            continue
        key, val = props["DTSTART"]
        m = re.match(r"(\d{4})(\d{2})(\d{2})(?:T(\d{2})(\d{2})(?:\d{2})?)?(Z?)", val)
        if not m:
            continue
        y, mo, d, hh, mm, z = m.groups()
        when = None
        if hh is not None:
            dt = datetime(int(y), int(mo), int(d), int(hh), int(mm))
            if z:  # UTC -> Eastern
                dt = dt.replace(tzinfo=ZoneInfo("UTC")).astimezone(LOCAL_TZ)
            when = dt
        day = when.date() if when else date(int(y), int(mo), int(d))
        events.append({
            "date": day.isoformat(),
            "time": when.strftime("%H:%M") if when else None,
            "title": _ics_unescape(props["SUMMARY"][1]),
            "location": _ics_unescape(props.get("LOCATION", ("", ""))[1]),
            "url": props.get("URL", ("", ""))[1] or None,
        })
    return events


EVENT_LINK_RE = re.compile(
    r'<a[^>]+href="([^"]*Calendar\.aspx\?EID=(\d+)&(?:amp;)?month=(\d+)&(?:amp;)?year=(\d+)'
    r'&(?:amp;)?day=(\d+)[^"]*)"[^>]*>(.*?)</a>', re.S | re.I)


def parse_calendar_html(body, base_url):
    """Fallback: read event links out of a CivicPlus month-view page (no times)."""
    events, seen = [], set()
    for href, eid, mo, y, d, inner in EVENT_LINK_RE.findall(body):
        title = " ".join(re.sub(r"<[^>]+>", " ", inner).split())
        key = (eid, mo, y, d)
        if not title or key in seen:
            continue
        seen.add(key)
        events.append({"date": f"{int(y):04d}-{int(mo):02d}-{int(d):02d}", "time": None,
                       "title": html.unescape(title), "location": "",
                       "url": urljoin(base_url, html.unescape(href))})
    return events


def collect_meetings(cfg, today, fetch_fn=None):
    """Upcoming Town Board / Planning Board / Board of Adjustment meetings."""
    fetch_fn = fetch_fn or fetch
    found = {}
    for path in cfg.get("calendar_urls", []):
        url = urljoin(cfg["base"], path)
        try:
            body = fetch_fn(url).decode("utf-8", "replace")
        except Exception as e:
            print(f"! calendar failed {url}: {e}", file=sys.stderr)
            continue
        events = parse_ics(body) if "BEGIN:VCALENDAR" in body else parse_calendar_html(body, url)
        n = 0
        for e in events:
            board = canon_board(e["title"])
            if board and e["date"] >= today.isoformat():
                found.setdefault((e["date"], board, e["time"]), {**e, "board": board})
                n += 1
        print(f"{url}: {len(events)} events, {n} upcoming board meetings")
    return sorted(found.values(), key=lambda m: (m["date"], m["board"], m["time"] or ""))


# ---------------------------------------------------------------- network


def fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read()


def pdf_text(pdf_bytes):
    with tempfile.TemporaryDirectory() as d:
        f = Path(d) / "a.pdf"
        f.write_bytes(pdf_bytes)
        res = subprocess.run(
            ["pdftotext", "-layout", str(f), "-"],
            capture_output=True,
            text=True,
            timeout=120,
        )
    return res.stdout if res.returncode == 0 else ""


# ---------------------------------------------------------------- state


def load_state():
    if STATE.exists():
        return json.loads(STATE.read_text())
    return {"baseline": True, "agendas": {}}


def board_wanted(board, wanted):
    if not wanted or not board:
        return True
    return any(w.lower() in board.lower() for w in wanted)


def update(state, listings, today, fetch_fn=fetch, text_fn=pdf_text):
    """Add unseen agendas to state. Returns the list of newly added ones."""
    first_run = not state["agendas"]
    new = []
    for a in listings:
        if a["id"] in state["agendas"]:
            continue
        if len(new) >= MAX_PDFS_PER_RUN:
            break
        try:
            text = text_fn(fetch_fn(a["url"]))
        except Exception as e:  # keep going; retry next run
            print(f"  ! could not read {a['url']}: {e}", file=sys.stderr)
            continue
        a = dict(a)
        a["items"] = extract_items(text)
        a["first_seen"] = today.isoformat()
        a["baseline"] = first_run  # initial import never shows a "new" badge
        state["agendas"][a["id"]] = a
        new.append(a)
    return new


# ---------------------------------------------------------------- output


def main():
    cfg = json.loads(CONFIG.read_text())
    today = date.today()
    state = load_state()

    listings = []
    for path in cfg["listing_urls"]:
        url = urljoin(cfg["base"], path)
        try:
            found = parse_listing(fetch(url).decode("utf-8", "replace"), url)
        except Exception as e:
            print(f"! listing failed {url}: {e}", file=sys.stderr)
            continue
        print(f"{url}: {len(found)} agendas")
        from collections import Counter
        print("  boards seen:", dict(Counter(a["board"] for a in found)))
        print("  sample titles:", [a["title"][:60] for a in found[:3]])
        listings += [a for a in found if board_wanted(a["board"] or a["title"], cfg.get("boards"))]

    new = update(state, listings, today)
    state["baseline"] = False

    meetings = collect_meetings(cfg, today)
    if meetings:
        state["meetings"] = meetings
    else:  # calendar unreachable: keep what we had, minus meetings now in the past
        state["meetings"] = [m for m in state.get("meetings", []) if m["date"] >= today.isoformat()]
    for m in state["meetings"]:
        print(f"  upcoming: {m['date']} {m['time'] or ''} {m['board']}")

    # The town's own development map: businesses and projects with their status.
    prev = json.loads(PROJECTS.read_text()) if PROJECTS.exists() else {}
    try:
        current = devmap.fetch_projects()
        merged, events = devmap.merge(prev, current, today)
        types, statuses = devmap.summarize(current)
        print(f"development map: {len(current)} projects; types={dict(types)}; statuses={dict(statuses)}")
        for e in events:
            print(f"  change: {e}")
    except Exception as e:
        print(f"! development map failed: {e}", file=sys.stderr)
        merged = prev
    state["projects"] = merged
    PROJECTS.parent.mkdir(exist_ok=True)
    PROJECTS.write_text(json.dumps(merged, indent=2, sort_keys=True))

    STATE.parent.mkdir(exist_ok=True)
    PAGE.parent.mkdir(exist_ok=True)
    STATE.write_text(json.dumps({k: v for k, v in state.items() if k != "projects"}, indent=2, sort_keys=True))
    PAGE.write_text(render_page(state, today))

    print(f"{len(new)} new agenda(s)")
    for a in new:
        print(f"  {a['meeting_date']} {a['board']}: {len(a['items'])} case(s)")
        for i in a["items"]:
            print(f"    {i['case']} {i['address'] or ''} {i['acres'] or ''}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
