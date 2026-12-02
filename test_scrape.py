import unittest
from datetime import date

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


if __name__ == "__main__":
    unittest.main()
