import unittest
from datetime import timezone, datetime, date

import apexmap
import carymap
import wakeforest
import wendellmap
import knightdalemap
import zebulonmap
import rolesvillemap
import carrboromap
import chapelhillmap
import municode
import claytonmap
import boardbook
import civicweb
import pdflist
import durhammap
import civicplusrss
import legistar
import opencities
import raleighmap
import civicclerk
import iqm2
import escribe
import garnermap
import devmap
import hollymap
import render
import scrape

LISTING = """
<html><body>
<h2>Planning Board</h2>
<table>
<tr><td><a href="/AgendaCenter/ViewFile/Agenda/_12152025-1111">Dec 15, 2025 Agenda</a></td>
    <td><a href="/AgendaCenter/ViewFile/Minutes/_12152025-1112">Minutes</a></td></tr>
<tr><td><a href="/AgendaCenter/ViewFile/Agenda/_01192026-1120?html=true">Jan 19, 2026</a></td></tr>
</table>
<h2>Board of Commissioners</h2>
<a href="/AgendaCenter/ViewFile/Agenda/_12072026-2000">Dec 7, 2026</a>
<h2>Parks Committee</h2>
<a href="/AgendaCenter/ViewFile/Agenda/_12102026-3000">Dec 10, 2026</a>
</body></html>
"""

AGENDA_TEXT = """
7. Public Hearings
   a. REZ 2026-07  Envision Homes LLC requests rezoning of 48.81 acres located at
      7151 Sunset Lake Road from RA to R-10 Conditional.
   b. REZ2025‑13 tabled at petitioner request.
   c. SUP 2026-3  Special use permit for an in-home daycare at 412 N. Main Street.
Fiscal year 2026-27 budget is not a case.
Later: REZ 2026-07 staff recommends approval.
"""


# Item lines copied from the town's real 7/20/2026 Planning Board agenda.
REAL_TEXT = """
4. Zoning Map Amendments
4.A: Zoning Map Amendment - Wayne Mauldin, Mauldin Watkins Surveying - 210 S West Street - PIN 0656867994 - REZ-2026-10
4.B: Zoning Map Amendment - Mauldin-Watkins Surveying, PA - 417 & 419 Raleigh Street - PIN 0666173158 & 0666174128 - REZ-2026-11
4.C: Zoning Map Amendment & Land Use Plan Amendment - Sampson-Bladen Oil Company, Inc -
     2201, 2205 & a portion of 2221 Piney Grove Wilbon Road -
     PINs 0647825346, 0647825183, & a portion of 0647725066 - REZ-2026-12
4.D: Zoning Map Amendment - M/I Homes of Raleigh, LLC - 0, 6921 & a portion of 6823 Sunset Lake Road -
     PINs 0667674582, 0667681140 & a portion of 0667589880 - REZ-2025-18
5. Adjournment
"""


class RealFormat(unittest.TestCase):
    def test_fuquay_varina_layout(self):
        items = {i["case"]: i for i in scrape.extract_items(REAL_TEXT)}
        self.assertEqual(sorted(items), ["REZ 2025-18", "REZ 2026-10", "REZ 2026-11", "REZ 2026-12"])
        self.assertEqual(items["REZ 2026-10"]["address"], "210 S West Street")
        self.assertEqual(items["REZ 2026-10"]["pins"], ["0656867994"])
        self.assertEqual(items["REZ 2026-11"]["address"], "419 Raleigh Street")
        self.assertEqual(items["REZ 2026-11"]["pins"], ["0666173158", "0666174128"])
        self.assertEqual(items["REZ 2026-12"]["address"], "2221 Piney Grove Wilbon Road")
        self.assertEqual(len(items["REZ 2026-12"]["pins"]), 3)
        self.assertEqual(items["REZ 2025-18"]["address"], "6823 Sunset Lake Road")
        # no item may carry another item's PINs
        self.assertNotIn("0647825346", items["REZ 2025-18"]["pins"])


class Parsing(unittest.TestCase):
    def test_listing(self):
        got = scrape.parse_listing(LISTING, "https://x.org/AgendaCenter")
        self.assertEqual([a["id"] for a in got], ["1111", "1120", "2000", "3000"])  # minutes skipped
        self.assertEqual(got[0]["board"], "Planning Board")
        self.assertEqual(got[0]["meeting_date"], "2025-12-15")
        self.assertEqual(got[1]["url"], "https://x.org/AgendaCenter/ViewFile/Agenda/_01192026-1120")
        self.assertEqual(got[2]["board"], "Board of Commissioners")

    def test_date_headings_do_not_replace_board(self):
        html_ = ('<h2>Planning Board</h2><h3>Nov 16, 2026 \u2014 Posted Nov 13, 2026 3:01 PM</h3>'
                 '<a href="/AgendaCenter/ViewFile/Agenda/_11162026-593">Planning Board Regular Meeting Agenda (PDF)</a>')
        got = scrape.parse_listing(html_, "https://x.org/AgendaCenter")
        self.assertEqual(got[0]["board"], "Planning Board")

    def test_board_filter(self):
        wanted = ["Planning Board", "Board of Commissioners"]
        self.assertTrue(scrape.board_wanted("Planning Board", wanted))
        self.assertFalse(scrape.board_wanted("Parks Committee", wanted))
        self.assertTrue(scrape.board_wanted("", wanted))  # unknown board is kept

    def test_items(self):
        items = {i["case"]: i for i in scrape.extract_items(AGENDA_TEXT)}
        self.assertEqual(sorted(items), ["REZ 2025-13", "REZ 2026-07", "SUP 2026-03"])
        self.assertEqual(items["REZ 2026-07"]["address"], "7151 Sunset Lake Road")
        self.assertEqual(items["REZ 2026-07"]["acres"], "48.81")
        self.assertEqual(items["SUP 2026-03"]["address"], "412 N. Main Street")
        self.assertIsNone(items["REZ 2025-13"]["address"])


class Diffing(unittest.TestCase):
    def setUp(self):
        self.listings = scrape.parse_listing(LISTING, "https://x.org/AgendaCenter")
        self.fetch = lambda url: b"pdf"
        self.text = lambda b: AGENDA_TEXT

    def test_first_run_is_baseline_then_only_new_items_flag(self):
        state = {"baseline": True, "agendas": {}}
        today = date(2026, 12, 1)
        new = scrape.update(state, self.listings[:2], today, self.fetch, self.text)
        self.assertEqual(len(new), 2)
        self.assertTrue(all(a["baseline"] for a in new))

        # same listing again -> nothing new
        self.assertEqual(scrape.update(state, self.listings[:2], today, self.fetch, self.text), [])

        # a new agenda appears -> exactly one new, not baseline
        new = scrape.update(state, self.listings, today, self.fetch, self.text)
        self.assertEqual([a["id"] for a in new], ["2000", "3000"])
        self.assertFalse(new[0]["baseline"])

    def test_failed_download_is_retried_next_run(self):
        state = {"baseline": True, "agendas": {}}
        boom = lambda url: (_ for _ in ()).throw(OSError("nope"))
        self.assertEqual(scrape.update(state, self.listings, date(2026, 12, 1), boom, self.text), [])
        self.assertEqual(state["agendas"], {})
        new = scrape.update(state, self.listings, date(2026, 12, 1), self.fetch, self.text)
        self.assertEqual(len(new), 4)

    def test_page_groups_by_project_and_flags_new(self):
        state = {"baseline": True, "agendas": {}}
        scrape.update(state, self.listings[:1], date(2026, 11, 1), self.fetch, self.text)  # baseline
        scrape.update(state, self.listings[2:], date(2026, 12, 1), self.fetch, self.text)  # new
        page = scrape.render_page(state, date(2026, 12, 1))
        # same case appears on 3 agendas but is shown as ONE card
        self.assertEqual(page.count('<article class="card"'), 3)
        self.assertEqual(page.count("7151 Sunset Lake Road</h3>"), 1)
        self.assertIn("Upcoming meetings", page)
        self.assertIn("Rezoning", page)
        self.assertIn("google.com/maps", page)
        self.assertIn(">New</span>", page)  # seen for the first time this week
        self.assertIn("Dec 15, 2025", page)  # appearance history is kept



ICS = """BEGIN:VCALENDAR
BEGIN:VEVENT
SUMMARY:Town Board Meeting
DTSTART;TZID=America/New_York:20261207T190000
LOCATION:John W. Byrne Municipal Building
URL:https://www.fuquay-varina.org/Calendar.aspx?EID=9395
END:VEVENT
BEGIN:VEVENT
SUMMARY:Planning Board
  Meeting
DTSTART:20261222T230000Z
END:VEVENT
BEGIN:VEVENT
SUMMARY:Christmas Parade
DTSTART:20261206T160000
END:VEVENT
BEGIN:VEVENT
SUMMARY:Board of Adjustment Meeting
DTSTART;VALUE=DATE:20261214
END:VEVENT
BEGIN:VEVENT
SUMMARY:Town Board Meeting
DTSTART:20261101T190000
END:VEVENT
END:VCALENDAR"""

