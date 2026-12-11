"""Giai đoạn 0 — thử truy cập từng nguồn dữ liệu của MacroPulse từ máy hiện tại.

Chạy:  python -I probe_sources.py
Kết quả: in bảng tóm tắt + ghi ket-qua-thu-nguon.json cạnh script.
Chỉ dùng thư viện chuẩn, chỉ gọi API/trang miễn phí, không ghi gì ngoài file kết quả.
"""
import json
import re
import sys
import time
import ssl
import urllib.request
import urllib.error
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone, timedelta
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
OUT = Path(__file__).with_name("ket-qua-thu-nguon.json")
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"
VN_TZ = timezone(timedelta(hours=7))
NOW = int(time.time())
CTX = ssl.create_default_context()


def http(url, method="GET", body=None, headers=None, timeout=25):
    h = {"User-Agent": UA, "Accept": "*/*", "Accept-Language": "vi,en;q=0.8"}
    if headers:
        h.update(headers)
    data = None
    if body is not None:
        if isinstance(body, (dict, list)):
            data = json.dumps(body).encode()
            h.setdefault("Content-Type", "application/json")
        else:
            data = body.encode() if isinstance(body, str) else body
    req = urllib.request.Request(url, data=data, headers=h, method=method)
    t0 = time.time()
    try:
        with urllib.request.urlopen(req, timeout=timeout, context=CTX) as r:
            raw = r.read()
            return r.status, raw, round(time.time() - t0, 2)
    except urllib.error.HTTPError as e:
        return e.code, e.read()[:2000], round(time.time() - t0, 2)


def ts(epoch):
    return datetime.fromtimestamp(int(epoch), VN_TZ).strftime("%Y-%m-%d %H:%M")


# ---------- parsers: nhận bytes, trả (giá trị, ngày/giờ số liệu, ghi chú) ----------
def p_fred(raw):
    rows = [l.split(",") for l in raw.decode().strip().splitlines()[1:]]
    rows = [r for r in rows if len(r) == 2 and r[1] not in ("", ".")]
    d, v = rows[-1]
    return float(v), d, f"{len(rows)} quan sát"


def p_yahoo(raw):
    m = json.loads(raw)["chart"]["result"][0]["meta"]
    return m.get("regularMarketPrice"), ts(m.get("regularMarketTime", 0)), m.get("exchangeName", "")


def p_cg_price(raw):
    j = json.loads(raw)
    return {k: v["usd"] for k, v in j.items()}, ts(max(v.get("last_updated_at", 0) for v in j.values())), ""


def p_cg_global(raw):
    d = json.loads(raw)["data"]
    return {"btc_dom_%": round(d["market_cap_percentage"]["btc"], 2),
            "total_mcap_usd_bn": round(d["total_market_cap"]["usd"] / 1e9, 1)}, ts(d["updated_at"]), ""


def p_cg_stables(raw):
    j = json.loads(raw)
    return {c["symbol"]: round(c["market_cap"] / 1e9, 2) for c in j}, j[0].get("last_updated", ""), "tỷ USD"


def p_binance_funding(raw):
    j = json.loads(raw)
    return float(j["lastFundingRate"]), ts(j["time"] / 1000), "funding/8h"


def p_binance_oi(raw):
    j = json.loads(raw)
    return float(j["openInterest"]), ts(j["time"] / 1000), "BTC"


def p_okx(raw):
    d = json.loads(raw)["data"][0]
    return float(d["fundingRate"]), ts(int(d["fundingTime"]) / 1000), ""


def p_bybit(raw):
    d = json.loads(raw)["result"]["list"][0]
    return {"funding": float(d["fundingRate"]), "oi_btc": float(d["openInterest"])}, "", ""


def p_fng(raw):
    d = json.loads(raw)["data"][0]
    return f'{d["value"]} ({d["value_classification"]})', ts(d["timestamp"]), ""


def p_farside(raw):
    t = raw.decode(errors="ignore")
    return ("có bảng ETF" if "IBIT" in t else "không thấy bảng"), "", f"{len(t)} ký tự"


