"""Builds the public "What's Coming" page from the scraper's state.

One card per *project* (a case number), not per meeting, with plain-English
labels so anyone can follow it.
"""
import html
import re
from datetime import date, timedelta
from urllib.parse import quote

# Per-town settings; scrape.py calls set_town() with the town's "display" block.
DEFAULT_TOWN = {
    "name": "Fuquay-Varina",
    "agenda_center": "https://www.fuquay-varina.org/AgendaCenter",
    "map_page": "https://www.fuquay-varina.org/304/Whats-Coming-to-Fuquay-Varina",
    "map_label": "What's Coming map",
    "contact": "the town Planning Department (919-552-1429)",
    "meeting_place": "John W. Byrne Municipal Building, 134 N. Main Street",
    "governing": "Town Board",
    "agenda_due": "friday_before",
    "canon": [["town board", "Town Board"], ["commissioner", "Town Board"],
              ["planning board", "Planning Board"], ["adjustment", "Board of Adjustment"]],
}
T = dict(DEFAULT_TOWN)


def set_town(name, display):
    T.clear()
    T.update(DEFAULT_TOWN)
    T.update(display or {})
    T["name"] = name
NEW_BADGE_DAYS = 7
RECENT_DAYS = 60

# prefix -> (label, filter group, plain-English meaning)
TYPES = {
    "REZ": ("Rezoning", "rezoning", "A request to change what can be built on this property."),
    "ANX": ("Annexation", "annexation", "A request to bring this property into town limits."),
    "SP": ("Site plan", "building", "A detailed plan for a new building or development."),
    "MSP": ("Master plan", "building", "A large-scale plan for a multi-part development."),
    "SD": ("Subdivision", "building", "A plan to split land into building lots."),
    "SUB": ("Subdivision", "building", "A plan to split land into building lots."),
    "PUD": ("Planned development", "building", "A large mixed-use or planned neighborhood."),
    "SUP": ("Special use permit", "permit", "Permission for a use that needs extra review."),
    "CUP": ("Conditional use", "permit", "Permission for a use that needs extra review."),
    "VAR": ("Variance", "permit", "An exception to a zoning rule."),
    "TCA": ("Rule change", "other", "A change to the town's development rules."),
}
GROUPS = [
    ("all", "All"),
    ("rezoning", "Rezonings"),
    ("annexation", "Annexations"),
    ("building", "New development"),
    ("permit", "Permits & exceptions"),
]
ADDR_START = re.compile(r"^\d")


def esc(s):
    return html.escape(str(s), quote=True)


def fmt(d):
    return d.strftime("%b %-d, %Y")


def board_label(name):
    return canon_board(name) or (name or "Meeting")


def canon_board(text):
    """Map a calendar title or agenda board name to one of the town's boards."""
    t = (text or "").lower()
    for keyword, label in T["canon"]:
        if keyword in t:
            return label
    return None


def fmt_time(hhmm):
    if not hhmm:
        return ""
    h, m = int(hhmm[:2]), int(hhmm[3:5])
    return f"{(h % 12) or 12}:{m:02d} {'AM' if h < 12 else 'PM'}"


def agenda_due(d):
    """Friday before the meeting (the town posts agendas by 5 pm that day)."""
    return d - timedelta(days=((d.weekday() - 4) % 7) or 7)


def parse_context(ctx):
    """Pull a short 'what' and applicant from lines like
    'Zoning Map Amendment - Jane Doe, Acme Surveying - 210 S West Street - PIN ... -'."""
    parts = [p.strip() for p in re.split(r"\s+-\s+", ctx or "")]
    what = applicant = None
    if parts and len(parts[0]) <= 70 and not re.search(r"\d", parts[0]):
        what = parts[0]
        if len(parts) > 1:
            p = parts[1]
            if (len(p) <= 90 and not ADDR_START.match(p) and not p.upper().startswith("PIN")
                    and not re.search(r"\d{5,}", p)):
                applicant = p
    return what, applicant


def build_projects(state, today):
    projects = {}
    for a in sorted(state["agendas"].values(), key=lambda a: a["meeting_date"]):
        md = date.fromisoformat(a["meeting_date"])
        fresh = (not a.get("baseline")) and (
            today - date.fromisoformat(a["first_seen"]) <= timedelta(days=NEW_BADGE_DAYS)
        )
        for it in a["items"]:
            p = projects.setdefault(
                it["case"],
                {"case": it["case"], "address": None, "acres": None, "pins": [],
                 "context": "", "appearances": [], "new": False},
            )
            if p["address"] is None and it["address"]:
                p["address"], p["context"] = it["address"], it["context"]
            elif not p["context"]:
                p["context"] = it["context"]
            p["acres"] = p["acres"] or it["acres"]
            for pin in it.get("pins", []):
                if pin not in p["pins"]:
                    p["pins"].append(pin)
            p["appearances"].append({"date": md, "board": board_label(a["board"]), "url": a["url"]})
            p["new"] = p["new"] or fresh
    for p in projects.values():
        p["last"] = max(x["date"] for x in p["appearances"])
    return sorted(projects.values(), key=lambda p: (p["last"], p["case"]), reverse=True)