MONTH_HTML = (
    '<td><a href="/Calendar.aspx?EID=9395&amp;month=12&amp;year=2026&amp;day=7&amp;calType=0">Town Board Meeting</a></td>'
    '<td><a href="/Calendar.aspx?EID=9435&amp;month=12&amp;year=2026&amp;day=14&amp;calType=0"><span>Board of Adjustment</span> Meeting</a></td>'
    '<td><a href="/Calendar.aspx?EID=9447&amp;month=12&amp;year=2026&amp;day=3&amp;calType=0">Town Tree Lighting</a></td>')


class Calendar(unittest.TestCase):
    def test_parse_ics(self):
        ev = {e["title"] + e["date"]: e for e in scrape.parse_ics(ICS)}
        tb = ev["Town Board Meeting2026-12-07"]
        self.assertEqual((tb["time"], tb["location"]), ("19:00", "John W. Byrne Municipal Building"))
        pb = ev["Planning Board Meeting2026-12-22"]  # folded line rejoined; 23:00Z -> 6 pm Eastern
        self.assertEqual(pb["time"], "18:00")
        self.assertIsNone(ev["Board of Adjustment Meeting2026-12-14"]["time"])  # all-day

    def test_collect_meetings_filters_boards_and_past(self):
        cfg = {"base": "https://x.org", "calendar_urls": ["/a.ics"]}
        got = scrape.collect_meetings(cfg, date(2026, 12, 1), lambda u: ICS.encode())
        self.assertEqual([(m["date"], m["board"]) for m in got],
                         [("2026-12-07", "Town Board"), ("2026-12-14", "Board of Adjustment"),
                          ("2026-12-22", "Planning Board")])

    def test_html_fallback(self):
        cfg = {"base": "https://x.org", "calendar_urls": ["/calendar.aspx"]}
        got = scrape.collect_meetings(cfg, date(2026, 12, 1), lambda u: MONTH_HTML.encode())
        self.assertEqual([(m["date"], m["board"]) for m in got],
                         [("2026-12-07", "Town Board"), ("2026-12-14", "Board of Adjustment")])
        self.assertTrue(got[0]["url"].startswith("https://x.org/Calendar.aspx?EID=9395"))

    def test_failed_calendar_is_not_fatal(self):
        def boom(u):
            raise OSError("down")
        cfg = {"base": "https://x.org", "calendar_urls": ["/a.ics"]}
        self.assertEqual(scrape.collect_meetings(cfg, date(2026, 12, 1), boom), [])

    def test_upcoming_cards(self):
        state = {"baseline": False, "agendas": {}, "meetings": scrape.collect_meetings(
            {"base": "https://x.org", "calendar_urls": ["/a.ics"]}, date(2026, 12, 1), lambda u: ICS.encode())}
        scrape.update(state, [{"id": "9", "board": "Board of Commissioners", "meeting_date": "2026-12-07",
                               "title": "t", "url": "https://x.org/a9"}], date(2026, 12, 1),
                      lambda u: b"", lambda b: AGENDA_TEXT)
        page = scrape.render_page(state, date(2026, 12, 1))
        self.assertEqual(page.count('class="meeting"'), 3)
        self.assertIn("7:00 PM", page)
        self.assertIn("Agenda posted", page)       # Dec 7 has its agenda
        self.assertIn("Agenda due by Fri Dec 18", page)  # Tue Dec 22 -> Friday before
        self.assertIn("Agenda due by Fri Dec 11", page)  # Mon Dec 14


class DevMap(unittest.TestCase):
    ROW = {"objectid": 16, "project_name": "Crown Village", "development_type": "Residential",
           "development_status": "Under Construction", "development_description": "Homes underway.",
           "lots": "10 Single-Family", "mf_units": "-", "non_res_sq_ft": "-",
           "lon_x_inside": -78.866, "lat_y_inside": 35.572, "date_construction_start": 1749513600000}

    def test_normalize(self):
        p = devmap.normalize(self.ROW)
        self.assertEqual((p["name"], p["status"], p["mf_units"]), ("Crown Village", "Under Construction", None))
        self.assertEqual(p["dates"]["construction_start"], "2025-06-10")
        self.assertIsNone(p["dates"]["approved"])

    def test_baseline_then_new_and_status_change(self):
        a = [devmap.normalize(self.ROW)]
        merged, ev = devmap.merge({}, a, date(2026, 12, 1))
        self.assertEqual(ev, [])  # first pull is a baseline
        self.assertTrue(merged["crown village"]["baseline"])

        row2 = dict(self.ROW, development_status="Completed")
        new = dict(self.ROW, objectid=17, project_name="Big Box Store", development_type="Non-Residential",
                   development_status="Proposed")
        merged2, ev = devmap.merge(merged, [devmap.normalize(row2), devmap.normalize(new)], date(2026, 12, 8))
        kinds = {(e["kind"], e["name"]) for e in ev}
        self.assertEqual(kinds, {("status", "Crown Village"), ("new", "Big Box Store")})
        cv = merged2["crown village"]
        self.assertEqual((cv["previous_status"], cv["status_changed"]), ("Under Construction", "2026-12-08"))
        self.assertFalse(merged2["big box store"]["baseline"])

    def test_fetch_rejects_bad_response(self):
        with self.assertRaises(RuntimeError):
            devmap.fetch_projects(lambda u: {"error": {"code": 400}})
        got = devmap.fetch_projects(lambda u: {"features": [{"attributes": self.ROW}, {"attributes": {}}]})
        self.assertEqual(len(got), 1)  # nameless rows dropped


class DevRender(unittest.TestCase):
    def proj(self, **kw):
        base = {"name": "Test Store", "type": "Non-Residential", "status": "Proposed", "link": None,
                "description": "A site plan is in review.", "lots": None, "mf_units": None,
                "non_res_sq_ft": "13614", "lat": 35.5, "lon": -78.8, "master_plan": None,
                "dates": {"proposed": "2026-05-12", "approved": None, "construction_start": None, "completed": None},
                "first_seen": "2026-12-01", "baseline": True, "status_changed": None, "previous_status": None}
        base.update(kw)
        return base

    def test_effective_status_and_placeholder_dates(self):
        import render
        p = self.proj(status="Approved", dates={"proposed": "2025-06-10", "approved": "2026-05-14",
                                                "construction_start": None, "completed": "2026-11-18"})
        self.assertEqual(render.effective_status(p), "completed")
        self.assertEqual(render.effective_status(self.proj()), "proposed")
        self.assertIsNone(render.real_date("2025-06-10"))  # the town's placeholder
        self.assertEqual(render.fmt_area("1,431,817.2 SF"), "1,431,817 sq ft")
        self.assertEqual(render.fmt_area("13614"), "13,614 sq ft")
        self.assertIsNone(render.fmt_area("-"))

    def test_business_section_renders_stepper_and_badges(self):
        state = {"agendas": {}, "meetings": [], "projects": {
            "a": self.proj(),
            "b": self.proj(name="Moved Store", status="Under Construction", baseline=False,
                           status_changed="2026-11-28", previous_status="Approved"),
            "c": self.proj(name="New Homes", type="Residential")}}
        page = scrape.render_page(state, date(2026, 12, 1))
        self.assertIn("Businesses &amp; commercial projects", page)
        self.assertIn("Homes &amp; neighborhoods", page)
        self.assertEqual(page.count('<ol class="stages">'), 3)
        self.assertIn("Moved to Building now", page)
        self.assertIn("moved from Approved to Under Construction", page)  # recent-changes box
        self.assertIn("13,614 sq ft", page)
        self.assertIn("All (2)", page)           # two business projects, homes excluded
        self.assertIn("In review (1)", page)
        self.assertIn("Building now (1)", page)


# Shapes copied from Holly Springs' real CivicClerk and ArcGIS responses.
CC_EVENTS = [
    {"id": 1, "eventName": "Town Council Business Meeting", "categoryName": "Town Council", "isPublished": "Published",
     "startDateTime": "2026-12-15T19:00:00Z", "agendaName": "December 15, 2026 Town Council Meeting", "publishedFiles": []},
    {"id": 2, "eventName": "Planning Board", "categoryName": "Planning Board", "isPublished": "Published",
     "startDateTime": "2026-11-18T19:00:00Z", "agendaName": "November 18, 2026 Planning Board Meeting",
     "publishedFiles": [{"fileId": 3274, "type": "Agenda", "name": "Agenda"},
                        {"fileId": 3275, "type": "Agenda Packet", "name": "Packet"}]},
    {"id": 3, "eventName": "Board of Adjustment", "categoryName": "Board of Adjustment", "isPublished": "Published",
     "startDateTime": "2026-12-07T18:30:00Z", "agendaName": "December 7, 2026 Board of Adjustment Meeting | Canceled",
     "publishedFiles": []},
    {"id": 4, "eventName": "One Time Event", "categoryName": "Tree Advisory Committee", "isPublished": "Published",
     "startDateTime": "2026-12-20T18:00:00Z", "publishedFiles": [{"fileId": 9, "type": "Agenda"}]},
]


