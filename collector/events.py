"""Lịch sự kiện vĩ mô -> data/events.json.

Nguồn tự động: lịch họp FOMC (Fed), lịch họp chính sách BOJ, lịch công bố BEA (PCE, GDP),
FRED release dates (CPI, việc làm) khi có khóa. Sự kiện Việt Nam: lịch định kỳ theo quy định
(Cục Thống kê công bố số liệu kinh tế - xã hội ngày 6 hằng tháng) + sự kiện nhập tay data/events_manual.json.
Mỗi sự kiện ghi rõ nguồn và cách có (đọc từ trang chính thức / ước tính theo lịch định kỳ / nhập tay).
"""
import json
import re
import sys
from datetime import date, datetime, timedelta, timezone
from html import unescape
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import net  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
VN_TZ = timezone(timedelta(hours=7))
MONTHS = {m: i for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}
FOMC_URL = "https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm"
BOJ_URL = "https://www.boj.or.jp/en/mopo/mpmsche_minu/index.htm"
BEA_URL = "https://www.bea.gov/news/schedule"
NSO_URL = "https://www.nso.gov.vn/bao-cao-tinh-hinh-kinh-te-xa-hoi-hang-thang/"


def month_no(token):
    return MONTHS.get(token.strip().lower()[:3])


def ev(d, title, region, impact, source, url, method, note=""):
    return {"date": d.isoformat(), "title": title, "region": region, "impact": impact,
            "source": source, "url": url, "method": method, "note": note}


def parse_fomc(html):
    out = []
    blocks = re.split(r"<h4><a id=\"\d+\">(\d{4}) FOMC Meetings</a></h4>", html)
    for i in range(1, len(blocks), 2):
        year, body = int(blocks[i]), blocks[i + 1]
        for mon, dts in re.findall(r"fomc-meeting__month[^>]*><strong>([^<]+)</strong>.*?fomc-meeting__date[^>]*>([^<]+)<",
                                   body, re.S):
            if "notation" in dts.lower() or "unscheduled" in dts.lower():
                continue
            days = re.findall(r"\d+", dts)
            if not days:
                continue
            m = month_no(mon.split("/")[-1])
            if not m:
                continue
            sep = "*" in dts
            d = date(year, m, int(days[-1]))
            out.append(ev(d, "Fed (FOMC) công bố lãi suất" + (" + dự báo kinh tế, dot plot" if sep else ""),
                          "global", "high", "Cục Dự trữ Liên bang Mỹ (Fed)", FOMC_URL, "Đọc từ lịch chính thức"))
    return out


def parse_boj(html):
    out = []
    for year, body in re.findall(r"<h2 id=\"p(\d{4})\">\d{4}</h2>(.*?)</table>", html, re.S):
        for row in re.findall(r"<tr>\s*<td>(.*?)</td>\s*<td>(.*?)</td>", body, re.S):
            cell = unescape(re.sub(r"\s+", " ", row[0]))
            pairs = re.findall(r"([A-Z][a-z]{2,4})\.?\s+(\d{1,2})", cell)
            nums = re.findall(r"\b(\d{1,2})\b", cell)
            if not pairs or not nums:
                continue
            m = month_no(pairs[-1][0])
            if not m:
                continue
            d = date(int(year), m, int(nums[-1]))
            outlook = row[1].strip() not in ("-", "")
            out.append(ev(d, "BOJ (Nhật) công bố chính sách tiền tệ" + (" + báo cáo triển vọng" if outlook else ""),
                          "global", "high", "Ngân hàng Trung ương Nhật Bản (BOJ)", BOJ_URL, "Đọc từ lịch chính thức",
                          "Ảnh hưởng tới carry trade đồng yên"))
    return out


BEA_WATCH = [("Personal Income and Outlays", "Mỹ công bố PCE (thước đo lạm phát Fed theo dõi)", "high"),
             ("GDP", "Mỹ công bố GDP", "medium")]


def parse_bea(html, today):
    out = []
    for d_txt, title in re.findall(r'release-date">([A-Za-z]+ \d{1,2})</div>.*?release-title[^>]*>([^<]+)<', html, re.S):
        title = unescape(title).strip()
        hit = next((w for w in BEA_WATCH if title.startswith(w[0]) or (w[0] == "GDP" and title.startswith("GDP"))), None)
        if not hit:
            continue
        mon, day = d_txt.split()
        m = month_no(mon)
        y = today.year + (1 if m < today.month - 1 else 0)
        out.append(ev(date(y, m, int(day)), f"{hit[1]} – {title}", "global", hit[2],
                      "Cục Phân tích Kinh tế Mỹ (BEA)", BEA_URL, "Đọc từ lịch chính thức"))
    return out


