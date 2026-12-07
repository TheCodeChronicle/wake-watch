#!/usr/bin/env python3
"""Watch a town's agendas, meeting calendar and development map; pull development
cases (rezonings, site plans, special use permits) out of agenda PDFs; build a
static "what's coming" page per town plus a landing page.

Standard library only; PDF text comes from the `pdftotext` command (poppler).
Each town is a JSON file in towns/ choosing its adapters (CivicPlus Agenda Center
or CivicClerk for agendas, iCalendar or CivicClerk for meetings, an ArcGIS map).

Usage:
    python3 scrape.py                  # every town in towns/
    python3 scrape.py holly-springs    # one town
"""
import html
import json
import re
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from datetime import date, datetime, timedelta
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin
from zoneinfo import ZoneInfo

import apexmap
import civicclerk
import escribe
import garnermap
import devmap
import hollymap
import wakeforest
import wendellmap
import knightdalemap
import zebulonmap
import rolesvillemap
import carrboromap
import chapelhillmap
import claytonmap
import boardbook
import civicweb
import pdflist
import municode
import civicplusrss
import legistar
import durhammap
import opencities
import raleighmap
import iqm2
import carymap
import render
from render import canon_board, render_index, render_page

HERE = Path(__file__).parent
TOWNS = HERE / "towns"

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
# Holly Springs: project numbers like 25-REZ-08, 05-DP-05-A07; annexations like A25-06
HS_CASE_RE = re.compile(
    r"\b\d{2}-(?:REZ|SUP|DP|DO|MAS|SP|SD|VAR|CZ|MPA|UDO|DEV|CU|TC)-\d{2,3}(?:-A\d{1,2})?\b", re.I)
HS_ANNEX_RE = re.compile(r"\bA\d{2}-\d{2}\b")
# Garner: CZ-25-03, CZ-MP-25-01, SUP-25-02, SP-25-12 ...
GARNER_CASE_RE = re.compile(r"\b(?:CZ(?:-MP)?|SUP|REZ|RZ|SD|SP|SUB|VAR|ANX|AN|TA|MP|ZMA)-\d{2}-\d{2,3}\b", re.I)
# Raleigh: Z-41-2026, TCZ-38-2026, AX-1-2024
ROLESVILLE_CASE_RE = re.compile(r"\b(?:MA|ANX|SUP|SP|PR|CD|FP)\s?\d{2}-\d{2}\b")
BENSON_CASE_RE = re.compile(r"\b(?:SUP|RZ|SUB|ZMA|CUP|CZ)[\s-]20\d{2}-\d{2}\b")
CLAYTON_CASE_RE = re.compile(r"\b20\d{2}-\d{1,3}-[A-Z]{2,5}\b")
RALEIGH_CASE_RE = re.compile(r"\b(?:TCZ|Z|AX)-\d{1,3}-\d{4}\b")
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


IGNORE_CASES = None  # per-town regex of case-like labels that are not real cases (set by run_town)


TITLE_ITEM_RE = re.compile(r"(?m)^\s*(?:\d{1,2}[.)]|[A-Za-z][.)]|[•\-–])\s+")
TITLE_ITEMS = False  # per-town: also list development items identified by title (set by run_town)
TITLE_KINDS = [  # (regex on the item title, case prefix)
    (re.compile(r"(?i)\b(?:conditional\s+(?:zoning|rezoning|district)|re-?zoning|zoning\s+map\s+amendment|map\s+amendment|zoning\s+atlas)"), "REZ"),
    (re.compile(r"(?i)\bannex"), "ANX"),
    (re.compile(r"(?i)\bspecial\s+use\s+permit"), "SUP"),
    (re.compile(r"(?i)\bconditional\s+use"), "CUP"),
    (re.compile(r"(?i)\b(?:text\s+amendment|land\s+use\s+management\s+ordinance|unified\s+development\s+ordinance)"), "TCA"),
    (re.compile(r"(?i)\b(?:subdivision|preliminary\s+plat|final\s+plat)"), "SUB"),
    (re.compile(r"(?i)\b(?:site\s+plan|concept\s+plan|development\s+plan|master\s+plan|major\s+modification|planned\s+development|final\s+plans?)"), "SP"),
    (re.compile(r"(?i)\bvariance"), "VAR"),
]
TITLE_SKIP = re.compile(r"(?i)^(?:call to order|adjourn|approval of (?:the )?(?:agenda|minutes)|minutes|consent|public comment|announcements|closed session)")


