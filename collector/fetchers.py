"""Các hàm lấy dữ liệu theo nguồn.

Mỗi hàm nhận (params, ctx) và trả dict:
  series : danh sách (ngày 'YYYY-MM-DD', giá trị float) tăng dần theo ngày
  asOf   : thời điểm của số mới nhất ('YYYY-MM-DD' hoặc 'YYYY-MM-DD HH:MM')
  url    : trang người đọc mở được để kiểm (không chứa khóa API)
  label  : tên nguồn hiển thị
  note   : ghi chú thêm (có thể rỗng)
Lỗi thì ném FetchError.
"""
import html
import json
import os
import re
import urllib.parse
from datetime import date, datetime, timedelta, timezone

from net import FetchError, get_json, get_text, http

VN_TZ = timezone(timedelta(hours=7))
BOOTSTRAP = 200  # dưới số điểm này thì lấy lịch sử dài


def _today():
    return datetime.now(VN_TZ).date()


def _ts(epoch, with_time=True):
    d = datetime.fromtimestamp(int(epoch), VN_TZ)
    return d.strftime("%Y-%m-%d %H:%M") if with_time else d.strftime("%Y-%m-%d")


def _long(ctx):
    return ctx.get("hist_len", 0) < BOOTSTRAP


def _num_vn(s):
    """'1.137,17' -> 1137.17 ; '25.689' -> 25689"""
    s = s.strip().replace(".", "").replace(",", ".")
    return float(s)


def _dedupe(series):
    out = {}
    for d, v in series:
        if v is not None:
            out[d] = float(v)
    return sorted(out.items())


def _result(series, url, label, asof=None, note=""):
    series = _dedupe(series)
    if not series:
        raise FetchError("nguồn không trả số nào")
    return {"series": series, "asOf": asof or series[-1][0], "url": url, "label": label, "note": note}


# ---------------- Mỹ và toàn cầu ----------------
def yahoo(p, ctx):
    sym = p["symbol"]
    rng = "3y" if _long(ctx) else "1mo"
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{urllib.parse.quote(sym)}?range={rng}&interval=1d"
    j = get_json(url)
    try:
        r = j["chart"]["result"][0]
    except (KeyError, IndexError, TypeError):
        raise FetchError("Yahoo không trả dữ liệu")
    ts = r.get("timestamp") or []
    closes = (r.get("indicators", {}).get("quote") or [{}])[0].get("close") or []
    series = [(_ts(t, False), c) for t, c in zip(ts, closes) if c is not None]
    m = r.get("meta", {})
    asof = None
    if m.get("regularMarketPrice") is not None and m.get("regularMarketTime"):
        series.append((_ts(m["regularMarketTime"], False), m["regularMarketPrice"]))
        asof = _ts(m["regularMarketTime"])
    return _result(series, f"https://finance.yahoo.com/quote/{urllib.parse.quote(sym)}",
                   "Yahoo Finance (không chính thức)", asof)


def _treasury_entries(kind, year=None, month=None):
    base = "https://home.treasury.gov/resource-center/data-chart-center/interest-rates/pages/xml?data=" + kind
    url = base + (f"&field_tdr_date_value={year}" if month is None else f"&field_tdr_date_value_month={year}{month:02d}")
    t = get_text(url, timeout=40)
    out = []
    for props in re.findall(r"<m:properties>(.*?)</m:properties>", t, re.S):
        d = re.search(r"<d:NEW_DATE[^>]*>(\d{4}-\d{2}-\d{2})", props)
        if d:
            fields = dict(re.findall(r"<d:([A-Z0-9_]+)[^>]*>([-\d.]+)</d:", props))
            out.append((d.group(1), fields))
    return out