class CivicClerk(unittest.TestCase):
    cats = ["Town Council", "Planning Board", "Board of Adjustment"]

    def test_listings_only_posted_agendas_of_wanted_boards(self):
        got = civicclerk.listings(CC_EVENTS, "hollyspringsnc", self.cats)
        self.assertEqual([a["id"] for a in got], ["cc2"])
        a = got[0]
        self.assertEqual((a["board"], a["meeting_date"]), ("Planning Board", "2026-11-18"))
        self.assertIn("fileId=3274", a["file_url"])        # the Agenda, not the packet
        self.assertEqual(a["url"], "https://hollyspringsnc.portal.civicclerk.com/event/2/files/agenda/3274")

    def test_meetings_keep_wall_clock_time_and_flag_canceled(self):
        got = civicclerk.meetings(CC_EVENTS, "hollyspringsnc", self.cats, date(2026, 12, 1))
        self.assertEqual([(m["date"], m["time"], m["canceled"]) for m in got],
                         [("2026-12-07", "18:30", True), ("2026-12-15", "19:00", False)])

    def test_fetch_events_pages_and_rejects_bad_response(self):
        pages = [{"value": [{"id": i} for i in range(100)]}, {"value": [{"id": 999}]}, {"value": []}]
        urls = []
        def fake(u):
            urls.append(u)
            return pages[len(urls) - 1]
        self.assertEqual(len(civicclerk.fetch_events("t", date(2026, 1, 1), date(2026, 6, 1), fake)), 101)
        self.assertIn("%24" not in urls[0] and "$filter=", urls[0])
        with self.assertRaises(RuntimeError):
            civicclerk.fetch_events("t", date(2026, 1, 1), date(2026, 6, 1), lambda u: {"error": 1})


L0 = [
    {"attributes": {"OBJECTID": 1, "Project_Number": "17-DO-01", "Name": "Bridgeberry III",
                    "Description": "Development Options Subdivision for 158 lots.", "Status": "Under Construction",
                    "Status_Date": 1493769600000, "Documentation": "https://x.gov/DocumentCenter/View/1"},
     "geometry": {"rings": [[[-78.8, 35.6], [-78.7, 35.6], [-78.7, 35.7], [-78.8, 35.7]]]}},
    {"attributes": {"OBJECTID": 7, "Project_Number": "15-MAS-04-A04", "Name": "Collins Park",
                    "Description": "Commercial Subdivision.", "Status": "Under Construction", "Status_Date": None}},
    {"attributes": {"OBJECTID": 9, "Project_Number": "25-DP-02", "Name": "Odd One", "Description": "Cell tower.",
                    "Status": "On Hold"}},
]
L4 = [{"attributes": {"OBJECTID": 431, "Location": "Courtyards at Holly Grove", "Public_Hea": "Public Hearing Pending",
                      "Status": "Proposed", "Annexation": "A25-06", "Acreage": "39.9"},
       "geometry": {"x": -78.75, "y": 35.65}}]
L5 = [{"attributes": {"Project_Number": "25-REZ-05", "Name": "Daventry", "Public_Hearing_Date": 1797465600000}},   # 2026-12-17
      {"attributes": {"Project_Number": "17-DO-01", "Name": "Bridgeberry III", "Public_Hearing_Date": 1797465600000}},
      {"attributes": {"Project_Number": "25-REZ-01", "Name": "Old Hearing", "Public_Hearing_Date": 1700000000000}}]  # 2023


class HollyMap(unittest.TestCase):
    def fetch(self, url):
        layer = url.split("FeatureServer/")[1][0]
        return {"features": {"0": L0, "4": L4, "5": L5}[layer]}

    def test_classify_and_status(self):
        self.assertEqual(hollymap.classify("Commercial Subdivision.")[0], "business")
        self.assertEqual(hollymap.classify("Single Family subdivisions 221 lots.")[0], "homes")
        self.assertEqual(hollymap.classify("Cell tower.")[0], "other")
        self.assertEqual(hollymap.canon_status("under construction"), "Under Construction")
        self.assertEqual(hollymap.canon_status("Under Review"), "Proposed")

    def test_projects(self):
        ps = {p["number"]: p for p in hollymap.fetch_projects(date(2026, 12, 1), self.fetch)}
        b = ps["17-DO-01"]
        self.assertEqual((b["group"], b["status"], b["hearing_date"]), ("homes", "Under Construction", "2026-12-17"))
        self.assertEqual(b["dates"]["construction_start"], "2017-05-03")   # Status_Date lands on the matching stage
        self.assertEqual((b["lat"], b["lon"]), (35.65, -78.75))            # bbox center of the polygon
        self.assertEqual(ps["15-MAS-04-A04"]["group"], "business")
        self.assertEqual(ps["25-DP-02"]["status"], "On Hold")              # unknown statuses pass through
        # a hearing for a project not on layer 0 becomes its own card; stale hearings are dropped
        self.assertEqual((ps["25-REZ-05"]["kind"], ps["25-REZ-05"]["hearing_date"]), ("Rezoning", "2026-12-17"))
        self.assertNotIn("25-REZ-01", ps)
        self.assertEqual(ps["A25-06"]["group"], "other")
        self.assertIn("39.9 acres", ps["A25-06"]["description"])

    def test_merge_keys_by_project_number(self):
        a = hollymap.fetch_projects(date(2026, 12, 1), self.fetch)
        merged, ev = devmap.merge({}, a, date(2026, 12, 1))
        self.assertIn("pn:17-do-01", merged)
        self.assertEqual(ev, [])


class HollyAgendaText(unittest.TestCase):
    def test_extract_holly_springs_case_numbers(self):
        text = """
4. Public Hearings
   a. 25-REZ-08  2420 Avent Ferry Road - request to rezone 12.5 acres from R-10 to Commercial.
   b. Annexation A25-06 Courtyards at Holly Grove, 39.9 acres at 5100 Piney Grove Wilbon Road.
5. Adjourn
"""
        items = {i["case"]: i for i in scrape.extract_items(text)}
        self.assertEqual(sorted(items), ["25-REZ-08", "A25-06"])
        self.assertEqual(items["25-REZ-08"]["address"], "2420 Avent Ferry Road")
        self.assertEqual(items["25-REZ-08"]["acres"], "12.5")
        self.assertEqual(items["A25-06"]["address"], "5100 Piney Grove Wilbon Road")

    def test_plain_text_files_are_not_sent_to_pdftotext(self):
        self.assertEqual(scrape.pdf_text(b"25-REZ-08 hello"), "25-REZ-08 hello")


class TwoTowns(unittest.TestCase):
    def setUp(self):
        self.t = scrape.load_town("holly-springs")
        render.set_town(self.t["name"], self.t["display"])

    def tearDown(self):
        render.set_town("Fuquay-Varina", None)

    def test_holly_page_uses_its_own_names_and_sections(self):
        a = hollymap.fetch_projects(date(2026, 12, 1), HollyMap().fetch)
        merged, _ = devmap.merge({}, a, date(2026, 12, 1))
        meetings = [{"date": "2026-12-07", "time": "18:30", "board": "Board of Adjustment", "canceled": True, "url": "u"},
                    {"date": "2026-12-15", "time": "19:00", "board": "Town Council", "canceled": False, "url": "u2"}]
        page = scrape.render_page({"agendas": {}, "meetings": meetings, "projects": merged}, date(2026, 12, 1))
        for needle in ("Holly Springs", "Town Council", "Annexations &amp; other requests", "Canceled",
                       "6:30 PM", "Agenda not posted yet", "Interactive Development Map", "15-MAS-04-A04",
                       "Public hearing Dec 17, 2026", "Project documents"):
            self.assertIn(needle, page)
        self.assertNotIn("Fuquay", page)
        self.assertNotIn("Agenda due by", page)   # Holly Springs has no fixed posting day
        self.assertEqual(self.t["agendas"]["type"], "civicclerk")

    def test_landing_page(self):
        idx = render.render_index([{"slug": "holly-springs", "name": "Holly Springs", "business": 12, "building": 5,
                                   "meetings": 3, "agenda_items": 9}], date(2026, 12, 1))
        self.assertIn('href="holly-springs/"', idx)
        self.assertIn("12 business projects", idx)


APEX = [
    {"attributes": {"FID": 1, "Name": "Security Self Storage", "Type": "Non-Residential", "Status": "Approved",
                    "More_Info": "https://www.apexnc.org/DocumentCenter/View/54481", "Submittal_Date": 1460000000000,
                    "Action_Date": 1470096000000, "Action_Taken": "Town Council Approved", "Planner": "A. Bunce"},
     "geometry": {"rings": [[[-78.9, 35.7], [-78.8, 35.7], [-78.8, 35.8]]]}},
    {"attributes": {"FID": 2, "Name": "Greenmoor Phase 3", "Type": "Residential", "Status": "Under Construction"}},
    {"attributes": {"FID": 3, "Name": "Civic Lot", "Type": "Public", "Status": "Under Study"}},
    {"attributes": {"FID": 4, "Name": "Plaza", "Type": "Mixed-Use", "Status": "Proposed"}},
]