def type_of(case):
    prefix = case.split(" ")[0]
    return TYPES.get(prefix, ("Other", "other", "A development item on a town agenda."))


def project_card(p):
    label, group, meaning = type_of(p["case"])
    what, applicant = parse_context(p["context"])
    new = '<span class="new">New</span>' if p["new"] else ""
    if p["address"]:
        q = quote(f"{p['address']}, {T['name']}, NC")
        title = esc(p["address"])
        maplink = (f'<a class="map" href="https://www.google.com/maps/search/?api=1&amp;query={q}" '
                   f'target="_blank" rel="noopener">View on map &#8599;</a>')
    else:
        title, maplink = "Address not listed", ""
    facts = []
    if what:
        facts.append(esc(what))
    else:
        facts.append(esc(meaning))
    if applicant:
        facts.append(f"Requested by {esc(applicant)}")
    if p["acres"]:
        facts.append(f"{esc(p['acres'])} acres")
    steps = "".join(
        f'<li><span class="dot"></span><span class="when">{fmt(x["date"])}</span>'
        f'<span class="what">{esc(x["board"])}</span>'
        f'<a href="{esc(x["url"])}" target="_blank" rel="noopener">Agenda &#8599;</a></li>'
        for x in sorted(p["appearances"], key=lambda x: x["date"], reverse=True)
    )
    pins = ""
    if p["pins"]:
        pins = f'<p class="pins">Parcel ID{"s" if len(p["pins"]) > 1 else ""}: {esc(", ".join(p["pins"]))}</p>'
    search = esc(f'{p["address"] or ""} {p["case"]} {applicant or ""}'.lower())
    return (
        f'<article class="card" data-group="{group}" data-search="{search}">'
        f'<div class="row"><span class="chip t-{group}">{esc(label)}</span>{new}'
        f'<span class="case">{esc(p["case"])}</span></div>'
        f'<h3>{title}</h3>{maplink}'
        f'<p class="facts">{" &middot; ".join(facts)}</p>'
        f'<ol class="steps">{steps}</ol>{pins}</article>'
    )


def upcoming_html(state, today):
    items = {}
    for m in state.get("meetings", []):
        if m["date"] >= today.isoformat():
            items[(m["date"], m["board"])] = {
                "date": m["date"], "board": m["board"], "time": m.get("time"),
                "url": m.get("url"), "agenda": None, "canceled": m.get("canceled", False)}
    for a in state["agendas"].values():
        if a["meeting_date"] >= today.isoformat():
            board = canon_board(a["board"]) or board_label(a["board"])
            it = items.setdefault((a["meeting_date"], board), {
                "date": a["meeting_date"], "board": board, "time": None, "url": None, "agenda": None,
                "canceled": False})
            it["agenda"] = a
    horizon = (today + timedelta(days=45)).isoformat()
    items = {k: v for k, v in items.items() if v["date"] <= horizon or v["agenda"]}
    if not items:
        return ('<p class="empty">No upcoming meetings found right now. This page checks the town '
                'calendar every morning.</p>')
    cards = []
    for it in sorted(items.values(), key=lambda i: (i["date"], i["board"]))[:8]:
        d = date.fromisoformat(it["date"])
        a = it["agenda"]
        if it.get("canceled") and not a:
            status = '<span class="mstatus wait">Canceled</span>'
            href = it["url"] or T["agenda_center"]
        elif a:
            n = len(a["items"])
            status = (f'<span class="mstatus ok">Agenda posted &middot; {n} development '
                      f'item{"s" if n != 1 else ""}</span>')
            href = a["url"]
        elif T.get("agenda_note"):
            status = f'<span class="mstatus wait">{esc(T["agenda_note"])}</span>'
            href = T["agenda_center"]
        elif T.get("agenda_due") != "friday_before":
            status = '<span class="mstatus wait">Agenda not posted yet</span>'
            href = it["url"] or T["agenda_center"]
        else:
            due = agenda_due(d)
            status = ('<span class="mstatus wait">Agenda not posted yet</span>' if today > due else
                      f'<span class="mstatus wait">Agenda due by {due.strftime("%a %b %-d")}</span>')
            href = it["url"] or T["agenda_center"]
        when = fmt_time(it["time"])
        cards.append(
            f'<a class="meeting" href="{esc(href)}" target="_blank" rel="noopener">'
            f'<span class="day">{d.strftime("%a")}</span><span class="num">{d.strftime("%-d")}</span>'
            f'<span class="mon">{d.strftime("%b")}</span>'
            f'<span class="mname">{esc(it["board"])}</span>'
            f'{f"<span class=mtime>{when}</span>" if when else ""}{status}</a>'
        )
    return f'<div class="meetings">{"".join(cards)}</div>'