def treasury(p, ctx):
    kind, field = p["kind"], p["field"]
    today = _today()
    entries = []
    if _long(ctx):
        for y in range(today.year - 3, today.year + 1):
            entries += _treasury_entries(kind, year=y)
    else:
        prev = today.replace(day=1) - timedelta(days=1)
        entries += _treasury_entries(kind, prev.year, prev.month)
        entries += _treasury_entries(kind, today.year, today.month)
    series = [(d, float(f[field])) for d, f in entries if field in f]
    page = ("https://home.treasury.gov/resource-center/data-chart-center/interest-rates/TextView?type="
            + kind + "&field_tdr_date_value_month=" + today.strftime("%Y%m"))
    return _result(series, page, "Bộ Tài chính Mỹ (U.S. Treasury)")


def nyfed(p, ctx):
    rate, field = p["rate"], p["field"]
    path = {"effr": "unsecured/effr", "sofr": "secured/sofr"}[rate]
    n = 500 if _long(ctx) else 30
    j = get_json(f"https://markets.newyorkfed.org/api/rates/{path}/last/{n}.json")
    series = [(r["effectiveDate"], r.get(field)) for r in j.get("refRates", []) if r.get(field) is not None]
    return _result(series, f"https://www.newyorkfed.org/markets/reference-rates/{rate}", "Fed New York")


def bls(p, ctx):
    sid = p["series"]
    ids = sorted(set(ctx.get("bls_ids") or [sid]))
    j = get_json("https://api.bls.gov/publicAPI/v1/timeseries/data/", method="POST", body={"seriesid": ids}, timeout=40)
    if j.get("status") != "REQUEST_SUCCEEDED":
        raise FetchError("BLS: " + "; ".join(j.get("message") or [])[:150])
    for s in j.get("Results", {}).get("series", []):
        if s.get("seriesID") != sid:
            continue
        series = []
        for r in s.get("data", []):
            if not r.get("period", "").startswith("M") or r["period"] == "M13":
                continue
            try:
                series.append((f'{r["year"]}-{r["period"][1:]}-01', float(r["value"])))
            except ValueError:
                continue
        return _result(series, f"https://data.bls.gov/timeseries/{sid}", "Cục Thống kê Lao động Mỹ (BLS)")
    raise FetchError("BLS không trả chuỗi " + sid)


def _fred_key(ctx):
    k = os.environ.get("FRED_API_KEY", "").strip()
    if not k:
        f = ctx["root"] / ".secrets" / "fred_key.txt"
        if f.exists():
            k = f.read_text(encoding="utf-8").strip()
    return k


def fred(p, ctx):
    sid = p["series"]
    key = _fred_key(ctx)
    if not key:
        raise FetchError("thiếu khóa FRED")
    start = (_today() - timedelta(days=4 * 366 if _long(ctx) else 120)).isoformat()
    q = urllib.parse.urlencode({"series_id": sid, "api_key": key, "file_type": "json", "observation_start": start})
    try:
        j = get_json("https://api.stlouisfed.org/fred/series/observations?" + q, timeout=40)
    except FetchError as e:
        raise FetchError(str(e).replace(key, "***"))
    series = []
    for o in j.get("observations", []):
        if o.get("value") not in (None, "", "."):
            series.append((o["date"], float(o["value"])))
    return _result(series, f"https://fred.stlouisfed.org/series/{sid}", "FRED – Fed St. Louis")


# ---------------- Crypto ----------------
CG = "https://api.coingecko.com/api/v3/"


def coingecko_chart(p, ctx):
    coin = p["coin"]
    days = 365 if _long(ctx) else 30
    j = get_json(CG + f"coins/{coin}/market_chart?vs_currency=usd&days={days}&interval=daily")
    prices = j.get("prices") or []
    series = [(_ts(ms / 1000, False), v) for ms, v in prices]
    asof = _ts(prices[-1][0] / 1000) if prices else None
    return _result(series, f"https://www.coingecko.com/en/coins/{coin}", "CoinGecko", asof)


def coingecko_global(p, ctx):
    d = get_json(CG + "global")["data"]
    if p["field"] == "btc_dominance":
        v = d["market_cap_percentage"]["btc"]
    else:
        v = d["total_market_cap"]["usd"] / 1e9
    return _result([(_ts(d["updated_at"], False), v)], "https://www.coingecko.com/en/global-charts", "CoinGecko",
                   _ts(d["updated_at"]))


