"""Soi cấu trúc các nguồn phải đọc web (NHNN, Farside, VNDirect, VCB, Cục Thống kê) để viết bộ đọc.

Chạy: python -I inspect_pages.py <thư_mục_ra>
Lưu HTML/JSON thô vào thư mục ra (scratchpad) và in các đoạn liên quan.
"""
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from probe_sources import http  # noqa: E402

sys.stdout.reconfigure(encoding="utf-8")
OUT = Path(sys.argv[1])
OUT.mkdir(parents=True, exist_ok=True)


def save(name, raw):
    (OUT / name).write_bytes(raw)


def around(text, kw, width=700, maxn=3):
    out = []
    for m in list(re.finditer(re.escape(kw), text, re.I))[:maxn]:
        s = max(0, m.start() - 200)
        out.append(re.sub(r"\s+", " ", text[s:m.start() + width]))
    return out


# 1. NHNN
_, raw, _ = http("https://www.sbv.gov.vn/", timeout=40)
save("sbv.html", raw)
t = raw.decode(errors="ignore")
print("=== NHNN: tỷ giá trung tâm ===")
for s in around(t, "trung tâm", maxn=2):
    print(" ...", s[:600])
print("=== NHNN: liên ngân hàng ===")
for s in around(t, "Qua đêm", maxn=2):
    print(" ...", s[:700])

# 2. Farside
_, raw, _ = http("https://farside.co.uk/btc/", timeout=40)
save("farside.html", raw)
t = raw.decode(errors="ignore")
rows = re.findall(r"<tr[^>]*>(.*?)</tr>", t, re.S)
print(f"\n=== Farside: {len(rows)} dòng <tr> ===")
for r in rows[:3] + rows[-6:]:
    cells = [re.sub(r"<[^>]+>|\s+", " ", c).strip() for c in re.findall(r"<t[dh][^>]*>(.*?)</t[dh]>", r, re.S)]
    print(" ", cells)

# 3. VNDirect: trường dữ liệu và độ dài lịch sử
_, raw, _ = http("https://api-finfo.vndirect.com.vn/v4/vnmarket_prices?sort=date&q=code:VNINDEX~date:gte:2025-12-01&size=400")
j = json.loads(raw)
print(f"\n=== VNDirect VNINDEX: {len(j['data'])} phiên, trường: {list(j['data'][0])}")
print("  mới nhất:", j["data"][0])
_, raw, _ = http("https://api-finfo.vndirect.com.vn/v4/foreigns?sort=tradingDate&q=code:VNINDEX~tradingDate:gte:2026-11-01&size=100")
j = json.loads(raw)
print(f"=== VNDirect khối ngoại: {len(j['data'])} phiên, trường: {list(j['data'][0])}")

# 4. VCB theo ngày cũ (để nạp lịch sử)
_, raw, _ = http("https://www.vietcombank.com.vn/api/exchangerates?date=2026-11-03")
usd = [x for x in json.loads(raw)["Data"] if x["currencyCode"] == "USD"]
print("\n=== VCB ngày 2026-11-03:", usd[0] if usd else "không có")

# 5. Cục Thống kê: link báo cáo tháng mới nhất
_, raw, _ = http("https://www.nso.gov.vn/", timeout=40)
save("nso.html", raw)
t = raw.decode(errors="ignore")
links = sorted(set(re.findall(r'href="([^"]*bao-cao-tinh-hinh-kinh-te[^"]*)"', t)))
print("\n=== Cục Thống kê: link báo cáo ===")
for l in links[:5]:
    print(" ", l)
