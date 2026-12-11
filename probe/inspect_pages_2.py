"""Soi tiếp: trang tỷ giá NHNN, lãi suất liên ngân hàng, các dòng ngày của Farside, báo cáo tháng của Cục Thống kê.

Chạy: python -I inspect_pages_2.py <thư_mục_ra>
"""
import re
import sys
import urllib.parse
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from probe_sources import http  # noqa: E402

sys.stdout.reconfigure(encoding="utf-8")
OUT = Path(sys.argv[1])


def clean(s):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", s)).strip()


def around(text, kw, before=150, after=600, maxn=2):
    return [clean(text[max(0, m.start() - before):m.start() + after]) for m in list(re.finditer(kw, text, re.I))[:maxn]]


# Farside: các dòng giữa
t = (OUT / "farside.html").read_text(encoding="utf-8", errors="ignore")
rows = re.findall(r"<tr[^>]*>(.*?)</tr>", t, re.S)
print("=== Farside dòng 3..15 ===")
for r in rows[3:16]:
    print(" ", [clean(c).replace("&nbsp;", "") for c in re.findall(r"<t[dh][^>]*>(.*?)</t[dh]>", r, re.S)][:3], "...",
          [clean(c) for c in re.findall(r"<t[dh][^>]*>(.*?)</t[dh]>", r, re.S)][-1:])

# NHNN trang tỷ giá
url = "https://sbv.gov.vn/" + urllib.parse.quote("tỷ-giá")
st, raw, _ = http(url, timeout=40)
(OUT / "sbv_tygia.html").write_bytes(raw)
t = raw.decode(errors="ignore")
print(f"\n=== NHNN trang tỷ giá: HTTP {st}, {len(t)} ký tự ===")
for s in around(t, r"USD", maxn=3):
    print(" ...", s[:400])
api = sorted(set(re.findall(r'["\'](/[^"\']*(?:api|json|ty-gia|tygia|exchange)[^"\']*)["\']', t, re.I)))[:15]
print("  đường dẫn nghi là API:", api)

# NHNN lãi suất liên ngân hàng
for path in ["lãi-suất", "lãi-suất-thị-trường-liên-ngân-hàng"]:
    url = "https://sbv.gov.vn/" + urllib.parse.quote(path)
    st, raw, _ = http(url, timeout=40)
    t = raw.decode(errors="ignore")
    print(f"\n=== NHNN /{path}: HTTP {st}, {len(t)} ký tự ===")
    for s in around(t, r"Qua đêm|qua đêm", maxn=2):
        print(" ...", s[:500])

# Cục Thống kê: báo cáo tháng 11
st, raw, _ = http("https://www.nso.gov.vn/bai-top/2026/12/bao-cao-tinh-hinh-kinh-te-xa-hoi-thang-muoi-mot-va-11-thang-nam-2026/", timeout=60)
(OUT / "nso_t11.html").write_bytes(raw)
t = raw.decode(errors="ignore")
print(f"\n=== Cục Thống kê báo cáo T11: HTTP {st}, {len(t)} ký tự ===")
for kw in [r"CPI bình quân", r"chỉ số giá tiêu dùng \(CPI\) tháng", r"kim ngạch xuất khẩu", r"vốn đầu tư trực tiếp nước ngoài",
           r"thực hiện tại Việt Nam", r"vốn đầu tư thực hiện từ nguồn ngân sách", r"cán cân thương mại"]:
    for s in around(t, kw, before=50, after=450, maxn=1):
        print(f" [{kw}] {s}")