def coingecko_stables(p, ctx):
    j = get_json(CG + "coins/markets?vs_currency=usd&ids=tether,usd-coin")
    total = sum(c["market_cap"] for c in j) / 1e9
    return _result([(_today().isoformat(), total)], "https://www.coingecko.com/en/categories/stablecoins",
                   "CoinGecko", note="USDT + USDC")


def funding(p, ctx):
    venue = p["venue"]
    if venue == "binance":
        j = get_json("https://fapi.binance.com/fapi/v1/premiumIndex?symbol=BTCUSDT")
        v, t = float(j["lastFundingRate"]), j["time"] / 1000
        url = "https://www.binance.com/en/futures/funding-history/perpetual/real-time-funding-rate"
    elif venue == "okx":
        d = get_json("https://www.okx.com/api/v5/public/funding-rate?instId=BTC-USDT-SWAP")["data"][0]
        v, t = float(d["fundingRate"]), int(d["fundingTime"]) / 1000
        url = "https://www.okx.com/trade-market/funding/swap"
    else:
        d = get_json("https://api.bybit.com/v5/market/tickers?category=linear&symbol=BTCUSDT")["result"]["list"][0]
        v, t = float(d["fundingRate"]), datetime.now(VN_TZ).timestamp()
        url = "https://www.bybit.com/en/announcement-info/fund-rate/"
    return _result([(_today().isoformat(), v * 100)], url, venue.capitalize(), _ts(t))


def binance_oi(p, ctx):
    j = get_json("https://fapi.binance.com/fapi/v1/openInterest?symbol=BTCUSDT")
    return _result([(_ts(j["time"] / 1000, False), float(j["openInterest"]))],
                   "https://www.binance.com/en/futures/BTCUSDT", "Binance", _ts(j["time"] / 1000))


def bybit_oi(p, ctx):
    d = get_json("https://api.bybit.com/v5/market/tickers?category=linear&symbol=BTCUSDT")["result"]["list"][0]
    return _result([(_today().isoformat(), float(d["openInterest"]))], "https://www.bybit.com/trade/usdt/BTCUSDT",
                   "Bybit", note="OI sàn Bybit (khác quy mô Binance)")


def fng(p, ctx):
    n = 1100 if _long(ctx) else 10
    j = get_json(f"https://api.alternative.me/fng/?limit={n}")
    series = [(_ts(int(d["timestamp"]), False), float(d["value"])) for d in j.get("data", [])]
    return _result(series, "https://alternative.me/crypto/fear-and-greed-index/", "alternative.me")


def _cell(s):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", s))).strip()


def _flow(s):
    s = s.replace(",", "").strip()
    if s in ("", "-"):
        return None
    neg = s.startswith("(") and s.endswith(")")
    v = float(s.strip("()"))
    return -v if neg else v


def parse_farside(text):
    """Trả (các dòng đủ số [(ngày, tổng)], dòng tạm (ngày, tổng, số quỹ chưa báo) hoặc None).

    Ô '-' ở dòng cũ là quỹ chưa ra đời hoặc không giao dịch. Chỉ dòng mới nhất là dòng tạm khi có quỹ
    đã báo số ở dòng trước mà dòng này còn '-'.
    """
    rows = []
    for row in re.findall(r"<tr[^>]*>(.*?)</tr>", text, re.S):
        cells = [_cell(c) for c in re.findall(r"<td[^>]*>(.*?)</td>", row, re.S)]
        if len(cells) < 3:
            continue
        try:
            d = datetime.strptime(cells[0], "%d %b %Y").date().isoformat()
        except ValueError:
            continue  # dòng Total, Average, Maximum, Minimum, tiêu đề
        total = _flow(cells[-1])
        if total is not None:
            rows.append((d, total, cells[1:-1]))
    rows.sort(key=lambda r: r[0])
    provisional = None
    if len(rows) >= 2:
        d, total, cells = rows[-1]
        prev = rows[-2][2]
        missing = sum(1 for i, c in enumerate(cells) if c == "-" and i < len(prev) and prev[i] != "-")
        if missing:
            provisional = (d, total, missing)
            rows = rows[:-1]
    return [(d, t) for d, t, _ in rows], provisional