FRED_RELEASES = {10: ("Mỹ công bố CPI (lạm phát)", "high"), 50: ("Mỹ công bố báo cáo việc làm (NFP, thất nghiệp)", "high")}


def fred_events(key, today):
    out = []
    for rid, (title, imp) in FRED_RELEASES.items():
        url = ("https://api.stlouisfed.org/fred/release/dates?release_id=%d&api_key=%s&file_type=json"
               "&include_release_dates_with_no_data=true&realtime_start=%s&sort_order=asc&limit=6") % (rid, key, today.isoformat())
        js = net.get_json(url)
        for r in js.get("release_dates", []):
            out.append(ev(date.fromisoformat(r["date"]), title, "global", imp, "FRED (St. Louis Fed)",
                          f"https://fred.stlouisfed.org/releases/calendar?rid={rid}", "Đọc từ lịch chính thức"))
    return out


def nso_events(today, months=4):
    out = []
    y, m = today.year, today.month
    for _ in range(months):
        d = date(y, m, 6)
        if d >= today - timedelta(days=7):
            q = " + GDP quý" if m in (1, 4, 7, 10) else ""
            out.append(ev(d, f"Việt Nam công bố số liệu kinh tế – xã hội tháng {12 if m == 1 else m - 1}{q}", "vietnam",
                          "high" if q else "medium", "Cục Thống kê (Bộ Tài chính)", NSO_URL,
                          "Ước tính theo lịch công bố định kỳ ngày 6 hằng tháng",
                          "Ngày thực tế có thể lệch nếu trùng ngày nghỉ"))
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return out


def manual_events():
    p = ROOT / "data" / "events_manual.json"
    if not p.exists():
        return []
    out = []
    for e in json.loads(p.read_text(encoding="utf-8")).get("events", []):
        if not (e.get("date") and e.get("title") and str(e.get("url", "")).startswith("http") and e.get("source")):
            continue
        out.append(ev(date.fromisoformat(e["date"]), e["title"], e.get("region", "vietnam"), e.get("impact", "medium"),
                      e["source"], e["url"], "Nhập tay", e.get("note", "")))
    return out


def build(today=None, fred_key=None):
    today = today or datetime.now(VN_TZ).date()
    events, errors = [], []
    jobs = [("Fed", lambda: parse_fomc(net.get_text(FOMC_URL))),
            ("BOJ", lambda: parse_boj(net.get_text(BOJ_URL))),
            ("BEA", lambda: parse_bea(net.get_text(BEA_URL), today)),
            ("Cục Thống kê", lambda: nso_events(today)),
            ("Nhập tay", manual_events)]
    if fred_key:
        jobs.append(("FRED", lambda: fred_events(fred_key, today)))
    else:
        errors.append("FRED: thiếu khóa nên chưa có lịch CPI và việc làm Mỹ (trang BLS chặn truy cập tự động)")
    for name, fn in jobs:
        try:
            events += fn()
        except Exception as e:  # noqa: BLE001
            msg = str(e)
            if fred_key:
                msg = msg.replace(fred_key, "***")
            errors.append(f"{name}: {msg[:160]}")
    lo, hi = today - timedelta(days=7), today + timedelta(days=200)
    seen, keep = set(), []
    for e in sorted(events, key=lambda x: (x["date"], x["title"])):
        k = (e["date"], e["title"])
        if k in seen or not (lo.isoformat() <= e["date"] <= hi.isoformat()):
            continue
        seen.add(k)
        keep.append(e)
    return {"generatedAt": datetime.now(VN_TZ).strftime("%Y-%m-%d %H:%M"), "events": keep, "errors": errors}


def main():
    import fetchers
    res = build(fred_key=fetchers._fred_key({"root": ROOT}) or None)
    (ROOT / "data" / "events.json").write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    sys.stdout.reconfigure(encoding="utf-8")
    for e in res["events"]:
        print(e["date"], e["impact"], e["title"], "|", e["method"])
    print("Lỗi:", res["errors"])


if __name__ == "__main__":
    main()