PLACEHOLDER_DATE = "2025-06-10"  # the town's map reuses this when a date was never recorded
BUSINESS_TYPES = {"Non-Residential", "Business & Expansion"}
STAGES = [("In review", "proposed"), ("Approved", "approved"),
          ("Building", "construction_start"), ("Done", "completed")]
STATUS_STAGE = {"proposed": 0, "approved": 1, "under construction": 2, "completed": 3}
STATUS_LABEL = {"proposed": "In review", "approved": "Approved",
                "under construction": "Building now", "completed": "Completed"}
KIND_LABEL = {"Non-Residential": "New commercial", "Business & Expansion": "Expansion",
              "Residential": "Homes"}


CHIP = {"business": "rezoning", "homes": "building", "other": "annexation"}


def project_group(p):
    return p.get("group") or ("business" if p.get("type") in BUSINESS_TYPES else "homes")


def real_date(s):
    return s if s and s != PLACEHOLDER_DATE else None


def last_activity(p):
    ds = [real_date(v) for v in p["dates"].values()]
    return max([d for d in ds if d] or ["0000-00-00"])


def fmt_area(v):
    m = re.search(r"\d[\d,]*(?:\.\d+)?", str(v or ""))
    if not m:
        return None
    return f"{float(m.group(0).replace(',', '')):,.0f} sq ft"


def effective_status(p):
    """The town's status, bumped forward if it recorded a later real date
    (e.g. a completion date on a project still labeled Approved)."""
    st = (p["status"] or "").lower()
    stage = STATUS_STAGE.get(st)
    if stage is None:
        return st
    for i, (_, key) in enumerate(STAGES):
        if i > stage and real_date(p["dates"].get(key)):
            stage = i
    return {v: k for k, v in STATUS_STAGE.items()}[stage]


def dev_card(p, today):
    st = effective_status(p)
    stage = STATUS_STAGE.get(st, -1)
    label = STATUS_LABEL.get(st, p["status"] or "Status unknown")
    kind = p.get("kind") or KIND_LABEL.get(p["type"], p["type"] or "Project")
    grp = project_group(p)
    badges = ""
    hd = p.get("hearing_date")
    if hd and hd >= today.isoformat():
        badges += f'<span class="new">Public hearing {fmt(date.fromisoformat(hd))}</span>'
    if p.get("status_changed"):
        d = date.fromisoformat(p["status_changed"])
        if (today - d).days <= 30:
            badges += f'<span class="new">Moved to {esc(label)} &middot; {fmt(d)}</span>'
    elif not p.get("baseline") and p.get("first_seen") and \
            (today - date.fromisoformat(p["first_seen"])).days <= 14:
        badges += '<span class="new">New</span>'
    steps = []
    for i, (lab, key) in enumerate(STAGES):
        cls = "done" if (i < stage or stage == 3) else "current" if i == stage else "todo"
        d = real_date(p["dates"].get(key))
        when = f'<span class="sd">{fmt(date.fromisoformat(d))}</span>' if d else ""
        steps.append(f'<li class="{cls}"><span class="mk"></span><span class="sl">{lab}</span>{when}</li>')
    facts = []
    if p.get("lots"):
        facts.append(f"Lots: {esc(p['lots'])}")
    if p.get("mf_units"):
        facts.append(f"Apartments/condos: {esc(p['mf_units'])}")
    if p.get("non_res_sq_ft"):
        area = fmt_area(p["non_res_sq_ft"])
        if area:
            facts.append(f"Commercial space: {area}")
    links = []
    if p.get("lat") and p.get("lon"):
        links.append(f'<a href="https://www.google.com/maps/search/?api=1&amp;query={p["lat"]},{p["lon"]}" '
                     f'target="_blank" rel="noopener">View on map &#8599;</a>')
    if p.get("link"):
        links.append(f'<a href="{esc(p["link"])}" target="_blank" rel="noopener">{esc(p.get("link_label") or "Town project page")} &#8599;</a>')
    desc = esc(p["description"]) if p.get("description") else "No description posted by the town."
    group = st.replace(" ", "-") or "unknown"
    number = f'<span class="case">{esc(p["number"])}</span>' if p.get("number") else ""
    search = esc(f'{p["name"]} {p.get("description") or ""}'.lower())
    return (
        f'<article class="card" data-group="{group}" data-search="{search}">'
        f'<div class="row"><span class="chip t-{CHIP[grp]}">{esc(kind)}</span>'
        f'<span class="status s-{group}">{esc(label)}</span>{badges}{number}</div>'
        f'<h3>{esc(p["name"])}</h3>'
        f'<ol class="stages">{"".join(steps)}</ol>'
        f'<p class="desc">{desc}</p><button type="button" class="more">Read more</button>'
        f'{("<p class=facts>" + " &middot; ".join(facts) + "</p>") if facts else ""}'
        f'<p class="links">{" &nbsp;&middot;&nbsp; ".join(links)}</p></article>'
    )