def farside(p, ctx):
    done, prov = [], None
    if ctx.get("hist_len", 0) < 30:  # trang /btc/ chỉ hiện ~2 tuần; lần đầu lấy trang toàn bộ lịch sử
        try:
            done, prov = parse_farside(get_text("https://farside.co.uk/bitcoin-etf-flow-all-data/", timeout=60))
        except FetchError:
            done = []
    if len(done) < 30:
        done, prov = parse_farside(get_text("https://farside.co.uk/btc/", timeout=40))
    note = ""
    if prov:
        note = f"Ngày {prov[0]} còn {prov[2]} quỹ chưa báo, tạm tính {prov[1]:+.1f} triệu USD (chưa dùng)"
    return _result(done, "https://farside.co.uk/btc/", "Farside Investors (không chính thức)", note=note)


# ---------------- Việt Nam ----------------
def _vcb_day(d):
    j = get_json(f"https://www.vietcombank.com.vn/api/exchangerates?date={d.isoformat()}")
    rows = [x for x in j.get("Data", []) if x.get("currencyCode") == "USD"]
    if not rows:
        raise FetchError("VCB không có USD")
    return rows[0]


def vcb(p, ctx):
    field = p["field"]
    today = _today()
    days = [today]
    if ctx.get("hist_len", 0) < 5:
        days = [today - timedelta(days=i) for i in range(30, -1, -1)]
    series = []
    for d in days:
        if d.weekday() >= 5 and d != today:
            continue
        try:
            series.append((d.isoformat(), float(_vcb_day(d)[field])))
        except FetchError:
            if d == today:
                raise
    return _result(series, "https://www.vietcombank.com.vn/vi-VN/KHCN/Cong-cu-Tien-ich/Ty-gia", "Vietcombank")


def parse_sbv(text):
    d = re.search(r"áp dụng cho ngày (\d{2})/(\d{2})/(\d{4})", text)
    v = re.search(r'title="1 Đô la Mỹ =".*?<td title="(\d+)"', text, re.S)
    if not d or not v:
        raise FetchError("không đọc được tỷ giá trung tâm trên trang NHNN")
    return f"{d.group(3)}-{d.group(2)}-{d.group(1)}", float(v.group(1))


def sbv_central(p, ctx):
    url = "https://sbv.gov.vn/" + urllib.parse.quote("tỷ-giá")
    d, v = parse_sbv(get_text(url, timeout=40))
    return _result([(d, v)], url, "Ngân hàng Nhà nước Việt Nam")


def sjc(p, ctx):
    j = get_json("https://sjc.com.vn/GoldPrice/Services/PriceService.ashx", method="POST",
                 body="method=GetCurrentGoldPricesByBranch&BranchId=1",
                 headers={"Content-Type": "application/x-www-form-urlencoded; charset=UTF-8"})
    rows = j.get("data") or []
    row = next((r for r in rows if str(r.get("TypeName", "")).startswith("Vàng SJC 1L")), rows[0] if rows else None)
    if not row:
        raise FetchError("SJC không trả bảng giá")
    m = re.search(r"(\d{2}):(\d{2}) (\d{2})/(\d{2})/(\d{4})", j.get("latestDate", ""))
    d = f"{m.group(5)}-{m.group(4)}-{m.group(3)}" if m else _today().isoformat()
    asof = f"{d} {m.group(1)}:{m.group(2)}" if m else None
    return _result([(d, float(row[p["field"]]) / 1e6)], "https://sjc.com.vn/", "SJC", asof,
                   note=f'{row.get("TypeName", "")}, {row.get("BranchName", "")}')


VND = "https://api-finfo.vndirect.com.vn/v4/"


