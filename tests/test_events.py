"""Test bộ đọc lịch sự kiện (không cần mạng). Mẫu HTML rút gọn theo cấu trúc trang thật 11/12/2026."""
import sys
import unittest
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "collector"))

import events  # noqa: E402

FOMC = """
<div class="panel-heading"><h4><a id="45694">2027 FOMC Meetings</a></h4></div>
<div class="row fomc-meeting"><div class="fomc-meeting__month col-xs-5"><strong>January</strong></div>
<div class="fomc-meeting__date col-xs-4">26-27</div></div>
<div class="row fomc-meeting"><div class="fomc-meeting__month col-xs-5"><strong>March</strong></div>
<div class="fomc-meeting__date col-xs-4">16-17*</div></div>
<div class="panel-heading"><h4><a id="42828">2026 FOMC Meetings</a></h4></div>
<div class="row fomc-meeting"><div class="fomc-meeting__month col-xs-5"><strong>Apr/May</strong></div>
<div class="fomc-meeting__date col-xs-4">30-1</div></div>
<div class="row fomc-meeting"><div class="fomc-meeting__month col-xs-5"><strong>August</strong></div>
<div class="fomc-meeting__date col-xs-4">22 (notation vote)</div></div>
"""

BOJ = """<h2 id="p2027">2027</h2><div class="tbl-box"><table><tbody>
<tr>
  <td>Jan. 21 (Thurs.), 22 (Fri.)</td>
  <td>Jan. 22 (Fri.)</td><td>Feb. 1 (Mon.)</td><td>Mar. 24 (Wed.)</td>
 </tr>
 <tr>
  <td>Apr. 30
  (Thurs.), May 1 (Fri.)</td>
  <td>-</td><td>x</td><td>y</td>
 </tr></tbody></table>"""

BEA = """<tr><td class="scheduled-date"><div class="release-date">December 23</div><small>8:30 AM</small></td>
<td class="views-field"><div class="icon-letter"></div></td>
<td class="release-title views-field">Personal Income and Outlays, November 2026        </td></tr>
<tr><td class="scheduled-date"><div class="release-date">January 29</div></td><td></td>
<td class="release-title views-field">GDP (Advance Estimate), 4th Quarter 2026</td></tr>
<tr><td class="scheduled-date"><div class="release-date">December 18</div></td><td></td>
<td class="release-title views-field">Experimental Quarterly Consumer Spending by State</td></tr>"""


class Calendar(unittest.TestCase):
    def test_fomc(self):
        ev = events.parse_fomc(FOMC)
        d = {e["date"]: e["title"] for e in ev}
        self.assertIn("2027-01-27", d)
        self.assertIn("dot plot", d["2027-03-17"])
        self.assertIn("2026-05-01", d)  # họp vắt sang tháng sau
        self.assertEqual(len(ev), 3)  # bỏ cuộc biểu quyết bằng văn bản

    def test_boj(self):
        d = {e["date"]: e["title"] for e in events.parse_boj(BOJ)}
        self.assertIn("triển vọng", d["2027-01-22"])
        self.assertIn("2027-05-01", d)

    def test_bea_year_rollover(self):
        ev = events.parse_bea(BEA, date(2026, 12, 11))
        d = {e["date"]: e for e in ev}
        self.assertEqual(d["2026-12-23"]["impact"], "high")
        self.assertIn("2027-01-29", d)
        self.assertEqual(len(ev), 2)

    def test_nso_schedule_marked_estimated(self):
        ev = events.nso_events(date(2026, 12, 11), months=3)
        self.assertEqual([e["date"] for e in ev], ["2026-12-06", "2027-01-06", "2027-02-06"])
        self.assertIn("GDP quý", ev[1]["title"])
        self.assertTrue(all("Ước tính" in e["method"] for e in ev))


if __name__ == "__main__":
    unittest.main()