def dev_section(sec_id, title, sub, projects, today, status_filters=True):
    # Coming-soon first: in review, then approved, then building, then finished; newest first within
    # each stage, then A-Z (projects with no dates keep a stable alphabetical order).
    order = {"proposed": 0, "approved": 1, "under construction": 2, "completed": 3}
    projects = sorted(projects, key=lambda p: p["name"].lower())
    projects.sort(key=last_activity, reverse=True)
    projects.sort(key=lambda p: order.get(effective_status(p), 4))
    counts = {}
    for p in projects:
        counts[effective_status(p)] = counts.get(effective_status(p), 0) + 1
    btns = [("all", f"All ({len(projects)})")]
    for key, lab in (("proposed", "In review"), ("approved", "Approved"),
                     ("under construction", "Building now"), ("completed", "Completed")):
        if counts.get(key):
            btns.append((key.replace(" ", "-"), f"{lab} ({counts[key]})"))
    buttons = "".join(
        f'<button type="button" data-group="{g}" aria-pressed="{"true" if g == "all" else "false"}">{esc(l)}</button>'
        for g, l in btns)
    cards = "".join(dev_card(p, today) for p in projects)
    return (
        f'<section class="fsec" id="{sec_id}"><h2>{esc(title)}</h2><p class="sub">{sub}</p>'
        f'<div class="tools"><div class="filters">{buttons}</div>'
        f'<input class="search" type="search" placeholder="Search by name or street" aria-label="Search {esc(title)}"></div>'
        f'<div class="grid">{cards}</div>'
        f'<p class="none">Nothing matches. Try a different filter or search.</p></section>'
    )


def recent_changes(projects, today):
    rows = []
    for p in projects:
        if p.get("status_changed") and (today - date.fromisoformat(p["status_changed"])).days <= 30:
            rows.append((p["status_changed"], f'<b>{esc(p["name"])}</b> moved from '
                         f'{esc(p.get("previous_status") or "?")} to {esc(p["status"])}'))
        elif not p.get("baseline") and p.get("first_seen") and \
                (today - date.fromisoformat(p["first_seen"])).days <= 30:
            rows.append((p["first_seen"], f'<b>{esc(p["name"])}</b> was added ({esc(p["status"] or "status unknown")})'))
    if not rows:
        return ""
    rows.sort(reverse=True)
    items = "".join(f"<li><span class='when'>{fmt(date.fromisoformat(d))}</span> {t}</li>" for d, t in rows[:10])
    return f'<div class="changes"><h3>Changed in the last 30 days</h3><ul>{items}</ul></div>'