def p_vcb_xml(raw):
    t = raw.decode(errors="ignore")
    m = re.search(r'CurrencyCode="USD"[^>]*Buy="([\d,.]+)"[^>]*Transfer="([\d,.]+)"[^>]*Sell="([\d,.]+)"', t)
    dt = re.search(r"<DateTime>([^<]+)</DateTime>", t)
    if not m:
        raise ValueError("không thấy USD trong XML")
    return {"mua": m.group(1), "chuyen_khoan": m.group(2), "ban": m.group(3)}, dt.group(1) if dt else "", ""


def p_vcb_json(raw):
    j = json.loads(raw)
    usd = [x for x in j.get("Data", []) if x.get("currencyCode") == "USD"][0]
    return {"mua": usd["cash"], "chuyen_khoan": usd["transfer"], "ban": usd["sell"]}, j.get("UpdatedDate", ""), ""


def p_contains(*words):
    def f(raw):
        t = raw.decode(errors="ignore")
        found = [w for w in words if w.lower() in t.lower()]
        return f"thấy: {found}" if found else "không thấy từ khóa", "", f"{len(t)} ký tự"
    return f


def p_sjc(raw):
    j = json.loads(raw)
    rows = j.get("data") or j
    first = rows[0] if isinstance(rows, list) else rows
    return {k: first.get(k) for k in ("TypeName", "BranchName", "BuyValue", "SellValue") if k in first}, j.get("latestDate", ""), ""


def p_tcbs(raw):
    d = json.loads(raw)["data"][-1]
    return d.get("close"), d.get("tradingDate", ""), ""


def p_vci(raw):
    d = json.loads(raw)[0]
    return d["c"][-1], ts(d["t"][-1]), ""


def p_vnd(raw):
    d = json.loads(raw)["data"][0]
    return d.get("close"), d.get("date", ""), ""


def p_vnd_foreign(raw):
    d = json.loads(raw)["data"][0]
    return {k: d.get(k) for k in ("netVal", "buyVal", "sellVal", "netVol") if k in d}, d.get("tradingDate") or d.get("date", ""), ""


def p_cafef_foreign(raw):
    j = json.loads(raw)
    rows = j["Data"]["Data"]
    r = rows[0]
    return {k: r.get(k) for k in ("GtMua", "GtBan", "GTDGRong", "KLGDRong") if k in r}, r.get("Ngay", ""), ""


def p_json_keys(raw):
    j = json.loads(raw)
    return f"JSON hợp lệ, khóa: {list(j)[:6] if isinstance(j, dict) else type(j).__name__}", "", ""


# ---------- danh mục nguồn ----------
FRED = "https://fred.stlouisfed.org/graph/fredgraph.csv?id="
YH = "https://query1.finance.yahoo.com/v8/finance/chart/{}?range=5d&interval=1d"
CG = "https://api.coingecko.com/api/v3/"
D10 = NOW - 15 * 86400