class ApexMap(unittest.TestCase):
    def test_records(self):
        ps = {p["name"]: p for p in apexmap.fetch_projects(lambda u: {"features": APEX})}
        s = ps["Security Self Storage"]
        self.assertEqual((s["group"], s["status"], s["dates"]["approved"]), ("business", "Approved", "2016-08-02"))
        self.assertIn("Town Council Approved", s["description"])
        self.assertEqual(s["lat"], 35.75)
        self.assertEqual(ps["Greenmoor Phase 3"]["group"], "homes")
        self.assertEqual((ps["Civic Lot"]["group"], ps["Civic Lot"]["status"]), ("other", "Proposed"))
        self.assertEqual(ps["Plaza"]["group"], "business")

    def test_apex_meeting_card_links_to_agenda_site(self):
        t = scrape.load_town("apex")
        render.set_town(t["name"], t["display"])
        try:
            page = scrape.render_page({"agendas": {}, "projects": {}, "meetings": [
                {"date": "2026-12-08", "time": "18:00", "board": "Town Council", "url": None}]}, date(2026, 12, 1))
        finally:
            render.set_town("Fuquay-Varina", None)
        self.assertIn("Agenda on the town", page)
        self.assertIn("meetings.municode.com", page)
        self.assertNotIn("Fuquay", page)

ES = [
    {"ID": "a1", "MeetingType": "Planning Commission", "MeetingName": "Planning Commission", "StartDate": "2026/12/14 19:00:19",
     "HasAgenda": True, "MeetingDocumentLink": [
         {"Type": "AgendaCover", "Title": "Agenda (PDF)", "Url": "/FileStream.ashx?DocumentId=5206"},
         {"Type": "Minutes", "Title": "Minutes", "Url": "/FileStream.ashx?DocumentId=9"}]},
    {"ID": "a2", "MeetingType": "Board of Adjustment - CANCELED", "MeetingName": "Board of Adjustment", "StartDate": "2026/12/17 19:00:00",
     "MeetingDocumentLink": []},
    {"ID": "a3", "MeetingType": "Town Council Regular Meeting", "MeetingName": "Town Council Regular Meeting",
     "StartDate": "2026/11/03 18:00:56", "MeetingDocumentLink": [{"Type": "AgendaCover", "Title": "Agenda (PDF)", "Url": "/FileStream.ashx?DocumentId=4682"}]},
    {"ID": "a4", "MeetingType": "Parks, Recreation &amp; Cultural Resources Advisory Committee", "StartDate": "2026/12/20 18:00:00",
     "MeetingDocumentLink": []},
]
GARNER = ["Town Council", "Planning Commission", "Board of Adjustment"]
B = "https://p.example.com"


class Escribe(unittest.TestCase):
    def test_listings_and_upcoming(self):
        ls = escribe.listings(ES, B, GARNER)
        self.assertEqual([(a["id"], a["board"], a["meeting_date"], a["url"]) for a in ls],
                         [("esa1", "Planning Commission", "2026-12-14", B + "/FileStream.ashx?DocumentId=5206"),
                          ("esa3", "Town Council Regular Meeting", "2026-11-03", B + "/FileStream.ashx?DocumentId=4682")])
        up = escribe.upcoming(ES, B, GARNER, date(2026, 12, 1))
        self.assertEqual([(m["date"], m["time"], m["board"] if "board" in m else m["title"], m["canceled"]) for m in up],
                         [("2026-12-14", "19:00", "Planning Commission", False),
                          ("2026-12-17", "19:00", "Board of Adjustment", True)])

    def test_fetch_meetings_rejects_bad_response(self):
        self.assertEqual(escribe.fetch_meetings(B, date(2026, 1, 1), date(2026, 2, 1), lambda u, b: {"d": [1]}), [1])
        with self.assertRaises(RuntimeError):
            escribe.fetch_meetings(B, date(2026, 1, 1), date(2026, 2, 1), lambda u, b: {"x": 1})


class GarnerMap(unittest.TestCase):
    def test_records(self):
        feats = [
            {"attributes": {"OBJECTID": 9, "Proj_Name": "Georgia's Landing", "Phase": "Under Construction", "Type": "Residential",
                            "Use_": "Single-family subdivision", "TotalUnits": 120, "COs": 30, "CaseNumber": "SD-22-05",
                            "FirstAdded": 1600000000000, "LastUpdated": "2026-10-02"},
             "geometry": {"rings": [[[-78.6, 35.7], [-78.5, 35.7], [-78.5, 35.8]]]}},
            {"attributes": {"OBJECTID": 10, "Proj_Name": "Shops", "Phase": "Application in Progress", "Type": "Commercial"}},
            {"attributes": {"OBJECTID": 11, "Proj_Name": "Church", "Phase": "Recently Approved", "Type": "Institutional",
                            "LastUpdated": "2026-11-15"}},
        ]
        ps = {p["name"]: p for p in garnermap.fetch_projects(lambda u: {"features": feats})}
        g = ps["Georgia's Landing"]
        self.assertEqual((g["group"], g["status"], g["number"], g["lots"]), ("homes", "Under Construction", "SD-22-05", 120))
        self.assertEqual(g["dates"]["construction_start"], "2026-10-02")
        self.assertIn("30 of 120 homes finished", g["description"])
        self.assertEqual((ps["Shops"]["group"], ps["Shops"]["status"]), ("business", "Proposed"))
        self.assertEqual((ps["Church"]["status"], ps["Church"]["dates"]["approved"]), ("Approved", "2026-11-15"))

    def test_garner_case_numbers_in_agenda_text(self):
        text = "5. Public Hearings\n  a. CZ-MP-25-03 Rezoning of 12.4 acres at 1200 Vandora Springs Road\n  b. SUP-26-01 Cell tower\n"
        self.assertEqual(sorted(i["case"] for i in scrape.extract_items(text)), ["CZ-MP-25-03", "SUP-26-01"])

IQ = """<div class="Row MonthHeader">December, 2026</div>
<div class="Row MeetingRow" id="divRow"><div class="RowTop"><div class="RowIcon"><a href="javascript:void(0);"><img title="TUESDAY, DECEMBER 1, 2026 6:00 PM&#13;&#13;Board:&#09;Planning and Zoning Board&#13;Type:&#09;Board Meeting&#13;Status:&#09;Scheduled&#13;&#13;&#09;Virtual" /></a></div>
<div class="RowLink"><a href="/Citizens/Detail_Meeting.aspx?ID=6087" title="x">Dec 1, 2026 6:00 PM </a></div>
<div class="RowRight MeetingLinks"><div>&nbsp;<a href='FileOpen.aspx?Type=14&ID=2901&Inline=True' class='' target='_blank'>Agenda</a>&nbsp;</div>
<div>&nbsp;<a href='FileOpen.aspx?Type=1&ID=2901&Inline=True' class='' target='_blank'>Agenda Packet</a>&nbsp;</div>
<div>&nbsp;<a href='' class='HiddenDocumentLink' target=''>Action Agenda</a>&nbsp;</div></div></div></div>
<div class="Row MeetingRow Alt" ><div class="RowTop"><div class="RowIcon"><img title="THURSDAY, DECEMBER 10, 2026 6:30 PM&#13;&#13;Board:&#09;Town Council&#13;Type:&#09;Regular Meeting&#13;Status:&#09;Scheduled" /></div>
<div class="RowLink"><a href="/Citizens/Detail_Meeting.aspx?ID=6100" title="x">Dec 10, 2026 6:30 PM </a></div>
<div class="RowRight MeetingLinks"><div>&nbsp;<a href='' class='HiddenDocumentLink' target=''>Agenda</a>&nbsp;</div></div></div></div>
<div class="Row MeetingRow" ><div class="RowTop"><div class="RowIcon"><img title="MONDAY, DECEMBER 7, 2026 6:30 PM&#13;&#13;Board:&#09;Zoning Board of Adjustment&#13;Type:&#09;Meeting&#13;Status:&#09;Cancelled" /></div>
<div class="RowLink"><a href="/Citizens/Detail_Meeting.aspx?ID=6111" title="x">Dec 7, 2026 6:30 PM </a></div></div></div>
"""
IQB = ["Town Council", "Planning and Zoning Board", "Zoning Board of Adjustment"]


class Iqm2(unittest.TestCase):
    def test_parse_listings_upcoming(self):
        ms = iqm2.parse_calendar(IQ)
        self.assertEqual([(m["id"], m["date"], m["time"], m["board"], m["canceled"], m["agenda_id"]) for m in ms],
                         [("6087", "2026-12-01", "18:00", "Planning and Zoning Board", False, "2901"),
                          ("6100", "2026-12-10", "18:30", "Town Council", False, None),
                          ("6111", "2026-12-07", "18:30", "Zoning Board of Adjustment", True, None)])
        ls = iqm2.listings(ms, "https://c.iqm2.com", IQB)
        self.assertEqual([(a["id"], a["file_url"]) for a in ls],
                         [("iq6087", "https://c.iqm2.com/Citizens/FileOpen.aspx?Type=14&ID=2901")])
        up = iqm2.upcoming(ms, "https://c.iqm2.com", IQB, date(2026, 12, 2))
        self.assertEqual([(m["date"], m["canceled"]) for m in up], [("2026-12-07", True), ("2026-12-10", False)])


