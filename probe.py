#!/usr/bin/env python3
"""One-off discovery: fetch a town's key pages and record where its agendas,
calendar and development map really live (links, iframes, ArcGIS service URLs).

    python3 probe.py <slug> <url> [<url> ...]   ->  data/probe/<slug>.json
"""
import json
import os
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path

UA = "Mozilla/5.0 (compatible; wake-watch-probe/0.1)"
KEYWORDS = re.compile(
    r"agenda|minutes|packet|meeting|calendar|ical|rss|arcgis|featureserver|mapserver|portal|/idm|"
    r"civicclerk|legistar|granicus|municode|destiny|iqm2|novus|boarddocs|swagit|cityview|permit|"
    r"webmap|experience|webappviewer|govqa|opengov|laserfiche|onbase|hosted|sharepoint|\.json|\.csv|\.xlsx",
    re.I)
URL_IN_TEXT = re.compile(r"https?://[^\s\"'<>\\)]+")
ATTR = re.compile(r"""(?:href|src|data-src|action|data-url)\s*=\s*["']([^"']+)["']""", re.I)
HEX32 = re.compile(r"\b[0-9a-f]{32}\b")


def get(url):
    body = os.environ.get("POST_BODY")
    headers = {"User-Agent": UA, "Accept": "*/*"}
    if body:
        headers["Content-Type"] = "application/json; charset=utf-8"
    req = urllib.request.Request(url, headers=headers, data=body.encode() if body else None)
    try:
        with urllib.request.urlopen(req, timeout=45) as r:
            return r.status, r.geturl(), r.headers.get("Content-Type", ""), r.read(2_000_000)
    except urllib.error.HTTPError as e:
        return e.code, url, e.headers.get("Content-Type", "") if e.headers else "", (e.read() or b"")[:50000]
    except Exception as e:
        return None, url, "", f"{type(e).__name__}: {e}".encode()