def title_items(text):
    """Development items named only by their agenda title (towns that publish no case numbers).
    The case id is a prefix plus the cleaned title, so the same item matches across meetings."""
    text = norm(text)
    marks = list(TITLE_ITEM_RE.finditer(text))
    out = {}
    for n, m in enumerate(marks):
        end = marks[n + 1].start() if n + 1 < len(marks) else len(text)
        body = " ".join(text[m.end():min(end, m.end() + 420)].split())
        title = re.split(r"(?i)\s(?:recommendation|attachments?|background|staff report|presenter|action requested)\b", body)[0].strip(" -:.")
        if len(title) < 12 or TITLE_SKIP.match(title):
            continue
        for rx, prefix in TITLE_KINDS:
            if rx.search(title):
                short = re.sub(r"\s+", " ", title)[:90].rstrip(" ,;-:")
                case = f"{prefix} {short}"
                if case not in out:
                    a = ADDR_RE.search(body)
                    ac = ACRES_RE.search(body)
                    out[case] = {"case": case, "address": a.group(0).rstrip(".") if a else None,
                                 "acres": ac.group(1) if ac else None, "pins": [], "context": title[:300]}
                break
    return list(out.values())


def extract_items(text):
    """Find case numbers in agenda text, with address/acreage when nearby."""
    text = norm(text)
    items = {}
    found = []
    for m in CASE_RE.finditer(text):
        found.append((m, f"{m.group(1).upper()} {m.group(2)}-{int(m.group(3)):02d}"))
    for rx in (HS_CASE_RE, HS_ANNEX_RE, GARNER_CASE_RE, RALEIGH_CASE_RE, CLAYTON_CASE_RE):
        found += [(m, m.group(0).upper()) for m in rx.finditer(text)]
    found += [(m, re.sub(r"^([A-Z]+)\s?", r"\1 ", m.group(0))) for m in ROLESVILLE_CASE_RE.finditer(text)]
    found += [(m, re.sub(r"^([A-Z]+)[\s-]", r"\1 ", m.group(0))) for m in BENSON_CASE_RE.finditer(text)]
    if IGNORE_CASES:
        found = [(m, c) for m, c in found if not IGNORE_CASES.search(c)]
    found.sort(key=lambda mc: mc[0].start())
    matches = [m for m, _ in found]
    starts = [m.end() for m in ITEM_RE.finditer(text)]  # where agenda items begin
    prev_end = 0
    for n, (m, case) in enumerate(found):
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
    if TITLE_ITEMS:
        for t in title_items(text):
            if not any(t["case"] == k or (k in t["context"]) for k in items):
                items.setdefault(t["case"], t)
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
                found.setdefault((e["date"], board, e["time"]),
                                 {**e, "board": board, "canceled": bool(re.search(r"cancel", e["title"], re.I))})
                n += 1
        print(f"{url}: {len(events)} events, {n} upcoming board meetings")
    return sorted(found.values(), key=lambda m: (m["date"], m["board"], m["time"] or ""))


# ---------------------------------------------------------------- network


COMPAT_UA = "Mozilla/5.0 (compatible; wake-watch-probe/0.1)"
BROWSER_UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
              "Chrome/124.0 Safari/537.36")


_SESSIONS = {}


def _session(root):
    """One cookie-keeping opener per portal, primed by loading its meeting list first."""
    if root not in _SESSIONS:
        import http.cookiejar
        op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
        try:
            op.open(urllib.request.Request(root + "/?MeetingviewId=1", headers={"User-Agent": BROWSER_UA}), timeout=60).read()
        except Exception as e:
            print(f"  ! could not open {root}: {e}", file=sys.stderr)
        _SESSIONS[root] = op
    return _SESSIONS[root]


