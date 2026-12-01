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

HERE = Path(__file__).parent
CONFIG = HERE / "config.json"
STATE = HERE / "data" / "state.json"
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


def render_page(state, today):
    def is_new(a):
        if a.get("baseline"):
            return False
        return today - date.fromisoformat(a["first_seen"]) <= timedelta(days=NEW_BADGE_DAYS)

    agendas = list(state["agendas"].values())
    upcoming = sorted(
        [a for a in agendas if a["meeting_date"] >= today.isoformat()],
        key=lambda a: a["meeting_date"],
    )
    recent = sorted(
        [a for a in agendas if a["meeting_date"] < today.isoformat()],
        key=lambda a: a["meeting_date"],
        reverse=True,
    )[:12]

    def card(a):
        badge = '<span class="badge">NEW</span>' if is_new(a) else ""
        rows = "".join(
            "<li><strong>{case}</strong>{addr}{acres}<div class='ctx'>{ctx}</div></li>".format(
                case=html.escape(i["case"]),
                addr=f" &middot; {html.escape(i['address'])}" if i["address"] else "",
                acres=f" &middot; {html.escape(i['acres'])} acres" if i["acres"] else "",
                ctx=html.escape(i["context"]),
            )
            for i in a["items"]
        ) or "<li class='none'>No rezoning/site-plan case numbers found in this agenda.</li>"
        d = date.fromisoformat(a["meeting_date"]).strftime("%a %b %-d, %Y")
        return (
            f"<article><h3>{html.escape(a['board'] or 'Meeting')} &mdash; {d} {badge}</h3>"
            f"<p><a href='{html.escape(a['url'])}'>Agenda PDF</a></p><ul>{rows}</ul></article>"
        )

    def section(title, rows):
        body = "".join(card(a) for a in rows) or "<p class='none'>Nothing here yet.</p>"
        return f"<section><h2>{title}</h2>{body}</section>"

    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Fuquay-Varina: What's Coming</title>
<style>
:root{{--bg:#fafaf7;--fg:#1d1d1b;--mute:#6b6b66;--card:#fff;--line:#e3e2dc;--accent:#b4410f}}
@media (prefers-color-scheme:dark){{:root{{--bg:#161614;--fg:#ececE6;--mute:#9a9a92;--card:#1f1f1c;--line:#34342f;--accent:#f08a54}}}}
body{{margin:0;background:var(--bg);color:var(--fg);font:16px/1.5 system-ui,sans-serif}}
main{{max-width:760px;margin:0 auto;padding:24px 16px}}
h1{{margin:0 0 4px}} .sub{{color:var(--mute);margin:0 0 24px}}
article{{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:12px 16px;margin:12px 0}}
h3{{margin:0 0 4px;font-size:1.05rem}} ul{{padding-left:18px;margin:8px 0}}
.ctx{{color:var(--mute);font-size:.88rem}} .none{{color:var(--mute)}}
.badge{{background:var(--accent);color:#fff;border-radius:6px;padding:1px 7px;font-size:.72rem;vertical-align:middle}}
a{{color:var(--accent)}}
</style></head><body><main>
<h1>Fuquay-Varina: What's Coming</h1>
<p class="sub">Built from town agenda PDFs. Last checked {today.isoformat()}. Always confirm details in the agenda itself.</p>
{section("Upcoming meetings", upcoming)}
{section("Recent meetings", recent)}
</main></body></html>"""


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

    STATE.parent.mkdir(exist_ok=True)
    PAGE.parent.mkdir(exist_ok=True)
    STATE.write_text(json.dumps(state, indent=2, sort_keys=True))
    PAGE.write_text(render_page(state, today))

    print(f"{len(new)} new agenda(s)")
    for a in new:
        print(f"  {a['meeting_date']} {a['board']}: {len(a['items'])} case(s)")
        for i in a["items"]:
            print(f"    {i['case']} {i['address'] or ''} {i['acres'] or ''}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