SOURCES = [
    # nhóm, tên, url, parser, kwargs
    ("Mỹ (FRED)", "Fed cận trên", FRED + "DFEDTARU", p_fred, {}),
    ("Mỹ (FRED)", "US2Y", FRED + "DGS2", p_fred, {}),
    ("Mỹ (FRED)", "US10Y", FRED + "DGS10", p_fred, {}),
    ("Mỹ (FRED)", "US30Y", FRED + "DGS30", p_fred, {}),
    ("Mỹ (FRED)", "Lãi suất thực 10Y (TIPS)", FRED + "DFII10", p_fred, {}),
    ("Mỹ (FRED)", "Lạm phát kỳ vọng 10Y", FRED + "T10YIE", p_fred, {}),
    ("Mỹ (FRED)", "Broad Dollar Index", FRED + "DTWEXBGS", p_fred, {}),
    ("Mỹ (FRED)", "Brent (EIA)", FRED + "DCOILBRENTEU", p_fred, {}),
    ("Mỹ (FRED)", "CPI", FRED + "CPIAUCSL", p_fred, {}),
    ("Mỹ (FRED)", "PCE lõi", FRED + "PCEPILFE", p_fred, {}),
    ("Mỹ (FRED)", "NFP (tổng việc làm)", FRED + "PAYEMS", p_fred, {}),
    ("Mỹ (FRED)", "Thất nghiệp", FRED + "UNRATE", p_fred, {}),
    ("Mỹ (FRED)", "GDP thực (%q/q SAAR)", FRED + "A191RL1Q225SBEA", p_fred, {}),
    ("Mỹ (FRED)", "Bảng cân đối Fed", FRED + "WALCL", p_fred, {}),
    ("Mỹ (FRED)", "RRP", FRED + "RRPONTSYD", p_fred, {}),
    ("Mỹ (FRED)", "TGA", FRED + "WTREGEN", p_fred, {}),
    ("Mỹ (FRED)", "M2", FRED + "M2SL", p_fred, {}),
    ("Mỹ (FRED)", "VIX", FRED + "VIXCLS", p_fred, {}),
    ("Mỹ (FRED)", "Chênh lệch HY", FRED + "BAMLH0A0HYM2", p_fred, {}),
    ("Mỹ (FRED)", "S&P 500", FRED + "SP500", p_fred, {}),
    ("Mỹ (FRED)", "USD/JPY", FRED + "DEXJPUS", p_fred, {}),
    ("Thị trường (Yahoo)", "DXY (ICE)", YH.format("DX-Y.NYB"), p_yahoo, {}),
    ("Thị trường (Yahoo)", "Brent tương lai", YH.format("BZ%3DF"), p_yahoo, {}),
    ("Thị trường (Yahoo)", "Vàng tương lai", YH.format("GC%3DF"), p_yahoo, {}),
    ("Thị trường (Yahoo)", "S&P 500", YH.format("%5EGSPC"), p_yahoo, {}),
    ("Thị trường (Yahoo)", "USD/JPY", YH.format("JPY%3DX"), p_yahoo, {}),
    ("Thị trường (Yahoo)", "USD/CNY", YH.format("CNY%3DX"), p_yahoo, {}),
    ("Thị trường (Yahoo)", "VN-Index (thử)", YH.format("%5EVNINDEX.VN"), p_yahoo, {}),
    ("Crypto", "Giá BTC/ETH (CoinGecko)", CG + "simple/price?ids=bitcoin,ethereum&vs_currencies=usd&include_last_updated_at=true", p_cg_price, {}),
    ("Crypto", "Toàn thị trường (CoinGecko)", CG + "global", p_cg_global, {}),
    ("Crypto", "Stablecoin (CoinGecko)", CG + "coins/markets?vs_currency=usd&ids=tether,usd-coin", p_cg_stables, {}),
    ("Crypto", "Funding BTC (Binance)", "https://fapi.binance.com/fapi/v1/premiumIndex?symbol=BTCUSDT", p_binance_funding, {}),
    ("Crypto", "Open interest BTC (Binance)", "https://fapi.binance.com/fapi/v1/openInterest?symbol=BTCUSDT", p_binance_oi, {}),
    ("Crypto", "Funding BTC (OKX)", "https://www.okx.com/api/v5/public/funding-rate?instId=BTC-USDT-SWAP", p_okx, {}),
    ("Crypto", "Funding + OI (Bybit)", "https://api.bybit.com/v5/market/tickers?category=linear&symbol=BTCUSDT", p_bybit, {}),
    ("Crypto", "Fear & Greed", "https://api.alternative.me/fng/?limit=1", p_fng, {}),
    ("Crypto", "Dòng tiền ETF (Farside)", "https://farside.co.uk/btc/", p_farside, {}),
    ("Việt Nam", "Tỷ giá VCB (XML cũ)", "https://portal.vietcombank.com.vn/Usercontrols/TVPortal.TyGia/pXML.aspx", p_vcb_xml, {}),
    ("Việt Nam", "Tỷ giá VCB (API mới)", "https://www.vietcombank.com.vn/api/exchangerates?date=" + datetime.now(VN_TZ).strftime("%Y-%m-%d"), p_vcb_json, {}),
    ("Việt Nam", "NHNN trang chủ", "https://www.sbv.gov.vn/", p_contains("tỷ giá trung tâm", "liên ngân hàng"), {}),
    ("Việt Nam", "Giá vàng SJC", "https://sjc.com.vn/GoldPrice/Services/PriceService.ashx", p_sjc,
     {"method": "POST", "body": "method=GetCurrentGoldPricesByBranch&BranchId=1",
      "headers": {"Content-Type": "application/x-www-form-urlencoded; charset=UTF-8", "X-Requested-With": "XMLHttpRequest"}}),
    ("Việt Nam", "VN-Index (TCBS)", f"https://apipubaws.tcbs.com.vn/stock-insight/v1/stock/bars-long-term?ticker=VNINDEX&type=index&resolution=D&from={D10}&to={NOW}", p_tcbs, {}),
    ("Việt Nam", "VN-Index (VCI)", "https://trading.vietcap.com.vn/api/chart/OHLCChart/gap-chart", p_vci,
     {"method": "POST", "body": {"timeFrame": "ONE_DAY", "symbols": ["VNINDEX"], "to": NOW, "countBack": 5},
      "headers": {"Referer": "https://trading.vietcap.com.vn/", "Origin": "https://trading.vietcap.com.vn"}}),
    ("Việt Nam", "VN-Index (VNDirect)", "https://api-finfo.vndirect.com.vn/v4/vnmarket_prices?sort=date&q=code:VNINDEX&size=3", p_vnd, {}),
    ("Việt Nam", "Khối ngoại (VNDirect)", "https://api-finfo.vndirect.com.vn/v4/foreigns?sort=tradingDate&q=code:VNINDEX&size=3", p_vnd_foreign, {}),
    ("Việt Nam", "Khối ngoại (CafeF)", "https://s.cafef.vn/Ajax/PageNew/DataHistory/GDKhoiNgoai.ashx?Symbol=VNINDEX&StartDate=&EndDate=&PageIndex=1&PageSize=3", p_cafef_foreign, {}),
    ("Việt Nam", "P/E thị trường (VNDirect ratios)", "https://api-finfo.vndirect.com.vn/v4/ratios/latest?filter=itemCode:51003&where=code:VNINDEX&order=reportDate&fields=value", p_json_keys, {}),
    ("Việt Nam", "Cục Thống kê trang chủ", "https://www.nso.gov.vn/", p_contains("tình hình kinh tế", "chỉ số giá tiêu dùng"), {}),
]