CSS = """
:root{--bg:#f6f4ee;--surface:#fff;--ink:#1c2a26;--mute:#5a6762;--line:#e3dfd2;--brand:#1f6b4f;--brand-soft:#e3f1ea;
--new:#c2410c;--shadow:0 1px 2px rgba(28,42,38,.06),0 4px 14px rgba(28,42,38,.05);
--rezoning:#1d4f9c;--rezoning-bg:#e5edfa;--annexation:#74379a;--annexation-bg:#f0e6f7;
--building:#9a5200;--building-bg:#fcefd9;--permit:#0b6f69;--permit-bg:#dcf2f0;--other:#4f5a56;--other-bg:#ecece6}
@media (prefers-color-scheme:dark){:root{--bg:#121816;--surface:#1b2420;--ink:#e9efec;--mute:#9db0a8;--line:#2d3a35;
--brand:#5fc79a;--brand-soft:#1d3329;--new:#fb923c;--shadow:none;
--rezoning:#8db4f2;--rezoning-bg:#1c2b44;--annexation:#cfa2ea;--annexation-bg:#2e2040;
--building:#f2bd73;--building-bg:#3b2b12;--permit:#6fd6cf;--permit-bg:#113634;--other:#b5c0bb;--other-bg:#26302c}}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--ink);font:17px/1.55 Inter,system-ui,-apple-system,Segoe UI,sans-serif}
a{color:var(--brand)}
.wrap{max-width:920px;margin:0 auto;padding:0 16px 56px}
header{padding:40px 0 20px}
.kicker{font-size:.8rem;letter-spacing:.12em;text-transform:uppercase;color:var(--brand);font-weight:700;margin:0 0 8px}
h1{font:700 clamp(2rem,6vw,3.2rem)/1.08 Fraunces,Georgia,serif;margin:0 0 12px;letter-spacing:-.01em}
.lede{font-size:1.12rem;color:var(--mute);max-width:640px;margin:0}
.stats{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:12px;margin:22px 0 6px;max-width:440px}
.stat{background:var(--surface);border:1px solid var(--line);border-radius:14px;padding:12px 18px;box-shadow:var(--shadow)}
.stat b{display:block;font:700 1.7rem/1.1 Fraunces,Georgia,serif;color:var(--brand)}
.stat span{font-size:.85rem;color:var(--mute)}
.checked{font-size:.85rem;color:var(--mute);margin:8px 0 0}
h2{font:700 1.5rem/1.2 Fraunces,Georgia,serif;margin:40px 0 4px}
.sub{color:var(--mute);margin:0 0 16px;font-size:.95rem}
details.how{background:var(--brand-soft);border-radius:14px;padding:14px 18px;margin-top:20px}
details.how summary{cursor:pointer;font-weight:600}
details.how ol{margin:12px 0 4px;padding-left:20px} details.how li{margin:6px 0}
.meetings{display:grid;grid-template-columns:repeat(auto-fill,minmax(150px,1fr));gap:12px}
.meeting{display:grid;justify-items:center;text-align:center;background:var(--surface);border:1px solid var(--line);
border-radius:14px;padding:14px 10px;text-decoration:none;color:var(--ink);box-shadow:var(--shadow)}
.meeting:hover{border-color:var(--brand)}
.day{font-size:.75rem;text-transform:uppercase;letter-spacing:.1em;color:var(--mute)}
.num{font:700 2rem/1 Fraunces,Georgia,serif;color:var(--brand)} .mon{font-size:.85rem;color:var(--mute)}
.mname{font-weight:600;margin-top:6px} .mtime{font-size:.85rem;color:var(--mute)}
.mstatus{font-size:.78rem;margin-top:8px;border-radius:999px;padding:2px 10px}
.mstatus.ok{background:var(--brand-soft);color:var(--brand);font-weight:600} .mstatus.wait{background:var(--other-bg);color:var(--other)}
.empty{background:var(--surface);border:1px dashed var(--line);border-radius:14px;padding:16px 18px;color:var(--mute);margin:0}
.tools{display:flex;flex-wrap:wrap;gap:10px;align-items:center;margin:8px 0 18px;position:sticky;top:0;background:var(--bg);padding:10px 0;z-index:2}
.filters{display:flex;flex-wrap:wrap;gap:8px}
.filters button{font:inherit;font-size:.92rem;border:1px solid var(--line);background:var(--surface);color:var(--ink);
border-radius:999px;padding:7px 14px;cursor:pointer}
.filters button[aria-pressed=true]{background:var(--brand);border-color:var(--brand);color:#fff}
.search{flex:1;min-width:200px;font:inherit;border:1px solid var(--line);background:var(--surface);color:var(--ink);
border-radius:999px;padding:8px 16px}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(min(100%,400px),1fr));gap:16px}
.card{background:var(--surface);border:1px solid var(--line);border-radius:16px;padding:18px 20px;box-shadow:var(--shadow)}
.card[hidden]{display:none}
.row{display:flex;align-items:center;gap:8px;flex-wrap:wrap;margin-bottom:10px}
.chip{font-size:.78rem;font-weight:700;border-radius:999px;padding:3px 11px}
.t-rezoning{background:var(--rezoning-bg);color:var(--rezoning)} .t-annexation{background:var(--annexation-bg);color:var(--annexation)}
.t-building{background:var(--building-bg);color:var(--building)} .t-permit{background:var(--permit-bg);color:var(--permit)}
.t-other{background:var(--other-bg);color:var(--other)}
.new{background:var(--new);color:#fff;font-size:.72rem;font-weight:700;border-radius:6px;padding:2px 8px;text-transform:uppercase;letter-spacing:.05em}
.case{margin-left:auto;font:.8rem ui-monospace,Menlo,monospace;color:var(--mute)}
.card h3{font:700 1.3rem/1.25 Fraunces,Georgia,serif;margin:0 0 2px}
.map{font-size:.88rem}
.facts{margin:10px 0 12px;color:var(--ink)}
.steps{list-style:none;margin:0;padding:12px 0 0;border-top:1px solid var(--line);display:grid;gap:8px}
.steps li{display:flex;gap:10px;align-items:baseline;flex-wrap:wrap;font-size:.92rem}
.dot{width:9px;height:9px;border-radius:50%;background:var(--brand);flex:none;align-self:center}
.when{color:var(--mute);min-width:86px} .what{font-weight:600}
.steps a{margin-left:auto;font-size:.85rem}
.pins{margin:12px 0 0;font-size:.78rem;color:var(--mute);word-break:break-word}
.none{display:none;text-align:center;color:var(--mute);padding:28px 0}
footer{margin-top:48px;padding-top:18px;border-top:1px solid var(--line);color:var(--mute);font-size:.88rem}
@media (max-width:520px){body{font-size:16px}header{padding-top:28px}.steps a{margin-left:0}}
.nav{display:flex;flex-wrap:wrap;gap:8px;margin:18px 0 0}
.nav a{border:1px solid var(--line);background:var(--surface);color:var(--ink);text-decoration:none;border-radius:999px;padding:6px 14px;font-size:.92rem}
.nav a:hover{border-color:var(--brand)}
.status{font-size:.78rem;font-weight:700;border-radius:999px;padding:3px 11px;background:var(--other-bg);color:var(--other)}
.s-proposed{background:var(--building-bg);color:var(--building)} .s-approved{background:var(--rezoning-bg);color:var(--rezoning)}
.s-under-construction{background:var(--brand-soft);color:var(--brand)} .s-completed{background:var(--permit-bg);color:var(--permit)}
.stages{list-style:none;display:grid;grid-template-columns:repeat(4,1fr);margin:6px 0 12px;padding:0;gap:4px}
.stages li{display:grid;justify-items:center;text-align:center;position:relative;font-size:.78rem;color:var(--mute);padding-top:2px}
.stages li:not(:last-child)::after{content:"";position:absolute;top:9px;left:calc(50% + 10px);right:calc(-50% + 10px);height:2px;background:var(--line)}
.stages li.done:not(:last-child)::after{background:var(--brand)}
.mk{width:16px;height:16px;border-radius:50%;border:2px solid var(--line);background:var(--surface);position:relative;z-index:1}
.stages li.done .mk{background:var(--brand);border-color:var(--brand)}
.stages li.current .mk{border-color:var(--brand);box-shadow:0 0 0 4px var(--brand-soft);background:var(--surface)}
.stages li.current .sl{color:var(--ink);font-weight:700} .stages li.done .sl{color:var(--ink)}
.sl{margin-top:4px;line-height:1.2} .sd{font-size:.7rem;color:var(--mute);margin-top:2px}
.desc{margin:6px 0 4px;display:-webkit-box;-webkit-line-clamp:3;-webkit-box-orient:vertical;overflow:hidden}
.desc.open{display:block}
.more{font:inherit;font-size:.85rem;background:none;border:0;color:var(--brand);padding:0;cursor:pointer;text-decoration:underline}
.links{margin:12px 0 0;font-size:.88rem}
.changes{background:var(--brand-soft);border-radius:14px;padding:12px 18px;margin:20px 0 0}
.changes h3{margin:0 0 6px;font-size:1rem} .changes ul{margin:0;padding-left:18px} .changes .when{color:var(--mute);font-size:.85rem}
"""

