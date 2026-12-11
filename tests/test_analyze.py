"""Test bộ phân tích (không cần mạng)."""
import json
import sys
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "collector"))

import analyze  # noqa: E402
import store  # noqa: E402

TODAY = date(2026, 12, 11)
RULES = json.loads((ROOT / "config" / "rules.json").read_text(encoding="utf-8"))


def make_world(tmp):
    """Thế giới giả lập giống 11/12/2026: Fed 4%, DXY 105 tăng, BTC 46k dưới TB 200 phiên, Brent 90."""
    hist = Path(tmp)
    spec = {  # id: (giá trị hiện tại, giá trị 250 ngày trước, đơn vị, kiểu thay đổi)
        "fed_upper": (4.0, 4.0, "%", "abs"), "dxy": (105.2, 80.0, "điểm", "pct"), "us10y": (4.9, 4.9, "%", "abs"),
        "real10y": (2.8, 2.8, "%", "abs"), "vix": (27.0, 27.0, "điểm", "pct"), "brent": (90.0, 90.0, "USD/thùng", "pct"),
        "btc": (46000.0, 90000.0, "USD", "pct"), "us_core_cpi_yoy": (2.9, 2.9, "%", "abs"),
        "us_unemployment": (4.0, 4.0, "%", "abs"), "usdjpy": (161.0, 161.0, "JPY", "pct"),
        "btc_etf_flow_20d": (-4900.0, -4900.0, "triệu USD", "abs"), "btc_funding": (0.001, 0.001, "%", "abs"),
        "spx": (7000.0, 7300.0, "điểm", "pct"), "fed_dots_hikes_next_year": (2.0, 2.0, "lần", "abs"),
    }
    inds = {}
    for k, (now, old, unit, kind) in spec.items():
        series = []
        for i in range(250, -1, -1):
            d = (TODAY - timedelta(days=i)).isoformat()
            series.append((d, old + (now - old) * (250 - i) / 250))
        store.save(hist, k, series)
        inds[k] = {"id": k, "name": k, "unit": unit, "value": now, "status": "ok", "asOf": TODAY.isoformat(),
                   "source": "thử", "url": "https://x", "chg": {"type": kind}}
    inds["vn_interbank_on"] = {"id": "vn_interbank_on", "name": "LNH", "unit": "%", "value": None, "status": "missing"}
    return {"generatedAt": "2026-12-11 15:30", "indicators": inds}, hist


class Helpers(unittest.TestCase):
    def test_interp(self):
        pts = [[95, 85], [100, 60], [105, 30], [110, 10]]
        self.assertEqual(analyze.interp(90, pts), 85)
        self.assertEqual(analyze.interp(102.5, pts), 45)
        self.assertEqual(analyze.interp(200, pts), 10)

    def test_fmt_vietnamese(self):
        self.assertEqual(analyze.fmt(26250), "26.250")
        self.assertEqual(analyze.fmt(4.93), "4,93")
        self.assertEqual(analyze.fmt(-14212.48, "tỷ đồng"), "-14.212 tỷ đồng")
        self.assertEqual(analyze.fmt(0.0009), "0,0009")
        self.assertEqual(analyze.fmt(4.0), "4")

    def test_chg_unit(self):
        self.assertEqual(analyze.chg_unit("abs", "%"), "điểm %")
        self.assertEqual(analyze.chg_unit("pct", "VND"), "%")