def probe(url):
    status, final, ctype, body = get(url)
    text = body.decode("utf-8", "replace")
    rec = {"url": url, "status": status, "final_url": final, "content_type": ctype, "bytes": len(body)}
    if status is None:
        rec["error"] = text[:300]
        return rec
    m = re.search(r"<title[^>]*>(.*?)</title>", text, re.S | re.I)
    rec["title"] = " ".join(m.group(1).split())[:120] if m else None
    found, seen = [], set()
    for u in ATTR.findall(text) + URL_IN_TEXT.findall(text):
        u = u.replace("&amp;", "&")
        if KEYWORDS.search(u) and u not in seen:
            seen.add(u)
            found.append(u)
    rec["links"] = found[:120]
    rec["agenda_file_links"] = len(re.findall(r"ViewFile/Agenda", text))
    rec["item_ids"] = sorted(set(HEX32.findall(text)))[:20]
    # context around vendor terms, e.g. the CivicClerk tenant name
    snips = []
    for term in ("civicclerk", "tenant", "arcgis", "mapbox", "leaflet", "openlayers", "esri"):
        for m in list(re.finditer(term, text, re.I))[:3]:
            snips.append(" ".join(text[max(0, m.start() - 160): m.end() + 240].split()))
    rec["snippets"] = snips[:12]
    scripts = [u.replace("&amp;", "&") for u in re.findall(r"<script[^>]+src=[\"']([^\"']+)", text, re.I)]
    rec["scripts"] = scripts[:30]
    if "/idm" in url or os.environ.get("DEEP"):
        from urllib.parse import urljoin
        endpoints = {}
        js_urls = list(scripts)
        js_urls += re.findall(r"(?:href|src)=[\"']([^\"']+\.js)[\"']", text, re.I)
        js_urls += re.findall(r"import\([\"']([^\"']+\.js)[\"']\)", text)
        seen_js = []
        for s in js_urls:
            su = urljoin(final, s)
            if su not in seen_js:
                seen_js.append(su)
        skip = re.compile(r"w3\.org|github\.com|reactjs|svelte\.dev|mozilla|google\.com/|schema\.org|apache\.org|npmjs|json-schema", re.I)
        for su in seen_js[:14]:
            st, _, _, js = get(su)
            if st != 200:
                continue
            jt = js.decode("utf-8", "replace")
            hits = {u for u in URL_IN_TEXT.findall(jt) if not skip.search(u)}
            hits |= {u for u in re.findall(r"[\"'](/[A-Za-z0-9_\-/.]*(?:api|rest|query|geojson|json|data)[A-Za-z0-9_\-/.?=&%]*)[\"']", jt)}
            fetches = [" ".join(jt[max(0, m.start() - 80): m.end() + 220].split()) for m in list(re.finditer(r"fetch\(", jt))[:6]]
            if hits or fetches:
                endpoints[su] = {"urls": sorted(hits)[:60], "fetch": fetches}
        rec["js_endpoints"] = endpoints
    if len(body) < 8000 and "html" in ctype:
        rec["raw"] = text
    rec["iframes"] = re.findall(r"<iframe[^>]+src=[\"']([^\"']+)", text, re.I)[:10]
    if "civicclerk" in url and text.lstrip().startswith("{"):
        try:
            evs = json.loads(text).get("value", [])
            rec["events_summary"] = [
                {k: e.get(k) for k in ("id", "eventName", "categoryName", "startDateTime", "agendaId",
                                        "agendaName", "hasAgenda", "isPublished", "publishedFiles", "eventLocation")}
                for e in evs]
        except Exception as ex:
            rec["events_summary_error"] = str(ex)
    if "morrisvillenc.gov/Government/Town-Council" in url:
        rec["agenda_ctx"] = [re.sub(r"\s+", " ", text[max(0, m.start() - 500): m.end() + 200]) for m in list(re.finditer(r"agendas/2026\d{4}a-packet", text))[:4]]
    if "morrisvillenc.gov/Events" in url or "Town-Calendar" in url:
        plain = " ".join(re.sub(r"<[^>]+>", " ", re.sub(r"(?s)<(script|style).*?</\1>", " ", text)).split())
        i = plain.find("Skip to main content")
        rec["text_mid"] = plain[i + 1800: i + 6500]
        rec["event_links"] = sorted(set(re.findall(r"/Events-directory/[^\"'<> ]+", text)))[:40]
    if "municodemeetings" in url:
        i = text.find("views-row")
        rec["mm_ctx"] = [re.sub(r"\s+", " ", text[max(0, m.start() - 300): m.end() + 700]) for m in list(re.finditer(r"MEET-|views-row", text))[:4]]
        rec["mm_pdfs"] = sorted(set(re.findall(r"""href=["']([^"']+)["']""", text)))[:80]
    if "dashboards" in url or ("content/items" in url and "/data" in url):
        rec["dash_layers"] = sorted(set(re.findall(r'https://[^"\\ ]*(?:FeatureServer|MapServer)[^"\\ ]*', text)))[:20]
        rec["dash_items"] = sorted(set(re.findall(r'"itemId":"([0-9a-f]{32})"', text)))[:20]
    if "agendas___minutes" in url:
        rec["agenda_scripts"] = [re.sub(r"\s+", " ", m.group(0))[:600] for m in re.finditer(r"(?is)<script(?![^>]*src)[^>]*>.*?</script>", text) if re.search(r"agenda|document|fetch|ajax|json", m.group(0), re.I)][:6]
        rec["agenda_ctx"] = [re.sub(r"\s+", " ", text[m.start() - 200: m.end() + 400]) for m in list(re.finditer(r"(?i)2026|Agenda Packet|\.pdf", text))[:4]]
    if "calendar.php" in url:
        rec["cal_ctx"] = sorted(set(re.findall(r"""["'`]([^"'`\s]*(?:\.ics|ical|calendar_events|events\.json|getEvents|/rss|feed)[^"'`\s]*)["'`]""", text, re.I)))[:30]
        rec["gfeed"] = [re.sub(r"\s+", " ", text[max(0, m.start() - 150): m.end() + 300]) for m in list(re.finditer(r"data-google-feed|google-calendar|calendar\.google|apiKey|googleCalendar", text))[:5]]
        rec["gids"] = sorted(set(re.findall(r"[A-Za-z0-9_.\-]+@(?:group\.calendar\.google\.com|gmail\.com)|AIza[0-9A-Za-z_\-]{30,}|https://[^\"' ]*calendar[^\"' ]*google[^\"' ]*", text)))[:10]
        rec["gcalls"] = re.findall(r"addGoogleFeed\([^)]*\)", text)[:5]
        rec["cal_inline"] = [re.sub(r"\s+", " ", text[m.start() - 200: m.end() + 400]) for m in list(re.finditer(r"revizeCalendar|calendarSource|eventSources|events:", text))[:4]]
    if "iqm2" in url.lower() and "Calendar.aspx" in url:
        rec["row_sample"] = [text[max(0, m.start() - 700): m.end() + 900] for m in list(re.finditer(r"Detail_Meeting\.aspx\?ID=", text))[:3]]
        rec["cancel_sample"] = [text[max(0, m.start() - 900): m.end() + 300] for m in list(re.finditer(r"Cancel", text))[:2]]
    if "rest/services" in url and "f=json" in url and text.lstrip().startswith("{"):
        try:
            svc = json.loads(text).get("services", [])
            rec["service_names"] = [f"{s['name']}|{s['type']}" for s in svc if any(
                k in s["name"].lower() for k in ("develop", "rezon", "plan", "permit", "case", "zoning", "sr_", "site", "subdiv", "annex"))]
        except Exception as ex:
            rec["service_names_error"] = str(ex)
    if "sharing/rest/search" in url and text.lstrip().startswith("{"):
        try:
            rec["search_hits"] = [f"{x['owner']}|{x['type']}|{x['title']}|{x.get('url') or x['id']}" for x in json.loads(text).get("results", [])]
        except Exception as ex:
            rec["search_error"] = str(ex)
    if "thrillshare" in url or "townofzebulon.org/documents" in url:
        rec["doc_pdfs"] = sorted(set(re.findall(r"https?:[^\"'\\ ]+?\.pdf", text)))[:25]
        rec["doc_ctx"] = [re.sub(r"\s+", " ", text[max(0, m.start() - 300): m.end() + 500]) for m in list(re.finditer(r"(?i)agenda", text[2000:]))[:3]]
        rec["doc_json"] = [m.group(0)[:300] for m in list(re.finditer(r'"(?:fileName|file_name|document_url|documentUrl|download_url)"\s*:\s*"[^"]+"', text))[:8]]
    if "/content/items/" in url and url.split("?")[0].endswith("/data"):
        rec["svc_urls"] = sorted(set(re.findall(r"https://[^\"'\\ ]*(?:rest/services|FeatureServer)[^\"'\\ ]*", text)))[:15]
        rec["item_ids"] = sorted(set(re.findall(r'"(?:itemId|webmap)":"([0-9a-f]{32})"', text)))[:10]
        rec["item_titles"] = re.findall(r'"title":"([^"]{3,80})"', text)[:15]
    if "civicweb.net" in url:
        flat = " ".join(re.sub(r"<[^>]+>", " ", re.sub(r"(?s)<(script|style).*?</\1>", " ", text)).split())
        rec["cw_text"] = flat[flat.find("Meetings") if "TypeList" in url else 700:][:3000]
        rec["cw_links"] = sorted(set(re.findall(r'href="([^"]*(?:document|Document|FileDownload|\.pdf)[^"]*)"', text)))[:20]
    if "GetCalendarMeetings" in url and text.lstrip().startswith("{"):
        try:
            ms = json.loads(text)["d"]
            rec["escribe_sample"] = [{k: m.get(k) for k in ("MeetingName", "StartDate", "HasAgenda", "MeetingDocumentLink", "Url")}
                                     for m in ms if m.get("HasAgenda") or m.get("MeetingDocumentLink")][:6]
            rec["escribe_types"] = sorted({m["MeetingType"] for m in ms})
            rec["escribe_dates"] = sorted(f"{m['StartDate'][:10]} {m['MeetingType'][:40]}" for m in ms)
            rec["escribe_total"] = len(ms)
        except Exception as ex:
            rec["escribe_error"] = str(ex)
    if "json" in ctype or text.lstrip().startswith(("{", "[")):
        rec["json_head"] = text[:9000 if "FeatureServer" in url else 3000]
    elif "calendar" in ctype or text.startswith("BEGIN:VCALENDAR"):
        rec["ics_head"] = text[:1500]
    else:
        rec["text_head"] = " ".join(re.sub(r"<[^>]+>", " ", re.sub(r"(?s)<(script|style).*?</\1>", " ", text)).split())[:800]
    return rec


def main():
    slug, urls = sys.argv[1], sys.argv[2:]
    out = [probe(u) for u in urls]
    p = Path(__file__).parent / "data" / "probe"
    p.mkdir(parents=True, exist_ok=True)
    (p / f"{slug}.json").write_text(json.dumps(out, indent=2)[:600000])
    for r in out:
        print(r["status"], r["url"], "->", r.get("final_url") if r.get("final_url") != r["url"] else "", f"links={len(r.get('links', []))}")


if __name__ == "__main__":
    main()
