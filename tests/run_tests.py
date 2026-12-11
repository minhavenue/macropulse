"""Test không cần mạng cho bộ thu thập. Chạy: python -I tests/run_tests.py"""
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "collector"))

import collect  # noqa: E402
import fetchers  # noqa: E402
import qc  # noqa: E402
import store  # noqa: E402
from net import FetchError  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_analyze import Engine, Helpers  # noqa: E402,F401  (chạy chung test bộ phân tích)
from test_events import Calendar  # noqa: E402,F401  (test lịch sự kiện)

TODAY = date(2026, 12, 11)
STALE = {"intraday": 3, "daily": 5, "weekly": 12, "monthly": 50, "quarterly": 130, "event": 400}


def td(x):
    return f'<td><div align="right"><span class="tabletext">{x}</span></div></td>'


def frow(d, *vals):
    return "<tr><td><span class=\"tabletext\">" + d + "</span></td>" + "".join(td(v) for v in vals) + "</tr>"


class Parsers(unittest.TestCase):
    def test_farside_old_dash_is_complete_last_row_provisional(self):
        page = ("<table>" + frow("Date", "IBIT", "NEWF", "Total")
                + frow("08 Dec 2026", "100.0", "-", "418.2")
                + frow("09 Dec 2026", "50.0", "2.0", "177.1")
                + frow("10 Dec 2026", "-", "(8.7)", "(86.3)")
                + frow("Total", "1,000.0", "2.0", "1,500.0") + "</table>")
        done, prov = fetchers.parse_farside(page)
        self.assertEqual(done, [("2026-12-08", 418.2), ("2026-12-09", 177.1)])
        self.assertEqual(prov, ("2026-12-10", -86.3, 1))

    def test_farside_complete_last_row(self):
        page = frow("09 Dec 2026", "50.0", "177.1") + frow("10 Dec 2026", "(1,234.5)", "(40.8)")
        done, prov = fetchers.parse_farside(page)
        self.assertIsNone(prov)
        self.assertEqual(done[-1], ("2026-12-10", -40.8))

    def test_sbv(self):
        t = ('<div>công bố tỷ giá trung tâm ..., áp dụng cho ngày 11/12/2026 như sau:</div><table><tr>'
             '<td title="1 Đô la Mỹ ="><strong>1 Đô la Mỹ =</strong></td>\n <td title="25689">25.689 VND</td></tr>')
        self.assertEqual(fetchers.parse_sbv(t), ("2026-12-11", 25689.0))
        with self.assertRaises(FetchError):
            fetchers.parse_sbv("<html>trang đổi cấu trúc</html>")

    def test_nso(self):
        t = ("<p>Chỉ số giá tiêu dùng (CPI) tháng Mười Một giảm 1,41% so với tháng trước; tăng 2,94% so với tháng "
             "12/2025 và tăng 3,14% so với cùng kỳ năm trước. Bình quân mười một tháng năm 2026, CPI tăng 4,44%; "
             "lạm phát cơ bản tăng 4,19%.</p><p>Tính chung mười một tháng năm 2026, kim ngạch xuất khẩu hàng hóa "
             "đạt 564,68 tỷ USD, tăng 31,0% so với cùng kỳ năm trước.</p><p>Cán cân thương mại hàng hóa tháng Mười "
             "Một xuất siêu 4,24 tỷ USD. Cán cân thương mại hàng hóa nhập siêu 7,81 tỷ USD.</p><p>Vốn đầu tư trực "
             "tiếp nước ngoài thực hiện tại Việt Nam mười một tháng năm 2026 ước đạt 26,80 tỷ USD, tăng 13,6% so "
             "với cùng kỳ.</p><p>Tính chung mười một tháng năm 2026, vốn đầu tư thực hiện từ nguồn ngân sách nhà "
             "nước ước đạt 1.913,7 nghìn tỷ đồng, bằng 77,4% kế hoạch năm.</p>")
        f = fetchers.parse_nso(t)
        self.assertEqual(f["cpi_mom"], -1.41)
        self.assertEqual(f["cpi_yoy"], 3.14)
        self.assertEqual(f["cpi_avg_ytd"], 4.44)
        self.assertEqual(f["core_avg_ytd"], 4.19)
        self.assertEqual(f["export_ytd"], 564.68)
        self.assertEqual(f["export_ytd_growth"], 31.0)
        self.assertEqual(f["trade_balance_ytd"], -7.81)
        self.assertEqual(f["fdi_disbursed_ytd"], 26.8)
        self.assertEqual(f["public_invest_ytd"], 1913.7)
        self.assertEqual(f["public_invest_pct_plan"], 77.4)

    def test_nso_latest_url(self):
        b = "https://www.nso.gov.vn/bai-top/2026/"
        h = (f'<a href="{b}12/bao-cao-tinh-hinh-kinh-te-xa-hoi-thang-muoi-mot-va-11-thang-nam-2026/">'
             f'<a href="{b}10/bao-cao-tinh-hinh-kinh-te-xa-hoi-quy-iii-va-9-thang-nam-2026/">'
             f'<a href="https://www.nso.gov.vn/bai-top/2026/01/bao-cao-tinh-hinh-kinh-te-xa-hoi-quy-iv-va-nam-2025/">')
        (key, url) = fetchers.nso_latest_url(h)
        self.assertEqual(key, (2026, 11))
        self.assertIn("thang-muoi-mot", url)


