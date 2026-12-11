"""Giai đoạn 0 — đối chiếu: đọc số từ nguồn chính thức thay thế (Treasury, NY Fed, BLS) và quy đổi giá vàng SJC.

Chạy:  python -I probe_crosscheck.py
"""
import json
import re
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from probe_sources import http, VN_TZ, YH, p_yahoo  # noqa: E402

sys.stdout.reconfigure(encoding="utf-8")
MONTH = datetime.now(VN_TZ).strftime("%Y%m")
TRE = "https://home.treasury.gov/resource-center/data-chart-center/interest-rates/pages/xml?data={}&field_tdr_date_value_month=" + MONTH


def last_treasury(kind, field):
    _, raw, _ = http(TRE.format(kind), timeout=40)
    t = raw.decode(errors="ignore")
    dates = re.findall(r"<d:NEW_DATE[^>]*>([^<]+)</d:NEW_DATE>", t)
    vals = re.findall(rf"<d:{field}[^>]*>([^<]+)</d:{field}>", t)
    return vals[-1], dates[-1][:10]


def main():
    print("US10Y (Treasury):", *last_treasury("daily_treasury_yield_curve", "BC_10YEAR"))
    print("US2Y  (Treasury):", *last_treasury("daily_treasury_yield_curve", "BC_2YEAR"))
    print("US30Y (Treasury):", *last_treasury("daily_treasury_yield_curve", "BC_30YEAR"))
    print("Lãi suất thực 10Y (Treasury):", *last_treasury("daily_treasury_real_yield_curve", "TC_10YEAR"))

    _, raw, _ = http("https://markets.newyorkfed.org/api/rates/all/latest.json", timeout=40)
    for r in json.loads(raw)["refRates"]:
        if r["type"] in ("EFFR", "SOFR"):
            extra = f'dải mục tiêu {r.get("targetRateFrom")}–{r.get("targetRateTo")}' if r["type"] == "EFFR" else ""
            print(f'{r["type"]} (NY Fed): {r.get("percentRate")} ngày {r["effectiveDate"]} {extra}')

    _, raw, _ = http("https://api.bls.gov/publicAPI/v1/timeseries/data/LNS14000000", timeout=40)
    d = json.loads(raw)["Results"]["series"][0]["data"][0]
    print(f'Thất nghiệp (BLS): {d["value"]}% kỳ {d["periodName"]} {d["year"]}')

    # Quy đổi vàng thế giới sang VND/lượng để tính chênh lệch SJC (1 lượng = 37,5 g = 1,20565 oz)
    gold, _, _ = p_yahoo(http(YH.format("GC%3DF"))[1])
    _, raw, _ = http("https://www.vietcombank.com.vn/api/exchangerates?date=" + datetime.now(VN_TZ).strftime("%Y-%m-%d"))
    usd_sell = float([x for x in json.loads(raw)["Data"] if x["currencyCode"] == "USD"][0]["sell"])
    world_vnd = gold * 1.20565 * usd_sell / 1e6
    print(f"Vàng thế giới quy đổi: {gold} USD/oz × 1,20565 × {usd_sell:,.0f} = {world_vnd:.1f} triệu đồng/lượng")
    print(f"Chênh lệch SJC bán 135,3 tr: {135.3 - world_vnd:.1f} triệu đồng/lượng")


if __name__ == "__main__":
    main()