JS = """
(function(){
  [].slice.call(document.querySelectorAll('.fsec')).forEach(function(sec){
    var cards=[].slice.call(sec.querySelectorAll('.card')),btns=[].slice.call(sec.querySelectorAll('.filters button')),
        q=sec.querySelector('.search'),none=sec.querySelector('.none'),group='all';
    function apply(){
      var t=(q.value||'').toLowerCase().trim(),shown=0;
      cards.forEach(function(c){
        var ok=(group==='all'||c.dataset.group===group)&&(!t||c.dataset.search.indexOf(t)>-1);
        c.hidden=!ok; if(ok)shown++;
      });
      none.style.display=shown?'none':'block';
    }
    btns.forEach(function(b){b.addEventListener('click',function(){
      group=b.dataset.group; btns.forEach(function(x){x.setAttribute('aria-pressed',x===b)}); apply();});});
    q.addEventListener('input',apply);
  });
  [].slice.call(document.querySelectorAll('.more')).forEach(function(b){
    b.addEventListener('click',function(){
      var d=b.previousElementSibling,open=d.classList.toggle('open');b.textContent=open?'Show less':'Read more';});
  });
})();
"""


def render_page(state, today):
    projects = build_projects(state, today)
    cutoff = today - timedelta(days=RECENT_DAYS)
    recent = [p for p in projects if p["last"] >= cutoff]
    earlier = [p for p in projects if p["last"] < cutoff]
    n_up = upcoming_html(state, today).count('class="meeting"')
    dev = list((state.get("projects") or {}).values())
    biz = [p for p in dev if project_group(p) == "business"]
    homes = [p for p in dev if project_group(p) == "homes"]
    other = [p for p in dev if project_group(p) == "other"]
    n_building = sum(1 for p in biz if effective_status(p) == "under construction")
    n_review = sum(1 for p in biz if (p["status"] or "").lower() in ("proposed", "approved"))

    def grid(ps):
        return f'<div class="grid">{"".join(project_card(p) for p in ps)}</div>' if ps else ""

    buttons = "".join(
        f'<button type="button" data-group="{g}" aria-pressed="{"true" if g == "all" else "false"}">{esc(l)}</button>'
        for g, l in GROUPS
    )
    biz_html = dev_section(
        "businesses", "Businesses & commercial projects",
        "New stores, offices, and business expansions, with where each one stands. "
        "Status comes from the town&rsquo;s own development map.", biz, today) if biz else ""
    homes_html = dev_section(
        "homes", "Homes & neighborhoods",
        "New subdivisions and housing developments, with the same progress tracker.", homes, today) if homes else ""
    other_html = dev_section(
        "other", "Annexations & other requests",
        "Requests to join the town, rezoning hearings, and other projects that don&rsquo;t fit above.",
        other, today) if other else ""
    stats = (f'<div class="stat"><b>{len(biz)}</b><span>business projects tracked</span></div>'
             f'<div class="stat"><b>{n_building}</b><span>being built now</span></div>') if biz else (
             f'<div class="stat"><b>{len(recent)}</b><span>projects on recent agendas</span></div>'
             f'<div class="stat"><b>{n_up}</b><span>upcoming meetings</span></div>')
    nav = ('<nav class="nav" aria-label="Sections">'
           + ('<a href="#businesses">Businesses</a>' if biz else '')
           + ('<a href="#homes">Homes</a>' if homes else '')
           + ('<a href="#other">Annexations &amp; more</a>' if other else '')
           + '<a href="#meetings">Meetings</a><a href="#agendas">Rezonings &amp; agenda items</a></nav>')
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>What's Coming to {T['name']}</title>
<link rel="icon" href="../favicon.svg" type="image/svg+xml"><link rel="icon" href="../favicon-32.png" sizes="32x32" type="image/png"><link rel="apple-touch-icon" href="../apple-touch-icon.png">
<meta name="description" content="New businesses, homes, rezonings and developments headed to {T['name']}, and where each one stands in the approval process.">
<link rel="preconnect" href="https://fonts.googleapis.com"><link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Fraunces:opsz,wght@9..144,600;9..144,700&family=Inter:wght@400;600;700&display=swap" rel="stylesheet">
<style>{CSS}</style></head><body><div class="wrap">
<header>
<p class="kicker"><a href="../" style="text-decoration:none">&larr; All towns</a> &nbsp;&middot;&nbsp; {T['name']}, North Carolina</p>
<h1>What&rsquo;s coming to {T['name']}</h1>
<p class="lede">New businesses, neighborhoods, and zoning changes show up in town records long before anything opens. This page gathers them in one place and shows how far along each one is.</p>
<div class="stats">{stats}</div>
<p class="checked">Last checked {fmt(today)}. Updated every morning.</p>
{nav}
{recent_changes(dev, today)}
<details class="how"><summary>How does a project get approved?</summary>
<ol><li><b>In review.</b> A property owner or business applies to the town with a site plan, rezoning, or development plan.</li>
<li><b>Approved.</b> Planning staff, the Planning Board, or the {T['governing']} approves it. Larger changes like rezonings get a public hearing.</li>
<li><b>Building.</b> Construction starts after permits are issued.</li>
<li><b>Done.</b> The project is finished and open.</li></ol>
<p>Meetings are at {T['meeting_place']}. Residents can speak at public hearings.</p></details>
</header>