class Transforms(unittest.TestCase):
    def test_monthly_yoy_and_month_end(self):
        s = [(f"2025-{m:02d}-01", 100.0) for m in range(1, 13)] + [("2026-01-01", 103.0)]
        out = collect.transform(s, {"transform": "yoy"}, "monthly")
        self.assertEqual(out, [("2026-01-31", 3.0)])

    def test_diff_skips_gaps(self):
        s = [("2026-09-01", 100.0), ("2026-11-01", 94.0), ("2026-12-01", 90.0)]
        out = collect.transform(s, {"transform": "diff"}, "monthly")
        self.assertEqual(out, [("2026-12-31", -4.0)])

    def test_quarter_end_and_scale(self):
        out = collect.transform([("2026-07-01", 2000.0)], {"scale": 0.001}, "quarterly")
        self.assertEqual(out, [("2026-09-30", 2.0)])

    def test_derived_helpers(self):
        a = [("2026-12-09", 10.0), ("2026-12-10", 11.0), ("2026-12-11", 12.0)]
        b = [("2026-12-09", 1.0), ("2026-12-11", 2.0)]
        self.assertEqual(collect.asof_join(a, b, lambda x, y: x - y), [("2026-12-09", 9.0), ("2026-12-10", 10.0),
                                                                        ("2026-12-11", 10.0)])
        self.assertEqual(collect.asof_join(a, b, lambda x, y: x - y, 0), [("2026-12-09", 9.0), ("2026-12-11", 10.0)])
        self.assertEqual(collect.rolling(a, 2, sum)[-1], ("2026-12-11", 23.0))

    def test_store_trims_three_years(self):
        out = store.merge([("2023-01-01", 1.0), ("2026-01-01", 2.0)], [("2026-01-01", 3.0)], TODAY)
        self.assertEqual(out, [("2026-01-01", 3.0)])


class Quality(unittest.TestCase):
    IND = {"id": "x", "range": [10, 100], "maxJump": 5, "chg": "pct", "freq": "daily"}

    def test_ok(self):
        self.assertEqual(qc.check(self.IND, 50, "2026-12-10", 49, TODAY, STALE), ("ok", []))

    def test_out_of_range(self):
        st, why = qc.check(self.IND, 500, "2026-12-10", None, TODAY, STALE)
        self.assertEqual(st, "suspect")
        self.assertIn("ngoài ngưỡng", why[0])

    def test_jump_then_confirmed(self):
        self.assertEqual(qc.check(self.IND, 60, "2026-12-11", 50, TODAY, STALE)[0], "suspect")
        self.assertEqual(qc.check(self.IND, 60, "2026-12-11", 50, TODAY, STALE, confirmed=True)[0], "ok")

    def test_stale_by_frequency(self):
        self.assertEqual(qc.check(self.IND, 50, "2026-12-01", 50, TODAY, STALE)[0], "stale")
        monthly = dict(self.IND, freq="monthly")
        self.assertEqual(qc.check(monthly, 50, "2026-11-30", 50, TODAY, STALE)[0], "ok")

    def test_crosscheck(self):
        self.assertEqual(qc.crosscheck(1660.1, 1660.1, 0.5), (0.0, True))
        self.assertFalse(qc.crosscheck(1700, 1660.1, 0.5)[1])

    def test_change(self):
        s = [("2026-11-10", 100.0), ("2026-12-10", 110.0), ("2026-12-11", 121.0)]
        self.assertEqual(qc.change(s, "pct"), {"type": "pct", "d1": 10.0, "d30": 21.0})