CARY = [
    {"applicationname": "Wellingborough Townhomes", "applicationnumber": "27-DP-4667", "applicationdate": "2026-11-19",
     "actiondate": None, "status": "In Review", "usegroup": "Residential", "totalunits": 40.0, "totalsqft": 0.0,
     "geo_point_2d": {"lat": 35.78, "lon": -78.8}, "idtapplicationurl": "https://x/p"},
    {"applicationname": "Bombay Grocery - Increase Height", "applicationnumber": "23-DP-6149-A", "status": "In Review"},
    {"applicationname": "Wendys - Tree Work Permit", "applicationnumber": "27-TP-4821", "status": "In Review"},
    {"applicationname": "RDU Business Park", "applicationnumber": "21-DP-4384", "applicationdate": "2025-03-01",
     "actiondate": "2025-06-01", "status": "Active", "usegroup": "Industrial", "totalsqft": 250000.0},
    {"applicationname": "Corner Cafe", "applicationnumber": "26-SP-1000", "status": "Approved", "usegroup": None,
     "summarydescription": "New restaurant with drive-thru", "actiondate": "2026-10-01"},
    {"applicationname": "Old Plan", "applicationnumber": "20-SP-1", "status": "Complete"},
]
CARY_REZ = [{"applicationname": "Ten Ten Rezoning", "applicationnumber": "26-REZ-04", "status": "In Review",
             "summarydescription": "Rezone to R-8", "totalacreage": 12.34, "applicationdate": "2026-09-01"}]


class CaryMap(unittest.TestCase):
    def fetch(self, url):
        return {"results": CARY_REZ if "/rezonings/" in url else CARY}

    def test_projects(self):
        ps = {p["number"]: p for p in carymap.fetch_projects(date(2026, 12, 2), self.fetch)}
        self.assertEqual(sorted(ps), ["21-DP-4384", "26-REZ-04", "26-SP-1000", "27-DP-4667"])
        w = ps["27-DP-4667"]
        self.assertEqual((w["group"], w["status"], w["lots"], w["dates"]["proposed"]), ("homes", "Proposed", 40, "2026-11-19"))
        r = ps["21-DP-4384"]
        self.assertEqual((r["group"], r["status"], r["non_res_sq_ft"]), ("business", "Under Construction", 250000))
        self.assertEqual(ps["26-SP-1000"]["group"], "business")   # classified from its description
        self.assertEqual((ps["26-REZ-04"]["group"], ps["26-REZ-04"]["kind"]), ("other", "Rezoning"))
        self.assertIn("12.3 acres", ps["26-REZ-04"]["description"])

RPLANS = [
    {"attributes": {"OBJECTID": 1, "plan_name": "QUEST ACADEMY", "plan_number": "ASR-0012-2026", "status": "In Review",
                    "plan_type": "DSLC - Administrative Site Review [ASR]", "submitted": 1760000000000, "sq_ft_req": 15137,
                    "units_req": 0, "developer": "WATSON", "major_street": " STRICKLAND RD "},
     "geometry": {"x": -78.67, "y": 35.9}},
    {"attributes": {"OBJECTID": 2, "plan_name": "OAK PARK", "plan_number": "SUB-0004-2026", "status": "Approved",
                    "plan_type": "DSLC - Preliminary Subdivision", "approved": 1765000000000, "lots_req": 30}},
    {"attributes": {"OBJECTID": 3, "plan_name": "OLD", "plan_number": "X", "status": "Review Expired"}},
]
RREZ = [
    {"attributes": {"OBJECTID": 5, "ZONE_CASE": "Z-41-2026", "Location": "1010 & 1020 St. Albans Dr", "Acres": 2.86,
                    "PrevZoning": "CX-20-CU", "ZON_REQ": "CX-30-CU", "STATUS": "In Process"}},
    {"attributes": {"OBJECTID": 6, "ZONE_CASE": "Z-4-2026", "Location": "5750 Louisburg Rd", "STATUS": "Approved",
                    "StatusDate": 1794916800000}},
    {"attributes": {"OBJECTID": 7, "ZONE_CASE": "Z-1-2025", "Location": "Old", "STATUS": "Approved", "StatusDate": 1700000000000}},
]


class RaleighMap(unittest.TestCase):
    def test_projects(self):
        def fetch(u):
            return {"features": RREZ if "Rezoning" in u else RPLANS}
        ps = {p["number"]: p for p in raleighmap.fetch_projects(date(2026, 12, 3), fetch)}
        self.assertEqual(sorted(ps), ["ASR-0012-2026", "SUB-0004-2026", "Z-4-2026", "Z-41-2026"])
        q = ps["ASR-0012-2026"]
        self.assertEqual((q["name"], q["group"], q["status"], q["non_res_sq_ft"]), ("Quest Academy", "business", "Proposed", 15137))
        self.assertIn("Near Strickland Rd", q["description"])
        self.assertEqual((ps["SUB-0004-2026"]["group"], ps["SUB-0004-2026"]["status"]), ("homes", "Approved"))
        self.assertEqual((ps["Z-41-2026"]["group"], ps["Z-41-2026"]["status"]), ("other", "Proposed"))
        self.assertIn("from CX-20-CU to CX-30-CU", ps["Z-41-2026"]["description"])

    def test_raleigh_case_numbers(self):
        text = "7. Public Hearings\n  a. Z-41-2026 1010 St. Albans Dr rezoning\n  b. TCZ-38-2026 Trailwood Dr\n"
        self.assertEqual(sorted(i["case"] for i in scrape.extract_items(text)), ["TCZ-38-2026", "Z-41-2026"])

class WebAgendaFallback(unittest.TestCase):
    def test_uses_web_agenda_when_file_has_no_cases(self):
        pages = {"pdf": b"%PDF-cover sheet only", "web": b"<html><body><p>5. Public Hearings</p><p>Z-41-2026 1010 St. Albans Dr</p></body></html>"}
        fetch = lambda u: pages["web" if "Agenda=Agenda" in u else "pdf"]
        text_fn = lambda b: b.decode() if not b.startswith(b"%PDF") else "cover"
        state = {"agendas": {"x": {}}}
        new = scrape.update(state, [{"id": "a", "board": "City Council", "meeting_date": "2026-12-01", "title": "t",
                                     "url": "https://p/FileStream.ashx?DocumentId=1", "alt_url": "https://p/Meeting.aspx?Agenda=Agenda"}],
                            date(2026, 12, 3), fetch, scrape.pdf_text if False else (lambda b: scrape.pdf_text(b) if not b.startswith(b"%PDF") else "cover"))
        self.assertEqual([i["case"] for i in new[0]["items"]], ["Z-41-2026"])

OC_PAGE = """<h2>Past Council Meeting Agendas (3 Months)</h2>
<p><a title="x" href="/files/assets/town/v/1/admin/agendas/20260811a-packet-1.pdf" class="document ext-pdf"><i aria-hidden="true"></i>Agenda Packet - August 11, 2026<span class="file-info">(PDF,&nbsp;27MB)</span></a></p>
<p><a href="/files/assets/town/v/1/admin/agendas/august-22-supporting-document-budget-breakdown.xlsx" class="document ext-xlsx"><i></i>August 22 Supporting Document</a></p>
<p><a href="/files/assets/town/v/1/admin/agendas/20261027a-packet.pdf"><i aria-hidden="true"></i>Agenda Packet - October 27, 2026</a></p>
<div>Town Council Meeting Next date:&nbsp;Tuesday, December 08, 2026 | 06:00 PM to 10:00 PM The Morrisville Town Council</div>"""


class OpenCities(unittest.TestCase):
    def test_packets_and_next_meeting(self):
        ps = opencities.packets(OC_PAGE, "https://www.morrisvillenc.gov/Government/x", "Town Council", "2026-09-01")
        self.assertEqual([(p["meeting_date"], p["url"]) for p in ps],
                         [("2026-10-27", "https://www.morrisvillenc.gov/files/assets/town/v/1/admin/agendas/20261027a-packet.pdf")])
        self.assertEqual(len(opencities.packets(OC_PAGE, "https://www.morrisvillenc.gov/", "Town Council")), 2)
        nm = opencities.next_meeting(OC_PAGE, "Town Council", "https://u")
        self.assertEqual((nm[0]["date"], nm[0]["time"]), ("2026-12-08", "18:00"))
        self.assertEqual(opencities.next_meeting("nothing", "Town Council", "u"), [])