def fetch(url):
    """GET a URL. eSCRIBE's file server refuses bots (403), so it gets a browser-style request
    with a session cookie, a Referer and a short pause between files."""
    if "granicus.com/AgendaViewer" in url:
        # the viewer redirects to an S3 host whose certificate doesn't match; ask S3 by path instead
        class _Stop(urllib.request.HTTPRedirectHandler):
            def redirect_request(self, *a, **k):
                return None
        try:
            with urllib.request.build_opener(_Stop).open(urllib.request.Request(url, headers={"User-Agent": BROWSER_UA}), timeout=60) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            loc = e.headers.get("Location") if e.code in (301, 302, 303, 307, 308) else None
            if not loc:
                raise
            loc = re.sub(r"^https?://([A-Za-z0-9_.\-]+?)\.s3\.amazonaws\.com/", r"https://s3.amazonaws.com/\1/", loc)
            with urllib.request.urlopen(urllib.request.Request(loc, headers={"User-Agent": BROWSER_UA}), timeout=90) as r:
                return r.read()
    if "iqm2.com" in url:
        req = urllib.request.Request(url, headers={"User-Agent": BROWSER_UA})
        with urllib.request.urlopen(req, timeout=90) as r:
            return r.read()
    if "escribemeetings.com" in url:
        root = "/".join(url.split("/")[:3])
        headers = {"User-Agent": BROWSER_UA, "Referer": root + "/?MeetingviewId=1",
                   "Accept": "application/pdf,text/html,*/*;q=0.8", "Accept-Language": "en-US,en;q=0.9"}
        time.sleep(1.0)
        with _session(root).open(urllib.request.Request(url, headers=headers), timeout=60) as r:
            return r.read()
    last = None
    # some town sites refuse unknown agents (403); try a "compatible" agent, then a full browser one
    for headers in ({"User-Agent": UA}, {"User-Agent": COMPAT_UA, "Accept": "*/*"},
                    {"User-Agent": BROWSER_UA, "Accept-Language": "en-US,en;q=0.9"}):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=60) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            if e.code != 403:
                raise
            last = e
    raise last


def pdf_text(pdf_bytes):
    if not pdf_bytes.lstrip()[:5] == b"%PDF-":  # some feeds hand back plain text or an HTML page
        text = pdf_bytes.decode("utf-8", "replace")
        if "<" in text[:2000] and re.search(r"<(html|body|div|p|table)\b", text, re.I):
            text = re.sub(r"(?is)<(script|style).*?</\1>", " ", text)
            text = re.sub(r"(?i)</(p|div|tr|li|h\d|table)>|<br\s*/?>", "\n", text)
            text = html.unescape(re.sub(r"<[^>]+>", " ", text))
        return text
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


def load_state(path):
    if path.exists():
        return json.loads(path.read_text())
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
        old = state["agendas"].get(a["id"])
        # an agenda read before with no cases gets one retry through its web page
        recheck = bool(old and not old.get("items") and ((a.get("alt_url") and not old.get("web_checked")) or (TITLE_ITEMS and not old.get("ti"))))
        if old and not recheck:
            continue
        if len(new) >= MAX_PDFS_PER_RUN:
            break
        text, err = None, None
        for u in (a.get("file_url") or a["url"], a.get("alt_url")):
            if not u:
                continue
            try:
                text = text_fn(fetch_fn(u))
                break
            except Exception as e:  # try the alternative, then retry next run
                err = f"{u}: {e}"
        if text is None:
            print(f"  ! could not read {err}", file=sys.stderr)
            continue
        a = dict(a)
        a["items"] = extract_items(text)
        if not a["items"] and a.get("alt_url"):
            # the PDF may be only a cover sheet: the web version of the agenda lists every item
            try:
                more = extract_items(text_fn(fetch_fn(a["alt_url"])))
                if more:
                    a["items"] = more
            except Exception as e:
                print(f"  ! could not read {a['alt_url']}: {e}", file=sys.stderr)
        a["first_seen"] = old["first_seen"] if old else today.isoformat()
        a["baseline"] = old["baseline"] if old else first_run  # initial import never shows a "new" badge
        a["web_checked"] = True
        a["ti"] = TITLE_ITEMS
        state["agendas"][a["id"]] = a
        new.append(a)
    return new


# ---------------------------------------------------------------- output


def load_town(slug):
    return json.loads((TOWNS / f"{slug}.json").read_text())


def civicplus_listings(town, fetch_fn=fetch):
    from collections import Counter
    ag, out = town["agendas"], []
    for path in ag["listing_urls"]:
        url = urljoin(town["base"], path)
        try:
            found = parse_listing(fetch_fn(url).decode("utf-8", "replace"), url)
        except Exception as e:
            print(f"! listing failed {url}: {e}", file=sys.stderr)
            continue
        print(f"{url}: {len(found)} agendas; boards: {dict(Counter(a['board'] for a in found))}")
        out += [a for a in found if board_wanted(a["board"] or a["title"], ag.get("boards"))]
    return out