{biz_html}
{homes_html}
{other_html}

<section id="meetings"><h2>Upcoming meetings</h2>
<p class="sub">Tap a meeting to open its agenda, or the town calendar entry if the agenda isn&rsquo;t posted yet.</p>
{upcoming_html(state, today)}</section>

<section class="fsec" id="agendas"><h2>Rezonings &amp; agenda items</h2>
<p class="sub">Requests heading to the Planning Board and {T['governing']}, one card each. The list on each card shows every meeting where it has appeared, newest first.</p>
<div class="tools"><div class="filters">{buttons}</div>
<input class="search" type="search" placeholder="Search by street or name" aria-label="Search agenda items"></div>
<h3 class="sub" style="font-weight:700;margin-top:8px">On agendas in the last {RECENT_DAYS} days</h3>
{grid(recent) or '<p class="empty">Nothing in the last 60 days.</p>'}
{('<h3 class="sub" style="font-weight:700;margin-top:32px">Earlier this year</h3>' + grid(earlier)) if earlier else ''}
<p class="none">No projects match. Try a different filter or search.</p></section>

<footer>
<p>Built automatically from public records: the town&rsquo;s <a href="{T['map_page']}">{esc(T['map_label'])}</a>, its meeting calendar, and agendas on its <a href="{T['agenda_center']}">agenda site</a>. Unofficial, and the town&rsquo;s data can lag or contain mistakes, so confirm details with {T['contact']}.</p>
</footer>
</div><script>{JS}</script></body></html>"""


def render_index(towns, today):
    """Landing page: one card per town with a few headline numbers."""
    def card(t):
        return (f'<a class="town" href="{esc(t["slug"])}/"><h3>{esc(t["name"])}</h3>'
                f'<p>{t["business"]} business projects &middot; {t["building"]} being built now</p>'
                f'<p class="sub">{t["meetings"]} upcoming meetings &middot; {t["agenda_items"]} agenda items tracked</p>'
                f'<span class="go">See what&rsquo;s coming &rarr;</span></a>')
    counties = {}
    for t in sorted(towns, key=lambda t: t["name"]):
        counties.setdefault(t.get("county", "Wake"), []).append(t)
    cards = "".join(f'<h2 class="county">{esc(c)} County <span>{len(ts)} towns</span></h2>'
                    f'<div class="towns">{"".join(card(t) for t in ts)}</div>'
                    for c, ts in sorted(counties.items()))
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>What's Coming to Your Town</title>
<link rel="icon" href="favicon.svg" type="image/svg+xml"><link rel="icon" href="favicon-32.png" sizes="32x32" type="image/png"><link rel="apple-touch-icon" href="apple-touch-icon.png">
<meta name="description" content="New businesses, homes and rezonings headed to towns across the NC Triangle, and where each one stands in the approval process.">
<link rel="preconnect" href="https://fonts.googleapis.com"><link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Fraunces:opsz,wght@9..144,600;9..144,700&family=Inter:wght@400;600;700&display=swap" rel="stylesheet">
<style>{CSS}
.county{{font:700 1.4rem/1.2 Fraunces,Georgia,serif;margin:36px 0 0}} .county span{{font:400 .9rem Inter,sans-serif;color:var(--muted,#667)}}
.towns{{display:grid;grid-template-columns:repeat(auto-fill,minmax(min(100%,300px),1fr));gap:16px;margin-top:28px}}
.town{{display:block;background:var(--surface);border:1px solid var(--line);border-radius:16px;padding:20px;text-decoration:none;color:var(--ink);box-shadow:var(--shadow)}}
.town:hover{{border-color:var(--brand)}} .town h3{{font:700 1.5rem/1.2 Fraunces,Georgia,serif;margin:0 0 8px}}
.town p{{margin:0 0 4px}} .go{{display:inline-block;margin-top:12px;color:var(--brand);font-weight:600}}
</style></head><body><div class="wrap">
<header><p class="kicker">North Carolina Triangle</p>
<h1>What&rsquo;s coming to your town</h1>
<p class="lede">New businesses, neighborhoods, and zoning changes show up in public records long before anything opens. Pick a town to see what&rsquo;s planned and how far along each project is.</p>
<p class="checked">Last checked {fmt(today)}. Updated every morning.</p></header>
{cards}
<footer><p>Built automatically from public town records. Unofficial: always confirm details with the town.</p></footer>
</div></body></html>"""