WF_PAGE = """<a href="/sites/default/files/uploads/agendas/12-1-26_bocwsagenda.pdf">Agenda</a>
<a href="/sites/default/files/uploads/agendas/12-15-26_bocagenda.pdf">Agenda</a>
<a href="/sites/default/files/uploads/agendas/1-20-26_bocagenda_0.pdf">Agenda</a>"""
WF_A = [
    {"attributes": {"OBJECTID": 1, "development_name": "Via Fortunata Flex", "case_number": "SP-26-30", "status": "Under Review",
                    "development_type": "Under Review Commercial Developments", "location": "Star Rd.",
                    "description": "4 non-residential buildings", "geocivix_link": "https://g/1", "created_date": 1781195043000}},
    {"attributes": {"OBJECTID": 2, "development_name": "Stonegate Ph.1A", "case_number": "N/A", "status": "Active",
                    "development_type": "Approved Residential Developments", "last_edited_date": 1779814080000}},
    {"attributes": {"OBJECTID": 3, "development_name": "Done", "status": "Closed", "development_type": "Approved Commercial Developments"}},
    {"attributes": {"OBJECTID": 4, "development_name": "Taylor Park", "case_number": "SP-25-53", "status": "Active",
                    "development_type": "Approved Public Developments "}},
]
WF_UC = [{"attributes": {"OBJECTID": 7, "development_name": "Stonegate Ph.1A", "Project_Status": "Open", "CreationDate": 1782389668338}},
         {"attributes": {"OBJECTID": 8, "development_name": "Carolina Chimney", "Project_Status": "Open", "Notes": "Site work, commercial",
                         "CreationDate": 1782389668338}}]
WF_PH = [{"attributes": {"OBJECTID": 6, "development_name": "South Forest", "Project_Status": "Closed"}},
         {"attributes": {"OBJECTID": 9, "development_name": "Skate Park", "Project_Status": "Open", "Notes": "Annexation AN-26-02 expected 9/15."}}]


class WakeForest(unittest.TestCase):
    def test_agenda_links(self):
        ls = wakeforest.packets(WF_PAGE, "https://www.wakeforestnc.gov/board-commissioners")
        self.assertEqual([(a["meeting_date"], a["board"]) for a in ls],
                         [("2026-12-01", "Board of Commissioners Work Session"), ("2026-12-15", "Board of Commissioners"),
                          ("2026-01-20", "Board of Commissioners")])
        up = wakeforest.upcoming(ls, date(2026, 12, 3))
        self.assertEqual([m["date"] for m in up], ["2026-12-15"])

    def test_projects(self):
        def fetch(u):
            return {"features": WF_UC if "Under_Construction" in u else WF_PH if "Public_Hearing" in u else WF_A}
        ps = {p["name"]: p for p in wakeforest.fetch_projects(fetch)}
        self.assertEqual(sorted(ps), ["Carolina Chimney", "Skate Park", "Stonegate Ph.1A", "Taylor Park", "Via Fortunata Flex"])
        self.assertEqual((ps["Via Fortunata Flex"]["group"], ps["Via Fortunata Flex"]["status"], ps["Via Fortunata Flex"]["number"]),
                         ("business", "Proposed", "SP-26-30"))
        s = ps["Stonegate Ph.1A"]
        self.assertEqual((s["group"], s["status"], s["number"]), ("homes", "Under Construction", None))
        self.assertEqual(s["dates"]["construction_start"], "2026-06-25")
        self.assertEqual((ps["Taylor Park"]["group"], ps["Taylor Park"]["status"]), ("other", "Approved"))
        self.assertEqual(ps["Carolina Chimney"]["group"], "business")
        self.assertEqual(ps["Skate Park"]["kind"], "Public hearing")

    def test_wake_forest_case_numbers(self):
        text = "5. Public Hearings\n  a. RZ-24-03 amend amenity area at 123 Main St\n  b. AN-26-03 South Forest annexation\n"
        self.assertEqual(sorted(i["case"] for i in scrape.extract_items(text)), ["AN-26-03", "RZ-24-03"])

class Wendell(unittest.TestCase):
    def test_feed(self):
        feed = ('<rss><channel><item><title>Town Board of Commissioners - Dec 14, 2026</title>'
                '<link>https://x.granicus.com/AgendaViewer.php?view_id=2&amp;clip_id=192</link></item>'
                '<item><title>Town Board of Commissioners - Nov 25, 2026</title>'
                '<link>https://x.granicus.com/AgendaViewer.php?view_id=2&amp;clip_id=189</link></item></channel></rss>')
        ls = wendellmap.packets(feed)
        self.assertEqual([(a["id"], a["meeting_date"], a["board"]) for a in ls],
                         [("wd192", "2026-12-14", "Board of Commissioners"), ("wd189", "2026-11-25", "Board of Commissioners")])
        self.assertEqual([m["date"] for m in wendellmap.upcoming(ls, date(2026, 12, 3))], ["2026-12-14"])

    def test_projects(self):
        feats = [{"attributes": {"OBJECTID": 1, "PROJECT_NAME": "Oak Farm", "DEV_TYPE": "Residential", "DEV_STATUS": "Under Construction",
                                 "Visible": "Y", "UNIT_NO": 120, "UPDATED": "3/4/2026", "LINK_PLANS": "http://p"}},
                 {"attributes": {"OBJECTID": 2, "PROJECT_NAME": "Hidden", "DEV_TYPE": "Commercial", "DEV_STATUS": "Proposed", "Visible": "N"}},
                 {"attributes": {"OBJECTID": 3, "PROJECT_NAME": "Shops", "DEV_TYPE": "Commercial", "DEV_STATUS": "Proposed", "Visible": "Y", "UPDATED": "1/2/2026"}}]
        ps = {p["name"]: p for p in wendellmap.fetch_projects(lambda u: {"features": feats})}
        self.assertEqual(sorted(ps), ["Oak Farm", "Shops"])
        self.assertEqual((ps["Oak Farm"]["group"], ps["Oak Farm"]["lots"], ps["Oak Farm"]["dates"]["construction_start"]), ("homes", 120, "2026-03-04"))
        self.assertEqual((ps["Shops"]["group"], ps["Shops"]["status"], ps["Shops"]["dates"]["proposed"]), ("business", "Proposed", "2026-01-02"))

class Knightdale(unittest.TestCase):
    def test_projects(self):
        def f(i, n, t, ds, st="x", u="10"):
            return {"attributes": {"FID": i, "ProjectNam": n, "Type": t, "DevStatus": ds, "Status": st, "Units": u,
                                   "Links": "https://x.gov/p", "Timeline": "2026-2030"}, "geometry": {"x": -78.5, "y": 35.8}}
        feats = [f(1, "Collection", "Residential", "Under Construction", "Under Construction - Site Work", "92"),
                 f(2, "Hidden", "Residential", "Do Not Display"), f(3, "Plaza", "Commercial", " Proposed", "Master Plan Under Review"),
                 f(4, "Substation", "Utility", "Approved")]
        ps = {p["name"]: p for p in knightdalemap.fetch_projects(lambda u: {"features": feats})}
        self.assertEqual(sorted(ps), ["Collection", "Plaza", "Substation"])
        self.assertEqual((ps["Collection"]["group"], ps["Collection"]["lots"], ps["Collection"]["lat"]), ("homes", 92, 35.8))
        self.assertEqual((ps["Plaza"]["group"], ps["Plaza"]["status"]), ("business", "Proposed"))
        self.assertIn("Master Plan Under Review", ps["Plaza"]["description"])
        self.assertEqual(ps["Substation"]["group"], "other")

class Zebulon(unittest.TestCase):
    def test_projects(self):
        def f(i, n, t, st=None, ph=" ", units=None):
            return {"attributes": {"FID": i, "Project": n, "Type": t, "Status": st, "Phase": ph, "ResidentialUnits": units,
                                   "Plans": "https://x.org/p", "Address": "1 Main St"}, "geometry": {"x": -78.3, "y": 35.8}}
        dev = [f(1, "Sidney Creek", "Residential", "C Under Construction", " 3", 80), f(2, "Old Mall", "Commercial", "D Completed"),
               f(3, "Nine", "Residential", "A Proposed")]
        pba = [f(10, "Nine", "Residential"), f(11, "Self Storage", "Commercial")]
        ps = {p["name"]: p for p in zebulonmap.fetch_projects(lambda u: {"features": pba if "Pending" in u else dev})}
        self.assertEqual(sorted(ps), ["Nine", "Old Mall", "Self Storage", "Sidney Creek (phase 3)"])
        s = ps["Sidney Creek (phase 3)"]
        self.assertEqual((s["group"], s["status"], s["lots"]), ("homes", "Under Construction", 80))
        self.assertEqual((ps["Self Storage"]["status"], ps["Self Storage"]["group"]), ("Proposed", "business"))

class Rolesville(unittest.TestCase):
    def test_projects(self):
        def f(i, n, st, lots="10", cls="R-1", case="MA 22-10; ANX 22-09", z=None):
            return {"attributes": {"OBJECTID": i, "DevName": n, "Status": st, "dev_lots": lots, "CLASS": cls, "Zoning": z, "Case_": case,
                                   "Click": '<a href="https://x.gov/projects/a" target="_top">a</a>', "dev_acres": "5"},
                    "geometry": {"rings": [[[-78.4, 35.9], [-78.3, 35.9], [-78.3, 35.8], [-78.4, 35.9]]]}}
        feats = [f(1, "Oak Run", "In Review"), f(2, "Dental Office", "Complete", lots="1", cls="CO-SUD"), f(3, "X", "Weird")]
        ps = {p["name"]: p for p in rolesvillemap.fetch_projects(lambda u: {"features": feats})}
        self.assertEqual(sorted(ps), ["Dental Office", "Oak Run"])
        o = ps["Oak Run"]
        self.assertEqual((o["group"], o["status"], o["lots"], o["number"], o["link"]), ("homes", "Proposed", 10, "MA 22-10", "https://x.gov/projects/a"))
        self.assertEqual((ps["Dental Office"]["group"], ps["Dental Office"]["status"]), ("business", "Completed"))

    def test_case_numbers(self):
        items = scrape.extract_items("Item 5. Public hearing MA21-05 for 100 Main St. Item 6. SUP 20-02 Wallbrook")
        self.assertEqual(sorted(i["case"] for i in items), ["MA 21-05", "SUP 20-02"])