def run_town(slug, today):
    town = load_town(slug)
    render.set_town(town["name"], town.get("display"))
    data_dir = HERE / "data" / slug
    state_path, proj_path = data_dir / "state.json", data_dir / "projects.json"
    page_path = HERE / "docs" / slug / "index.html"
    state = load_state(state_path)
    print(f"=== {town['name']} ===")

    # --- agendas (and, for CivicClerk, the meeting list too: one API call serves both)
    ag, events, listings = town["agendas"], None, []
    if ag["type"] == "civicplus":
        listings = civicplus_listings(town)
    elif ag["type"] == "civicclerk":
        try:
            events = civicclerk.fetch_events(
                ag["tenant"], today - timedelta(days=ag.get("lookback_days", 120)),
                today + timedelta(days=ag.get("lookahead_days", 120)))
            from collections import Counter
            print(f"civicclerk: {len(events)} events; categories: {dict(Counter(civicclerk.category(e) for e in events))}")
            listings = civicclerk.listings(events, ag["tenant"], ag["categories"])
            print(f"  {len(listings)} posted agendas")
        except Exception as e:
            print(f"! civicclerk failed: {e}", file=sys.stderr)
    elif ag["type"] == "escribe":
        try:
            events = escribe.fetch_meetings(
                ag["portal"], today - timedelta(days=ag.get("lookback_days", 120)),
                today + timedelta(days=ag.get("lookahead_days", 120)))
            from collections import Counter
            print(f"escribe: {len(events)} meetings; types: {dict(Counter(escribe.board(e) for e in events))}")
            listings = escribe.listings(events, ag["portal"], ag["categories"])
            print(f"  {len(listings)} posted agendas")
        except Exception as e:
            print(f"! escribe failed: {e}", file=sys.stderr)
    elif ag["type"] == "iqm2":
        try:
            events = iqm2.parse_calendar(iqm2.fetch_calendar(
                ag["portal"], today - timedelta(days=ag.get("lookback_days", 120)),
                today + timedelta(days=ag.get("lookahead_days", 120))))
            from collections import Counter
            print(f"iqm2: {len(events)} meetings; boards: {dict(Counter(e['board'] for e in events))}")
            listings = iqm2.listings(events, ag["portal"], ag["boards"])
            print(f"  {len(listings)} posted agendas")
        except Exception as e:
            print(f"! iqm2 failed: {e}", file=sys.stderr)
    elif ag["type"] == "wakeforest":
        try:
            page = fetch(ag["listing_url"]).decode("utf-8", "replace")
            listings = wakeforest.packets(page, ag["listing_url"], today,
                                          (today - timedelta(days=ag.get("lookback_days", 150))).isoformat())
            print(f"wakeforest: {len(listings)} agendas")
        except Exception as e:
            print(f"! wakeforest failed: {e}", file=sys.stderr)
    elif ag["type"] == "legistar":
        try:
            listings = legistar.listings(legistar.fetch_events(ag["client"], today, fetch), ag.get("keywords"))
            print(f"legistar: {len(listings)} meetings")
        except Exception as e:
            print(f"! legistar failed: {e}", file=sys.stderr)
    elif ag["type"] == "civicplus_rss":
        try:
            listings = civicplusrss.listings(fetch(ag["feed"]).decode("utf-8", "replace"), town["base"], ag.get("keywords"))
            print(f"civicplus rss: {len(listings)} agendas")
        except Exception as e:
            print(f"! civicplus rss failed: {e}", file=sys.stderr)
    elif ag["type"] == "municode":
        try:
            listings = municode.listings(fetch(ag["portal"] + "/").decode("utf-8", "replace"), ag["portal"])
            print(f"municode: {len(listings)} meetings, {sum(1 for a in listings if a.get('file_url'))} with agenda files")
        except Exception as e:
            print(f"! municode failed: {e}", file=sys.stderr)
    elif ag["type"] == "pdflist":
        try:
            listings = pdflist.listings(fetch(ag["page"]).decode("utf-8", "replace"), town["base"], ag.get("board", "Board"))
            print(f"pdflist: {len(listings)} agendas")
        except Exception as e:
            print(f"! pdflist failed: {e}", file=sys.stderr)
    elif ag["type"] == "civicweb":
        try:
            page = fetch(ag["portal"] + "/Portal/MeetingTypeList.aspx").decode("utf-8", "replace")
            listings = civicweb.attach_files(civicweb.listings(page, ag["portal"]), fetch, ag["portal"], today)
            print(f"civicweb: {len(listings)} meetings, {sum(1 for a in listings if a.get('file_url'))} with agenda files")
        except Exception as e:
            print(f"! civicweb failed: {e}", file=sys.stderr)
    elif ag["type"] == "boardbook":
        try:
            listings = boardbook.listings(fetch(ag["org_url"]).decode("utf-8", "replace"), prefix=ag.get("board_prefix", ""))
            print(f"boardbook: {len(listings)} meetings")
        except Exception as e:
            print(f"! boardbook failed: {e}", file=sys.stderr)
    elif ag["type"] == "wendell":
        try:
            feed = fetch(ag["feed_url"]).decode("utf-8", "replace")
            listings = wendellmap.packets(feed, (today - timedelta(days=ag.get("lookback_days", 150))).isoformat())
            print(f"wendell: {len(listings)} agendas")
        except Exception as e:
            print(f"! wendell failed: {e}", file=sys.stderr)
    elif ag["type"] == "opencities":
        try:
            page = fetch(ag["listing_url"]).decode("utf-8", "replace")
            listings = opencities.packets(page, ag["listing_url"], ag["board"],
                                          (today - timedelta(days=ag.get("lookback_days", 150))).isoformat())
            print(f"opencities: {len(listings)} agenda packets")
        except Exception as e:
            print(f"! opencities failed: {e}", file=sys.stderr)
    global IGNORE_CASES, TITLE_ITEMS
    TITLE_ITEMS = town.get("title_items", True)
    IGNORE_CASES = re.compile(town["ignore_cases"]) if town.get("ignore_cases") else None
    new = update(state, listings, today)
    state["baseline"] = False

    # --- upcoming meetings
    mt, meetings = town["meetings"], []
    if mt["type"] == "ics":
        meetings = collect_meetings({"base": town["base"], "calendar_urls": mt["calendar_urls"]}, today)
    elif mt["type"] == "civicclerk" and events is not None:
        for m in civicclerk.meetings(events, ag["tenant"], ag["categories"], today):
            board = canon_board(m["title"]) or canon_board(m["category"]) or m["category"]
            meetings.append({"date": m["date"], "time": m["time"], "title": m["title"], "board": board,
                             "url": m["url"], "canceled": m["canceled"]})
        meetings.sort(key=lambda m: (m["date"], m["board"], m["time"] or ""))
    elif mt["type"] == "wakeforest":
        meetings += wakeforest.upcoming(listings, today)
    elif mt["type"] == "legistar":
        meetings += legistar.upcoming(listings, today)
    elif mt["type"] == "civicplus_rss":
        meetings += civicplusrss.upcoming(listings, today)
    elif mt["type"] == "municode":
        meetings += municode.upcoming(listings, today)
    elif mt["type"] == "pdflist":
        meetings += pdflist.upcoming(listings, today)
    elif mt["type"] == "civicweb":
        meetings += civicweb.upcoming(listings, today)
    elif mt["type"] == "boardbook":
        meetings += boardbook.upcoming(listings, today)
    elif mt["type"] == "wendell":
        meetings += wendellmap.upcoming(listings, today)
    elif mt["type"] == "opencities":
        for board, url in mt["events_urls"]:
            try:
                meetings += opencities.next_meeting(fetch(url).decode("utf-8", "replace"), board, url)
            except Exception as e:
                print(f"! events page failed {url}: {e}", file=sys.stderr)
    elif mt["type"] == "iqm2" and events is not None:
        for m in iqm2.upcoming(events, ag["portal"], ag["boards"], today):
            meetings.append({**m, "board": canon_board(m["title"]) or m["title"]})
    elif mt["type"] == "escribe" and events is not None:
        for m in escribe.upcoming(events, ag["portal"], ag["categories"], today):
            board = canon_board(m["title"]) or m["title"]
            meetings.append({**m, "board": board})
    if meetings:
        state["meetings"] = meetings
    else:  # source unreachable: keep what we had, minus meetings now in the past
        state["meetings"] = [m for m in state.get("meetings", []) if m["date"] >= today.isoformat()]
    for m in state["meetings"]:
        print(f"  upcoming: {m['date']} {m['time'] or ''} {m['board']}{' (canceled)' if m.get('canceled') else ''}")

    # --- the town's development map: projects with their status
    prev = json.loads(proj_path.read_text()) if proj_path.exists() else {}
    try:
        pj = town["projects"]["type"]
        if pj == "none":  # this town has no machine-readable development map
            raise StopIteration
        current = {"fuquay_arcgis": lambda: devmap.fetch_projects(),
                   "apex_arcgis": lambda: apexmap.fetch_projects(),
                   "garner_arcgis": lambda: garnermap.fetch_projects(),
                   "cary_open_data": lambda: carymap.fetch_projects(today),
                   "raleigh_arcgis": lambda: raleighmap.fetch_projects(today),
                   "wakeforest_arcgis": lambda: wakeforest.fetch_projects(),
                   "wendell_arcgis": lambda: wendellmap.fetch_projects(),
                   "knightdale_arcgis": lambda: knightdalemap.fetch_projects(),
                   "zebulon_arcgis": lambda: zebulonmap.fetch_projects(),
                   "rolesville_arcgis": lambda: rolesvillemap.fetch_projects(),
                   "clayton_arcgis": lambda: claytonmap.fetch_projects(),
                   "chapelhill_arcgis": lambda: chapelhillmap.fetch_projects(),
                   "carrboro_arcgis": lambda: carrboromap.fetch_projects(),
                   "durham_arcgis": lambda: durhammap.fetch_projects(today=today)}.get(pj, lambda: hollymap.fetch_projects(today))()
        merged, changes = devmap.merge(prev, current, today)
        from collections import Counter
        print(f"development map: {len(current)} projects; groups={dict(Counter(p.get('group') for p in current))}; "
              f"statuses={dict(Counter(p['status'] for p in current))}")
        for e in changes:
            print(f"  change: {e}")
    except StopIteration:
        print("no development map for this town")
        merged = prev
    except Exception as e:
        print(f"! development map failed: {e}", file=sys.stderr)
        merged = prev
    state["projects"] = merged

    data_dir.mkdir(parents=True, exist_ok=True)
    page_path.parent.mkdir(parents=True, exist_ok=True)
    proj_path.write_text(json.dumps(merged, indent=2, sort_keys=True))
    state_path.write_text(json.dumps({k: v for k, v in state.items() if k != "projects"}, indent=2, sort_keys=True))
    page_path.write_text(render_page(state, today))

    print(f"{len(new)} new agenda(s)")
    for a in new:
        print(f"  {a['meeting_date']} {a['board']}: {len(a['items'])} case(s)")
        for i in a["items"]:
            print(f"    {i['case']} {i['address'] or ''} {i['acres'] or ''}")

    biz = [p for p in merged.values() if render.project_group(p) == "business"]
    summary = {"slug": slug, "name": town["name"], "business": len(biz),
               "building": sum(1 for p in biz if render.effective_status(p) == "under construction"),
               "meetings": render.upcoming_html(state, today).count('class="meeting"'),
               "agenda_items": len(render.build_projects(state, today))}
    (data_dir / "summary.json").write_text(json.dumps(summary, indent=2))
    return summary


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    slugs = argv or sorted(p.stem for p in TOWNS.glob("*.json"))
    today = date.today()
    summaries = []
    for slug in slugs:
        try:
            summaries.append(run_town(slug, today))
        except Exception as e:  # one town failing must not block the others
            print(f"!! {slug} failed: {type(e).__name__}: {e}", file=sys.stderr)
    # the landing page lists every town that has been built (this run or an earlier one)
    built = []
    for p in sorted(TOWNS.glob("*.json")):
        f = HERE / "data" / p.stem / "summary.json"
        if f.exists():
            info = json.loads(f.read_text())
            info["county"] = json.loads(p.read_text()).get("county", "Wake")
            built.append(info)
    (HERE / "docs").mkdir(exist_ok=True)
    (HERE / "docs" / "index.html").write_text(render_index(built, today))
    return 0 if len(summaries) == len(slugs) else 1


if __name__ == "__main__":
    sys.exit(main())
