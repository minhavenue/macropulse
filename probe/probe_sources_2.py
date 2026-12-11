"""Giai đoạn 0 — lượt 2: thử lại FRED theo nhiều cách + nguồn bất động sản VN + kiểm tra P/E.

Chạy:  python -I probe_sources_2.py
Kết quả: in bảng + ghi ket-qua-thu-nguon-2.json cạnh script.
"""
import json
import sys
import time
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from probe_sources import http, VN_TZ, NOW, p_vnd, p_contains  # noqa: E402

sys.stdout.reconfigure(encoding="utf-8")
OUT = Path(__file__).with_name("ket-qua-thu-nguon-2.json")
D60 = datetime.fromtimestamp(NOW - 60 * 86400, VN_TZ).strftime("%Y-%m-%d")


def show(raw, n=300):
    return raw[:n].decode(errors="ignore").replace("\n", " ")


TESTS = [
    # --- FRED: chạy tuần tự, timeout dài, thêm cosd để file nhỏ
    ("FRED", "fredgraph CSV (tuần tự, 60s)", f"https://fred.stlouisfed.org/graph/fredgraph.csv?id=DGS10&cosd={D60}", {"timeout": 60}),
    ("FRED", "fredgraph CSV qua http/1 khác UA", f"https://fred.stlouisfed.org/graph/fredgraph.csv?id=UNRATE&cosd={D60}",
     {"timeout": 60, "headers": {"User-Agent": "MacroPulse/0.1 (personal research)"}}),
    ("FRED", "API chính thức (không khóa, chỉ thử kết nối)", "https://api.stlouisfed.org/fred/series/observations?series_id=DGS10&file_type=json", {"timeout": 40}),
    ("FRED", "Trang chủ FRED", "https://fred.stlouisfed.org/", {"timeout": 40}),
    ("Thay thế", "Bộ Tài chính Mỹ – lợi suất (XML)", "https://home.treasury.gov/resource-center/data-chart-center/interest-rates/pages/xml?data=daily_treasury_yield_curve&field_tdr_date_value_month=" + datetime.now(VN_TZ).strftime("%Y%m"), {"timeout": 40}),
    ("Thay thế", "Bộ Tài chính Mỹ – lãi suất thực (XML)", "https://home.treasury.gov/resource-center/data-chart-center/interest-rates/pages/xml?data=daily_treasury_real_yield_curve&field_tdr_date_value_month=" + datetime.now(VN_TZ).strftime("%Y%m"), {"timeout": 40}),
    ("Thay thế", "BLS API v1 (thất nghiệp, không khóa)", "https://api.bls.gov/publicAPI/v1/timeseries/data/LNS14000000", {"timeout": 40}),
    ("Thay thế", "NY Fed – EFFR/SOFR", "https://markets.newyorkfed.org/api/rates/all/latest.json", {"timeout": 40}),
    # --- P/E
    ("Việt Nam", "P/E VN-Index (VNDirect ratios)", "https://api-finfo.vndirect.com.vn/v4/ratios/latest?filter=itemCode:51003&where=code:VNINDEX&order=reportDate&fields=value,reportDate", {}),
    # --- Bất động sản VN
    ("BĐS", "Chỉ số ngành BĐS VNREAL (VNDirect)", "https://api-finfo.vndirect.com.vn/v4/vnmarket_prices?sort=date&q=code:VNREAL&size=3", {}),
    ("BĐS", "Cổ phiếu VHM (VNDirect)", "https://api-finfo.vndirect.com.vn/v4/stock_prices?sort=date&q=code:VHM&size=2", {}),
    ("BĐS", "Cổ phiếu NVL (VNDirect)", "https://api-finfo.vndirect.com.vn/v4/stock_prices?sort=date&q=code:NVL&size=2", {}),
    ("BĐS", "Trái phiếu DN – HNX (cbonds)", "https://cbonds.hnx.vn/", {}),
    ("BĐS", "VBMA (báo cáo TPDN)", "https://vbma.org.vn/vi/market-reports", {}),
    ("BĐS", "Bộ Xây dựng", "https://moc.gov.vn/", {}),
    ("BĐS", "Batdongsan.com.vn (báo cáo thị trường)", "https://batdongsan.com.vn/phan-tich-danh-gia", {}),
    ("BĐS", "Savills VN (nghiên cứu)", "https://www.savills.com.vn/research", {}),
    ("BĐS", "CBRE VN (nghiên cứu)", "https://www.cbrevietnam.com/vi-vn/insights", {}),
    ("BĐS", "DKRA (báo cáo)", "https://dkra.vn/", {}),
    ("BĐS", "Lãi suất vay mua nhà – Vietcombank", "https://www.vietcombank.com.vn/vi-VN/KHCN/Cong-cu-tien-ich/KHCN---Lai-suat", {}),
]


def run(t):
    group, name, url, kw = t
    rec = {"nhom": group, "ten": name, "url": url}
    try:
        status, raw, sec = http(url, **kw)
        rec.update(http=status, giay=sec, bytes=len(raw), mau=show(raw))
        rec["ok"] = status == 200
        if rec["ok"] and ("vnmarket_prices" in url or "stock_prices" in url):
            try:
                v, d, _ = p_vnd(raw)
                rec.update(gia_tri=v, ngay_so_lieu=d)
            except Exception as e:  # noqa: BLE001
                rec.update(ok=False, loi=f"parse: {e}")
    except Exception as e:  # noqa: BLE001
        rec.update(ok=False, loi=f"{type(e).__name__}: {str(e)[:160]}")
    return rec


def main():
    results = []
    for t in TESTS:  # tuần tự, tránh bị chặn vì gọi dồn dập
        results.append(run(t))
        time.sleep(1)
    OUT.write_text(json.dumps({"chay_luc": datetime.now(VN_TZ).isoformat(), "ket_qua": results},
                              ensure_ascii=False, indent=2), encoding="utf-8")
    for r in results:
        mark = "OK " if r.get("ok") else "LỖI"
        detail = r.get("gia_tri") or r.get("loi") or f'HTTP {r.get("http")} {r.get("bytes")}B {r.get("giay")}s'
        print(f"[{mark}] {r['nhom']:<9} {r['ten']:<42} {detail}")
        print(f"        mẫu: {r.get('mau', '')[:160]}")


if __name__ == "__main__":
    main()