class Clayton(unittest.TestCase):
    def test_projects(self):
        def f(i, n, st, ty, **k):
            return {"attributes": {"OBJECTID": i, "Development_Name": n, "Status": st, "Development_Type": ty, "Permit_ID": f"2025-{i}-SP",
                                   "Submittal_Date": "2025-06-12", "Approved_Date": k.get("ap"), "Description": k.get("d")},
                    "geometry": {"rings": [[[-78.4, 35.6], [-78.3, 35.6], [-78.3, 35.5], [-78.4, 35.6]]]}}
        feats = [f(1, "Burger King", "Approved", "Commercial", ap="2025-10-20"), f(2, "Plant", None, "Industrial"),
                 f(3, "Heavner", "Approved", "Residential", d="475 units on 51 acres"), f(4, "Gone", "Withdrawn", "Residential")]
        ps = {p["name"]: p for p in claytonmap.fetch_projects(lambda u: {"features": feats})}
        self.assertEqual(sorted(ps), ["Burger King", "Heavner", "Plant"])
        self.assertEqual((ps["Plant"]["status"], ps["Plant"]["group"]), ("Proposed", "business"))
        b = ps["Burger King"]
        self.assertEqual((b["dates"]["proposed"], b["dates"]["approved"], b["number"]), ("2025-06-12", "2025-10-20", "2025-1-SP"))
        self.assertEqual((ps["Heavner"]["group"], ps["Heavner"]["lots"]), ("homes", 475))

    def test_case_numbers(self):
        items = scrape.extract_items("Item 6. Public hearing 2025-23-CZM Heavner Property rezoning")
        self.assertEqual([i["case"] for i in items], ["2025-23-CZM"])

class ChapelHill(unittest.TestCase):
    def test_projects(self):
        def f(i, n, st, ty, **k):
            return {"attributes": {"OBJECTID": i, "ProjectID": f"P{i}", "ProjectName": n, "ProjectOverallStatus": st, "ProjectType": ty,
                                   "Application1": "Special Use Permit", "Application1ReviewStatus": "Approved",
                                   "Application1ApprovalDate": 1750000000000, "StreetAddress": "1 Main St"},
                    "geometry": {"x": -79.05, "y": 35.91}}
        feats = [f(1, "Alpha", None, "Residential Development"), f(2, "Beta", "Zoning Compliance, Permitting and Construction", "Mixed-Use Development"),
                 f(3, "Gamma", "Development Complete", "Office Development"), f(4, "Delta", "Withdrawn or Denied", "Residential Development")]
        ps = {p["name"]: p for p in chapelhillmap.fetch_projects(lambda u: {"features": feats})}
        self.assertEqual(sorted(ps), ["Alpha", "Beta", "Gamma"])
        self.assertEqual((ps["Alpha"]["status"], ps["Alpha"]["group"]), ("Proposed", "homes"))
        self.assertEqual((ps["Beta"]["status"], ps["Beta"]["group"]), ("Under Construction", "business"))
        self.assertEqual(ps["Gamma"]["status"], "Completed")
        self.assertEqual(ps["Alpha"]["dates"]["approved"], "2025-06-15")

class Municode(unittest.TestCase):
    PAGE = ('<tr><td><span content="2026-12-14T19:00:00-05:00">x</span></td><td class="views-field views-field-title"> Board of Commissioners Regular Meeting </td>'
            '<td class="views-field views-field-field-agendas"> </td><td class="views-field views-field-field-packets"> </td></tr>'
            '<tr><td><span content="2026-12-09T18:00:00-05:00">x</span></td><td class="views-field views-field-title"> Board of Adjustment Regular Meeting </td>'
            '<td class="views-field views-field-field-agendas"><a href="https://b.net/hillsbronc-pubu/MEET-Agenda-dd94.pdf">a</a></td>'
            '<td class="views-field views-field-field-packets"><a href="https://b.net/hillsbronc-pubu/MEET-Packet-dd94.pdf">p</a></td></tr>')

    def test_listings(self):
        ls = municode.listings(self.PAGE, "https://p.example")
        self.assertEqual([(a["meeting_date"], a["board"], a.get("file_url") is not None) for a in ls],
                         [("2026-12-14", "Board of Commissioners", False), ("2026-12-09", "Board of Adjustment", True)])
        self.assertTrue(ls[1]["alt_url"].endswith("MEET-Packet-dd94.pdf"))
        self.assertEqual([m["date"] for m in municode.upcoming(ls, date(2026, 12, 10))], ["2026-12-14"])

class TitleItems(unittest.TestCase):
    TEXT = ("1. Call to order\n2. Approval of the minutes\n"
            "3. Public Hearing: Conditional Zoning Application - 1200 Smith Level Road - 12.5 acres Recommendation: approve\n"
            "4. Concept Plan Review: Aydan Court Apartments\n5. Consent Agenda\n6. Request for a Variance at 12 Main Street\n")

    def test_title_items(self):
        scrape.TITLE_ITEMS = True
        try:
            items = scrape.extract_items(self.TEXT)
        finally:
            scrape.TITLE_ITEMS = False
        cases = {i["case"].split(" ")[0] for i in items}
        self.assertEqual(cases, {"REZ", "SP", "VAR"})
        rez = [i for i in items if i["case"].startswith("REZ")][0]
        self.assertEqual((rez["address"], rez["acres"]), ("1200 Smith Level Road", "12.5"))
        self.assertEqual(scrape.extract_items(self.TEXT), [])

    def test_lettered_items(self):
        scrape.TITLE_ITEMS = True
        try:
            items = scrape.extract_items("6. Public Hearings\n     a) LEGISLATIVE: Barry Stanley, Petitioner - Request voluntary\n        annexation for parcel # 08014015B, located at 308 W Wellons St.\n7. New Business\n   b) Discuss plans for Parks\n")
        finally:
            scrape.TITLE_ITEMS = False
        self.assertEqual([i["case"].split(" ")[0] for i in items], ["ANX"])

class Carrboro(unittest.TestCase):
    def test_projects(self):
        def f(i, n, ty, st, d=None):
            return {"attributes": {"OBJECTID": i, "DevelopmentName": n, "CRMZ": ty, "CRMZStatus": st, "InReport": 1, "ProjDesc": d,
                                   "EnergovID": f"PR-{i}", "URL": "https://x/p"}, "geometry": {"x": -79.07, "y": 35.91}}
        feats = [f(1, "A", "C", "P"), f(2, "B", "Z", "P", "Map amendment to construct 34 residential units"), f(3, "C", "R", "A"), f(4, "D", "R", "X")]
        ps = {p["name"]: p for p in carrboromap.fetch_projects(lambda u: {"features": feats})}
        self.assertEqual(sorted(ps), ["A", "B", "C"])
        self.assertEqual((ps["A"]["status"], ps["A"]["group"]), ("Proposed", "business"))
        self.assertEqual(ps["C"]["status"], "Approved")
        self.assertEqual(ps["B"]["number"], "PR-2")

class BoardBook(unittest.TestCase):
    PAGE = ('<div>December 1, 2026</div><div>Call to Order - Town Council Meeting December 1, 2026</div><div>Meeting Type: Regular</div>'
            '<a href="/Public/Agenda/3901?meeting=780093">Agenda</a>'
            '<div>October 6, 2026</div><div>Call to Order - Planning Board Meeting October 6, 2026</div><div>Meeting Type: Regular</div>'
            '<a href="/Public/Agenda/3901?meeting=775515">Agenda</a>')

    def test_listings(self):
        ls = boardbook.listings(self.PAGE)
        self.assertEqual([(a["id"], a["meeting_date"], a["board"]) for a in ls],
                         [("bb780093", "2026-12-01", "Town Council"), ("bb775515", "2026-10-06", "Planning Board")])
        self.assertTrue(ls[0]["url"].endswith("/Public/Agenda/3901?meeting=780093"))
        self.assertEqual([m["date"] for m in boardbook.upcoming(ls, date(2026, 11, 1))], ["2026-12-01"])