class Manual(unittest.TestCase):
    def test_requires_source_link_and_date(self):
        ok = {"value": 2, "asOf": "2026-12-09", "source": "Nguồn A", "url": "https://a.vn/x"}
        r = fetchers.manual({}, {"manual_entry": ok})
        self.assertEqual(r["series"], [("2026-12-09", 2.0)])
        for bad in ({**ok, "url": ""}, {**ok, "asOf": "9/12"}, {**ok, "source": ""}):
            with self.assertRaises(FetchError):
                fetchers.manual({}, {"manual_entry": bad})
        with self.assertRaises(FetchError):
            fetchers.manual({}, {"manual_entry": None})


class Pipeline(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.old_hist = collect.HIST
        collect.HIST = Path(self.tmp.name)
        self.saved = dict(fetchers.FETCHERS)

    def tearDown(self):
        collect.HIST = self.old_hist
        collect.FETCHERS.clear()
        collect.FETCHERS.update(self.saved)
        self.tmp.cleanup()

    def ind(self):
        return {"id": "t", "name": "Thử", "group": "vn", "unit": "điểm", "freq": "daily", "chg": "pct",
                "range": [1, 10000], "maxJump": 8, "source": {"fetcher": "hong", "params": {}},
                "fallbacks": [{"fetcher": "tot", "params": {}}]}

    def run_one(self, ind):
        return collect.run_indicator(ind, {}, [], {}, TODAY, STALE, "2026-12-11 15:30")

    def test_fallback_when_primary_fails(self):
        def hong(p, c):
            raise FetchError("HTTP 503")

        def tot(p, c):
            return {"series": [("2026-12-10", 100.0), ("2026-12-11", 101.0)], "asOf": "2026-12-11",
                    "url": "https://b.vn", "label": "Nguồn B"}
        collect.FETCHERS.update({"hong": hong, "tot": tot})
        e = self.run_one(self.ind())
        self.assertEqual((e["value"], e["status"], e["source"], e["fallbackUsed"]), (101.0, "ok", "Nguồn B", True))
        self.assertIn("hong: HTTP 503", e["errors"])
        self.assertIn("đang dùng nguồn dự phòng", e["reasons"])
        self.assertEqual(store.load(collect.HIST, "t")[-1], ("2026-12-11", 101.0))

    def test_all_fail_keeps_last_value_as_error(self):
        store.save(collect.HIST, "t", [("2026-12-10", 99.0)])

        def hong(p, c):
            raise FetchError("timeout")
        collect.FETCHERS.update({"hong": hong, "tot": hong})
        e = self.run_one(self.ind())
        self.assertEqual((e["value"], e["status"], e["asOf"]), (99.0, "error", "2026-12-10"))

    def test_suspect_point_not_saved(self):
        store.save(collect.HIST, "t", [("2026-12-10", 100.0)])

        def tot(p, c):
            return {"series": [("2026-12-11", 150.0)], "asOf": "2026-12-11", "url": "https://b.vn", "label": "B"}
        collect.FETCHERS.update({"hong": tot})
        e = self.run_one(self.ind())
        self.assertEqual(e["status"], "suspect")
        self.assertEqual(store.load(collect.HIST, "t"), [("2026-12-10", 100.0)])

    def test_parser_crash_is_caught(self):
        def vo(p, c):
            return {}["khong-co"]
        collect.FETCHERS.update({"hong": vo, "tot": vo})
        e = self.run_one(self.ind())
        self.assertEqual(e["status"], "error")
        self.assertIn("lỗi đọc dữ liệu", e["errors"][0])


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    unittest.main(verbosity=1)