def run(src):
    group, name, url, parser, kw = src
    rec = {"nhom": group, "ten": name, "url": url}
    try:
        status, raw, sec = http(url, **kw)
        rec.update(http=status, giay=sec, bytes=len(raw))
        if status != 200:
            rec.update(ok=False, loi=f"HTTP {status}", mau=raw[:200].decode(errors="ignore"))
            return rec
        val, asof, note = parser(raw)
        rec.update(ok=True, gia_tri=val, ngay_so_lieu=asof, ghi_chu=note)
    except Exception as e:  # noqa: BLE001 — muốn ghi mọi kiểu lỗi
        rec.update(ok=False, loi=f"{type(e).__name__}: {str(e)[:200]}")
    return rec


def main():
    with ThreadPoolExecutor(max_workers=8) as ex:
        results = list(ex.map(run, SOURCES))
    OUT.write_text(json.dumps({"chay_luc": datetime.now(VN_TZ).isoformat(), "ket_qua": results},
                              ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    ok = sum(r["ok"] for r in results)
    print(f"Thành công {ok}/{len(results)} nguồn\n")
    for r in results:
        mark = "OK " if r["ok"] else "LỖI"
        detail = f'{r.get("gia_tri")} | {r.get("ngay_so_lieu")}' if r["ok"] else r.get("loi")
        print(f"[{mark}] {r['nhom']:<20} {r['ten']:<32} {detail}")


if __name__ == "__main__":
    main()
