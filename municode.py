"""Municode Meetings portals (e.g. hillsborough-nc.municodemeetings.com): one table of meetings with date,
title, agenda PDF (MEET-Agenda-<guid>.pdf) and packet PDF links."""
import html
import re
from datetime import date

ROW_RE = re.compile(r'(?is)<tr[^>]*>(.*?)</tr>')
DATE_RE = re.compile(r'content="(\d{4}-\d{2}-\d{2})T(\d{2}):(\d{2})')
TITLE_RE = re.compile(r'(?is)views-field-title[^>]*>(.*?)</td>')
AGENDA_RE = re.compile(r'(?is)views-field-field-agendas.*?</td>')
PACKET_RE = re.compile(r'(?is)views-field-field-packets.*?</td>')
PDF_RE = re.compile(r'href="([^"]+MEET-(?:Agenda|Packet)-[0-9a-f]+\.pdf)"', re.I)
HTML_RE = re.compile(r'href="([^"]+adaHtmlDocument[^"]+)"', re.I)


def clean(s):
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", s)).split())


def listings(page, portal):
    out, seen = [], set()
    for row in ROW_RE.findall(page):
        d, t = DATE_RE.search(row), TITLE_RE.search(row)
        if not d or not t:
            continue
        title = clean(t.group(1))
        ag = AGENDA_RE.search(row)
        pk = PACKET_RE.search(row)
        agenda = PDF_RE.search(ag.group(0)) if ag else None
        packet = PDF_RE.search(pk.group(0)) if pk else None
        file_url = html.unescape((agenda or packet).group(1)) if (agenda or packet) else None
        key = (d.group(1), title)
        if key in seen:
            continue
        seen.add(key)
        rec = {"id": "mm" + re.sub(r"\W+", "", f"{d.group(1)}{title}".lower())[:48], "board": re.sub(r"(?i)\s+(regular|special|work session|joint|budget|public hearing|annual|retreat)\b.*$", "", title) or title,
               "meeting_date": d.group(1), "time": f"{d.group(2)}:{d.group(3)}", "title": title,
               "url": file_url or portal + "/", "canceled": bool(re.match(r"(?i)\s*cancel", title))}
        if file_url:
            rec["file_url"] = file_url
        if packet and agenda:
            rec["alt_url"] = html.unescape(packet.group(1))
        out.append(rec)
    return out


def upcoming(items, today):
    return sorted(({"date": a["meeting_date"], "time": a.get("time"), "title": a["title"], "board": a["board"],
                    "url": a["url"], "canceled": a["canceled"]} for a in items if a["meeting_date"] >= today.isoformat()),
                  key=lambda m: (m["date"], m["time"] or ""))