class CivicWeb(unittest.TestCase):
    PAGE = ('<a href="/Portal/MeetingInformation.aspx?Id=11807">Town Council Meeting One - 03 Dec 2026</a>'
            '<a href="/Portal/MeetingInformation.aspx?type=10">Town Council Meeting One</a>'
            '<a href="/Portal/MeetingInformation.aspx?Id=11796">Town Council Meeting One - 08 Oct 2026</a>')

    def test_listings(self):
        ls = civicweb.listings(self.PAGE, "https://s.civicweb.net")
        self.assertEqual([(a["id"], a["meeting_date"], a["board"]) for a in ls],
                         [("cw11807", "2026-12-03", "Town Council Meeting One"), ("cw11796", "2026-10-08", "Town Council Meeting One")])
        self.assertEqual([m["date"] for m in civicweb.upcoming(ls, date(2026, 11, 1))], ["2026-12-03"])

    def test_agenda_link(self):
        page = '<a href="/document/1/Minutes%20Nov.pdf?handle=A">m</a><a href="/document/2/Agenda%20Dec.pdf?handle=B">a</a>'
        self.assertEqual(civicweb.agenda_link(page, "https://s.civicweb.net"), "https://s.civicweb.net/document/2/Agenda%20Dec.pdf?handle=B")

class BoardBookTimes(unittest.TestCase):
    def test_time_and_prefix(self):
        page = ('<div>December 8, 2026 at 7:00 PM - Work Session</div><div>Meeting Type: Working</div>'
                '<a href="/Public/Agenda/1593?meeting=781374">Agenda</a>')
        a = boardbook.listings(page, prefix="Town Council")[0]
        self.assertEqual((a["board"], a["meeting_date"], a["time"]), ("Town Council Work Session", "2026-12-08", "19:00"))

class BensonCases(unittest.TestCase):
    def test_cases_and_cancel(self):
        items = scrape.extract_items("VIII.B. RZ-2024-04 and SUP 2024-01 Tanner")
        self.assertEqual(sorted(i["case"] for i in items), ["RZ 2024-04", "SUP 2024-01"])
        page = ('<div>November 19, 2026 at 7:00 PM - Regular Meeting Cancelled</div><div>Meeting Type: Regular</div>'
                '<a href="/Public/Agenda/1593?meeting=1">Agenda</a>')
        m = boardbook.upcoming(boardbook.listings(page, prefix="Town Council"), date(2026, 11, 1))[0]
        self.assertEqual((m["title"], m["canceled"]), ("Town Council Regular Meeting", True))

class PdfList(unittest.TestCase):
    def test_listings(self):
        page = ''.join(f'<a href="{h}">x</a>' for h in [
            "/documents/646/ORC_9.21.26_Agenda.pdf", "/documents/646/ORC_April_21_2025_Agenda.pdf",
            "/documents/646/ORC_December_15_2025_Minutes.pdf", "/documents/646/ORC_May_20_Agenda.pdf",
            "/documents/646/ORC_12.01.25_SPECIAL_MEETING_AGENDA.pdf", "/wp/May12-2025-Condensed-Agenda.pdf"])
        ls = pdflist.listings(page, "https://fouroaks-nc.com")
        self.assertEqual([(a["meeting_date"], a["board"]) for a in ls],
                         [("2026-09-21", "Board of Commissioners"), ("2025-04-21", "Board of Commissioners"),
                          ("2025-12-01", "Board of Commissioners Special Meeting"), ("2025-05-12", "Board of Commissioners")])
        self.assertEqual(ls[0]["url"], "https://fouroaks-nc.com/documents/646/ORC_9.21.26_Agenda.pdf")
        self.assertEqual([m["date"] for m in pdflist.upcoming(ls, date(2026, 1, 1))], ["2026-09-21"])

class CivicWebTitles(unittest.TestCase):
    def test_titles(self):
        page = ''.join(f'<a href="/Portal/MeetingInformation.aspx?Id={i}">{x}</a>' for i, x in enumerate([
            "Budget Planning Retreat - Monday, 17 Mar 2025", "Special Meeting - 26 Oct 2026 - Strategic Plan",
            "Planning Board Special Meeting - 18 Aug 2026"], 1))
        ls = civicweb.listings(page, "https://x")
        self.assertEqual([(a["board"], a["meeting_date"]) for a in ls],
                         [("Budget Planning Retreat", "2025-03-17"), ("Special Meeting", "2026-10-26"),
                          ("Planning Board Special Meeting", "2026-08-18")])

class Durham(unittest.TestCase):
    def test_projects(self):
        ms = lambda d: int(datetime(*d, tzinfo=timezone.utc).timestamp() * 1000)
        def f(i, n, ty, st, a=(2026, 5, 1), s=(2026, 6, 1), d=None):
            return {"attributes": {"OBJECTID": i, "A_NUMBER": f"Z{i}", "A_PROJECT_NAME": n, "AppType": ty, "AppStatus": st,
                                   "A_DATE": ms(a), "A_STATUS_DATE": ms(s), "A_DESCRIPTION": d, "CasePlanner": None},
                    "geometry": {"x": -78.9, "y": 36.0}}
        feats = [f(1, "Rezone A", "Zoning Map Change", "Under Review"), f(2, "Old Plan", "Level 4 - Administrative Site Plan", "Approved", s=(2025, 1, 1)),
                 f(3, "New Plan", "Level 4 - Administrative Site Plan", "Approved", s=(2026, 9, 1), d="120 townhomes"),
                 f(4, "Gone", "Zoning Map Change", "Withdrawn/Cancelled")]
        ps = {p["name"]: p for p in durhammap.fetch_projects(lambda u: {"features": feats}, date(2026, 12, 5))}
        self.assertEqual(sorted(ps), ["New Plan", "Rezone A"])
        self.assertEqual((ps["Rezone A"]["group"], ps["Rezone A"]["status"], ps["Rezone A"]["number"]), ("other", "Proposed", "Z1"))
        self.assertEqual((ps["New Plan"]["status"], ps["New Plan"]["dates"]["approved"]), ("Approved", "2026-09-01"))

class CivicPlusRss(unittest.TestCase):
    FEED = ('<rss><channel><item><title>12/10/2026 Durham City Council Work Session</title>'
            '<link>https://d.gov/AgendaCenter/PreviousVersions/3658</link></item>'
            '<item><title>Oct 2026 Racial Equity Commission Minutes</title><link>https://d.gov/AgendaCenter/PreviousVersions/3657</link></item>'
            '<item><title>Durham Environmental Affairs Board Meeting Agenda - November 4, 2026</title><link>https://d.gov/AgendaCenter/PreviousVersions/3606</link></item>'
            '<item><title>12/10/2026 Durham City Council Work Session</title><link>https://d.gov/AgendaCenter/PreviousVersions/3658/639</link></item></channel></rss>')

    def test_listings(self):
        ls = civicplusrss.listings(self.FEED, "https://d.gov")
        self.assertEqual([(a["id"], a["board"], a["meeting_date"]) for a in ls],
                         [("rss3658", "Durham City Council Work Session", "2026-12-10"),
                          ("rss3606", "Durham Environmental Affairs Board", "2026-11-04")])
        self.assertEqual(ls[0]["url"], "https://d.gov/AgendaCenter/ViewFile/Agenda/_12102026-3658")
        self.assertEqual(len(civicplusrss.listings(self.FEED, "https://d.gov", ["city council"])), 1)

class Legistar(unittest.TestCase):
    EVENTS = [{"EventId": 7, "EventBodyName": "Board of County Commissioners", "EventDate": "2026-12-14T00:00:00", "EventTime": "7:00 PM",
               "EventAgendaFile": "http://x.legistar1.com/a.pdf", "EventInSiteURL": "https://x.legistar.com/MeetingDetail.aspx?ID=1", "EventComment": None},
              {"EventId": 8, "EventBodyName": "Planning Commission", "EventDate": "2026-12-01T00:00:00", "EventTime": "9:00 AM",
               "EventAgendaFile": None, "EventInSiteURL": "https://x.legistar.com/MeetingDetail.aspx?ID=2", "EventComment": "CANCELED"}]

    def test_listings(self):
        ls = legistar.listings(self.EVENTS)
        self.assertEqual((ls[0]["id"], ls[0]["time"], ls[0]["file_url"], ls[0]["canceled"]), ("lg7", "19:00", "https://x.legistar1.com/a.pdf", False))
        self.assertTrue(ls[1]["canceled"] and "file_url" not in ls[1])
        self.assertEqual([m["date"] for m in legistar.upcoming(ls, date(2026, 12, 5))], ["2026-12-14"])
        self.assertEqual(len(legistar.listings(self.EVENTS, ["planning"])), 1)

class SectionOrder(unittest.TestCase):
    def test_stage_then_newest_then_alpha(self):
        def p(name, status, d=None):
            return {"name": name, "status": status, "group": "business", "type": "Commercial", "kind": "Commercial",
                    "dates": {"proposed": d, "approved": None, "construction_start": None, "completed": None},
                    "description": None, "lat": None, "lon": None, "key": name}
        ps = [p("Zed Built", "Under Construction", "2025-01-01"), p("Beta Review", "Proposed", "2026-01-01"),
              p("Alpha Review", "Proposed", None), p("Gamma Review", "Proposed", None), p("Newest Review", "Proposed", "2026-11-01")]
        html = render.dev_section("x", "T", "s", ps, date(2026, 12, 3))
        pos = [html.index(n) for n in ("Newest Review", "Beta Review", "Alpha Review", "Gamma Review", "Zed Built")]
        self.assertEqual(pos, sorted(pos))

if __name__ == "__main__":
    unittest.main()