def _vnd_rows(endpoint, code, datefield, ctx):
    start = (_today() - timedelta(days=3 * 366 if _long(ctx) else 45)).isoformat()
    size = 1000 if _long(ctx) else 60
    j = get_json(f"{VND}{endpoint}?sort={datefield}&q=code:{code}~{datefield}:gte:{start}&size={size}", timeout=40)
    rows = j.get("data") or []
    if not rows:
        raise FetchError("VNDirect không trả dữ liệu " + code)
    return rows


def vnd_index(p, ctx):
    rows = _vnd_rows("vnmarket_prices", p["code"], "date", ctx)
    series = [(r["date"], r.get(p["field"])) for r in rows]
    return _result(series, "https://dstock.vndirect.com.vn/", "VNDirect – dữ liệu sàn HOSE (không chính thức)")


def vnd_stock(p, ctx):
    rows = _vnd_rows("stock_prices", p["code"], "date", ctx)
    series = [(r["date"], r.get("close")) for r in rows]
    return _result(series, f"https://dstock.vndirect.com.vn/tong-quan/{p['code']}", "VNDirect – dữ liệu sàn (không chính thức)")


def vnd_foreign(p, ctx):
    rows = _vnd_rows("foreigns", p["code"], "tradingDate", ctx)
    series = [(r["tradingDate"], r["netVal"] / 1e9) for r in rows if r.get("netVal") is not None]
    return _result(series, "https://dstock.vndirect.com.vn/", "VNDirect – giao dịch khối ngoại (không chính thức)")


def vci_index(p, ctx):
    n = 800 if _long(ctx) else 30
    body = {"timeFrame": "ONE_DAY", "symbols": [p["code"]], "to": int(datetime.now().timestamp()), "countBack": n}
    j = get_json("https://trading.vietcap.com.vn/api/chart/OHLCChart/gap-chart", method="POST", body=body,
                 headers={"Referer": "https://trading.vietcap.com.vn/", "Origin": "https://trading.vietcap.com.vn"})
    if not j:
        raise FetchError("Vietcap không trả dữ liệu")
    d = j[0]
    series = [(_ts(int(t), False), float(c)) for t, c in zip(d["t"], d["c"])]
    return _result(series, "https://trading.vietcap.com.vn/", "Vietcap (không chính thức)")


# ---------------- Cục Thống kê ----------------
NSO_LIST = "https://www.nso.gov.vn/bao-cao-tinh-hinh-kinh-te-xa-hoi-hang-thang/"


def _nso_month(slug):
    m = re.search(r"va-(\d{1,2})-thang", slug)
    if m:
        return int(m.group(1))
    if "-va-nam-" in slug or "quy-iv" in slug:
        return 12
    if "thang-mot-" in slug or slug.endswith("thang-mot"):
        return 1
    return None


def nso_latest_url(listing_html):
    best = None
    for href in set(re.findall(r'href="(https://www\.nso\.gov\.vn/[^"]*bao-cao-tinh-hinh-kinh-te-xa-hoi-[^"]+)"', listing_html)):
        slug = href.rstrip("/").rsplit("/", 1)[-1]
        y = re.search(r"nam-(\d{4})", slug)
        mth = _nso_month(slug)
        if y and mth:
            key = (int(y.group(1)), mth)
            if best is None or key > best[0]:
                best = (key, href)
    if not best:
        raise FetchError("không tìm thấy báo cáo tháng trên trang Cục Thống kê")
    return best


def _sign(word, v):
    return -v if word in ("giảm", "nhập siêu") else v


