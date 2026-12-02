"""Builds the public "What's Coming" page from the scraper's state.

One card per *project* (a case number), not per meeting, with plain-English
labels so anyone can follow it.
"""
import html
import re
from datetime import date, timedelta
from urllib.parse import quote

TOWN = "Fuquay-Varina"
AGENDA_CENTER = "https://www.fuquay-varina.org/AgendaCenter"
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
BOARD_LABEL = {
    "Board of Commissioners": "Town Board",
    "Planning Board": "Planning Board",
    "Board of Adjustment": "Board of Adjustment",
}
ADDR_START = re.compile(r"^\d")


def esc(s):
    return html.escape(str(s), quote=True)


def fmt(d):
    return d.strftime("%b %-d, %Y")


def board_label(name):
    return BOARD_LABEL.get(name, name or "Meeting")


def canon_board(text):
    """Map a calendar title or agenda board name to one of our three boards."""
    t = (text or "").lower()
    if "town board" in t or "commissioner" in t:
        return "Town Board"
    if "planning board" in t:
        return "Planning Board"
    if "adjustment" in t:
        return "Board of Adjustment"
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
        q = quote(f"{p['address']}, {TOWN}, NC")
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
                "url": m.get("url"), "agenda": None}
    for a in state["agendas"].values():
        if a["meeting_date"] >= today.isoformat():
            board = canon_board(a["board"]) or board_label(a["board"])
            it = items.setdefault((a["meeting_date"], board), {
                "date": a["meeting_date"], "board": board, "time": None, "url": None, "agenda": None})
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
        if a:
            n = len(a["items"])
            status = (f'<span class="mstatus ok">Agenda posted &middot; {n} development '
                      f'item{"s" if n != 1 else ""}</span>')
            href = a["url"]
        else:
            due = agenda_due(d)
            status = ('<span class="mstatus wait">Agenda not posted yet</span>' if today > due else
                      f'<span class="mstatus wait">Agenda due by {due.strftime("%a %b %-d")}</span>')
            href = it["url"] or AGENDA_CENTER
        when = fmt_time(it["time"])
        cards.append(
            f'<a class="meeting" href="{esc(href)}" target="_blank" rel="noopener">'
            f'<span class="day">{d.strftime("%a")}</span><span class="num">{d.strftime("%-d")}</span>'
            f'<span class="mon">{d.strftime("%b")}</span>'
            f'<span class="mname">{esc(it["board"])}</span>'
            f'{f"<span class=mtime>{when}</span>" if when else ""}{status}</a>'
        )
    return f'<div class="meetings">{"".join(cards)}</div>'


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
"""

JS = """
(function(){
  var cards=[].slice.call(document.querySelectorAll('.card')),btns=[].slice.call(document.querySelectorAll('.filters button')),
      q=document.getElementById('q'),none=document.getElementById('none'),group='all';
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
})();
"""


def render_page(state, today):
    projects = build_projects(state, today)
    cutoff = today - timedelta(days=RECENT_DAYS)
    recent = [p for p in projects if p["last"] >= cutoff]
    earlier = [p for p in projects if p["last"] < cutoff]
    n_up = upcoming_html(state, today).count('class="meeting"')

    def grid(ps):
        return f'<div class="grid">{"".join(project_card(p) for p in ps)}</div>' if ps else ""

    buttons = "".join(
        f'<button type="button" data-group="{g}" aria-pressed="{"true" if g == "all" else "false"}">{esc(l)}</button>'
        for g, l in GROUPS
    )
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>What's Coming to {TOWN}</title>
<meta name="description" content="New rezonings, annexations, and developments headed to the {TOWN} Planning Board and Town Board, in plain English.">
<link rel="preconnect" href="https://fonts.googleapis.com"><link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Fraunces:opsz,wght@9..144,600;9..144,700&family=Inter:wght@400;600;700&display=swap" rel="stylesheet">
<style>{CSS}</style></head><body><div class="wrap">
<header>
<p class="kicker">{TOWN}, North Carolina</p>
<h1>What&rsquo;s coming to {TOWN}</h1>
<p class="lede">New neighborhoods, businesses, and zoning changes show up on town agendas months before anything is built. This page collects them so you can see what&rsquo;s planned near you.</p>
<div class="stats">
<div class="stat"><b>{len(recent)}</b><span>projects on recent agendas</span></div>
<div class="stat"><b>{n_up}</b><span>upcoming meetings</span></div>
</div>
<p class="checked">Last checked {fmt(today)}. Updated every morning.</p>
<details class="how"><summary>How does a project get approved?</summary>
<ol><li><b>A property owner or developer applies</b> to the town for a rezoning, annexation, or development plan.</li>
<li><b>The Planning Board reviews it</b> in a public meeting and makes a recommendation.</li>
<li><b>The Town Board makes the final decision</b> at a public meeting. Residents can speak at public hearings.</li></ol>
<p>Meetings are at the John W. Byrne Municipal Building, 134 N. Main Street. Check the agenda link on each project for exact dates and times.</p></details>
</header>

<h2>Upcoming meetings</h2>
<p class="sub">Tap a meeting to open its agenda, or the town calendar entry if the agenda isn&rsquo;t posted yet.</p>
{upcoming_html(state, today)}

<h2>Projects</h2>
<p class="sub">Each card is one project. The list under it shows every meeting where it has appeared, newest first.</p>
<div class="tools"><div class="filters">{buttons}</div>
<input id="q" class="search" type="search" placeholder="Search by street or name" aria-label="Search projects"></div>

<h3 class="sub" style="font-weight:700;margin-top:8px">On agendas in the last {RECENT_DAYS} days</h3>
{grid(recent) or '<p class="empty">Nothing in the last 60 days.</p>'}
{('<h3 class="sub" style="font-weight:700;margin-top:32px">Earlier this year</h3>' + grid(earlier)) if earlier else ''}
<p class="none" id="none">No projects match. Try a different filter or search.</p>

<footer>
<p>Built automatically from public agendas on the town&rsquo;s <a href="{AGENDA_CENTER}">Agenda Center</a>. Unofficial and may contain mistakes, so always confirm details in the agenda itself.</p>
</footer>
</div><script>{JS}</script></body></html>"""