class Engine(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.latest, self.hist = make_world(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def run_(self, overrides=None):
        return analyze.run(self.latest, RULES, self.hist, overrides, TODAY)

    def test_factor_has_basis_and_trend(self):
        f = self.run_()["factors"]["dxy"]
        self.assertTrue(f["available"])
        self.assertEqual(f["basedOn"][0]["id"], "dxy")
        self.assertLess(f["trendAdj"], 0)  # USD tăng trong 30 ngày -> trừ điểm

    def test_alternative_input_and_missing(self):
        F = self.run_()["factors"]
        self.assertEqual(F["us_inflation"]["basedOn"][0]["id"], "us_core_cpi_yoy")  # chưa có PCE -> dùng CPI lõi
        self.assertFalse(F["vn_interbank"]["available"])
        self.assertFalse(F["credit_stress"]["available"])

    def test_ma_gap(self):
        F = self.run_()["factors"]
        self.assertLess(F["btc_trend"]["x"], 0)
        self.assertLess(F["btc_trend"]["score"], 25)  # thấp hơn TB 200 phiên trên 15% -> dưới 25 điểm

    def test_alert_states(self):
        A = self.run_()["alerts"]
        active = {a["id"] for a in A["active"]}
        self.assertIn("dxy_strong", active)
        self.assertIn("etf_outflow", active)
        self.assertIn("interbank_high", {a["id"] for a in A["unevaluated"]})
        self.assertEqual(A["active"][0]["level"], "warn")  # sắp theo mức độ
        dx = next(a for a in A["active"] if a["id"] == "dxy_strong")
        self.assertIn("105,2", dx["conditions"][0]["text"])

    def test_scenarios_sum_100(self):
        S = self.run_()["scenarios"]["items"]
        self.assertEqual(sum(s["probability"] for s in S), 100)
        self.assertTrue(all(s["probability"] >= RULES["scenarioMin"] for s in S))

    def test_allocation_within_bands(self):
        res = self.run_()
        for pid, prof in RULES["allocation"]["profiles"].items():
            cls = {c["id"]: c for c in res["allocation"][pid]["classes"]}
            self.assertEqual(sum(c["pct"] for c in cls.values()), 100)
            self.assertGreaterEqual(cls["cash"]["pct"], prof["cashMin"])
            for k, (lo, hi) in prof["bands"].items():
                self.assertTrue(lo - 1 <= cls[k]["pct"] <= hi, (pid, k, cls[k]["pct"]))
            self.assertEqual(cls["real_estate"]["pct"], prof["bands"]["real_estate"][0])  # BĐS thiếu dữ liệu -> cận dưới

    def test_prd_inputs_change_conclusions(self):
        """PRD tiêu chí 7: đổi Fed 2%, DXY 96, BTC 95k, Brent 65 -> điểm và nhận định đổi theo."""
        a = self.run_()
        b = self.run_({"fed_upper": 2, "dxy": 96, "btc": 95000, "brent": 65})
        self.assertGreater(b["assets"]["crypto"]["macro"], a["assets"]["crypto"]["macro"] + 10)
        self.assertGreater(b["assets"]["crypto"]["market"], a["assets"]["crypto"]["market"])
        self.assertGreater(b["overall"]["score"], a["overall"]["score"] + 5)
        self.assertNotEqual(a["pillars"]["fed_policy"]["label"], b["pillars"]["fed_policy"]["label"])
        self.assertNotEqual(a["assets"]["crypto"]["text"], b["assets"]["crypto"]["text"])
        self.assertNotIn("dxy_strong", {x["id"] for x in b["alerts"]["active"]})
        pa = {s["id"]: s["probability"] for s in a["scenarios"]["items"]}
        pb = {s["id"]: s["probability"] for s in b["scenarios"]["items"]}
        self.assertGreater(pb["bull"], pa["bull"])
        self.assertEqual(b["factors"]["fed_rate"]["basedOn"][0]["source"], "Giả lập (thử quy tắc)")

    def test_extreme_stress_turns_bearish(self):
        """GĐ6: kịch bản cực đoan -> cảnh báo nguy hiểm bật, kịch bản tiêu cực dẫn đầu, phân bổ phòng thủ hơn."""
        a = self.run_()
        b = self.run_({"us10y": 5.6, "brent": 120, "vix": 40})
        danger = {x["id"] for x in b["alerts"]["active"] if x["level"] == "danger"}
        self.assertTrue({"us10y_extreme", "oil_extreme", "vix_extreme"} <= danger)
        self.assertEqual(b["scenarios"]["top"], "bear")
        cash = lambda r: next(c["pct"] for c in r["allocation"]["balanced"]["classes"] if c["id"] == "cash")  # noqa: E731
        self.assertGreaterEqual(cash(b), cash(a))
        self.assertLess(b["overall"]["score"], a["overall"]["score"])

    def test_pillar_trend(self):
        """Xu hướng trụ cột: so với điểm tính từ số liệu 7 ngày trước."""
        P = self.run_()["pillars"]
        self.assertEqual(P["global_growth"]["trend"]["dir"], "flat")  # đầu vào không đổi
        self.assertEqual(P["global_growth"]["trend"]["days"], 7)
        up = self.run_({"btc": 95000})["pillars"]["crypto"]["trend"]  # BTC bật mạnh hôm nay
        self.assertEqual(up["dir"], "up")
        self.assertGreater(up["delta"], 2)
        down = self.run_({"btc": 20000})["pillars"]["crypto"]["trend"]
        self.assertIn(down["dir"], ("down", "flat"))  # đã ở đáy thang điểm thì có thể không giảm thêm

    def test_unusable_status_ignored(self):
        self.latest["indicators"]["dxy"]["status"] = "suspect"
        res = self.run_()
        self.assertFalse(res["factors"]["dxy"]["available"])
        self.assertIn("dxy_strong", {a["id"] for a in res["alerts"]["unevaluated"]})


if __name__ == "__main__":
    unittest.main()