def parse_nso(text):
    """Đọc các số chính từ báo cáo kinh tế – xã hội tháng. Trả dict trường -> số."""
    t = re.sub(r"<script.*?</script>|<style.*?</style>", " ", text, flags=re.S)
    t = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", t)))
    out = {}
    i = t.find("Chỉ số giá tiêu dùng (CPI) tháng")
    if i >= 0:
        s = t[i:i + 500]
        m = re.search(r"(tăng|giảm) ([\d,]+)% so với tháng trước", s)
        if m:
            out["cpi_mom"] = _sign(m.group(1), _num_vn(m.group(2)))
        m = re.search(r"(tăng|giảm) ([\d,]+)% so với cùng kỳ năm trước", s)
        if m:
            out["cpi_yoy"] = _sign(m.group(1), _num_vn(m.group(2)))
        m = re.search(r"CPI (tăng|giảm) ([\d,]+)%", s)
        if m:
            out["cpi_avg_ytd"] = _sign(m.group(1), _num_vn(m.group(2)))
        m = re.search(r"lạm phát cơ bản (tăng|giảm) ([\d,]+)%", s)
        if m:
            out["core_avg_ytd"] = _sign(m.group(1), _num_vn(m.group(2)))
    m = re.search(r"Tính chung [^,]{3,40}, kim ngạch xuất khẩu hàng hóa đạt ([\d.,]+) tỷ USD, (tăng|giảm) ([\d,]+)%", t)
    if m:
        out["export_ytd"] = _num_vn(m.group(1))
        out["export_ytd_growth"] = _sign(m.group(2), _num_vn(m.group(3)))
    m = re.search(r"Cán cân thương mại hàng hóa (xuất siêu|nhập siêu) ([\d.,]+) tỷ USD", t)
    if m:
        out["trade_balance_ytd"] = _sign(m.group(1), _num_vn(m.group(2)))
    m = re.search(r"Vốn đầu tư trực tiếp nước ngoài thực hiện tại Việt Nam [^.]{0,60}?đạt ([\d.,]+) tỷ USD, (tăng|giảm) ([\d,]+)%", t)
    if m:
        out["fdi_disbursed_ytd"] = _num_vn(m.group(1))
        out["fdi_disbursed_growth"] = _sign(m.group(2), _num_vn(m.group(3)))
    m = re.search(r"Tính chung [^,]{3,40}, vốn đầu tư thực hiện từ nguồn ngân sách [Nn]hà nước ước đạt ([\d.,]+) nghìn tỷ đồng, bằng ([\d,]+)% kế hoạch năm", t)
    if m:
        out["public_invest_ytd"] = _num_vn(m.group(1))
        out["public_invest_pct_plan"] = _num_vn(m.group(2))
    return out


def _month_end(y, m):
    nxt = date(y + (m == 12), m % 12 + 1, 1)
    return (nxt - timedelta(days=1)).isoformat()


def nso(p, ctx):
    (y, mth), url = nso_latest_url(get_text(NSO_LIST, timeout=60))
    fields = parse_nso(get_text(url, timeout=60))
    if p["field"] not in fields:
        raise FetchError("báo cáo Cục Thống kê không có câu cho " + p["field"])
    return _result([(_month_end(y, mth), fields[p["field"]])], url, "Cục Thống kê (Bộ Tài chính)",
                   note=f"Báo cáo tháng {mth}/{y}")


# ---------------- Nhập tay ----------------
def manual(p, ctx):
    e = ctx.get("manual_entry")
    if not e or e.get("value") in (None, ""):
        raise FetchError("chưa nhập tay")
    url, asof, src = e.get("url", ""), e.get("asOf", ""), e.get("source", "")
    if not url.startswith("http") or not re.match(r"\d{4}-\d{2}-\d{2}$", asof) or not src:
        raise FetchError("nhập tay thiếu link, ngày (YYYY-MM-DD) hoặc tên nguồn")
    series = [(d, v) for d, v in e.get("history", [])] + [(asof, float(e["value"]))]
    tag = " (nhập tay, không chính thức)" if e.get("unofficial") else " (nhập tay)"
    r = _result(series, url, src + tag, asof, e.get("note", ""))
    r["method"] = "manual"
    return r


FETCHERS = {f.__name__: f for f in [yahoo, treasury, nyfed, bls, fred, coingecko_chart, coingecko_global,
                                    coingecko_stables, funding, binance_oi, bybit_oi, fng, farside, vcb, sbv_central,
                                    sjc, vnd_index, vnd_stock, vnd_foreign, vci_index, nso, manual]}
