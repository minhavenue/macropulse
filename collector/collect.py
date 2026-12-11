"""MacroPulse – bộ thu thập dữ liệu.

Chạy: python -I collector/collect.py [--only id1,id2] [--offline]
Ghi: data/latest.json, data/runs.json, data/history/<id>.csv
"""
import json
import os
import sys
import time
import traceback
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import net  # noqa: E402
import qc  # noqa: E402
import store  # noqa: E402
from fetchers import FETCHERS, VN_TZ  # noqa: E402
from net import FetchError  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
CONFIG = ROOT / "config" / "indicators.json"
DATA = ROOT / "data"
HIST = DATA / "history"
LUONG_OZ = 1.20565  # 1 lượng = 1,20565 troy ounce
SPARK = 90


# ---------------- biến đổi chuỗi ----------------
def _month_end(y, m):
    nxt = date(y + (m == 12), m % 12 + 1, 1)
    return (nxt - timedelta(days=1)).isoformat()


def normalize_dates(series, freq):
    """Số tháng/quý ghi ngày đầu kỳ (BLS, FRED) -> ngày cuối kỳ, để tính 'cũ' cho đúng."""
    if freq not in ("monthly", "quarterly"):
        return series
    out = []
    for d, v in series:
        y, m, day = int(d[:4]), int(d[5:7]), int(d[8:10])
        if day == 1:
            if freq == "quarterly":
                m = m + 2
                y, m = y + (m - 1) // 12, (m - 1) % 12 + 1
            d = _month_end(y, m)
        out.append((d, v))
    return out


def transform(series, params, freq):
    scale = params.get("scale")
    if scale:
        series = [(d, v * scale) for d, v in series]
    series = normalize_dates(series, freq)
    t = params.get("transform")
    if t in ("yoy", "diff"):
        by_month = {d[:7]: v for d, v in series}
        out = []
        for d, v in series:
            y, m = int(d[:4]), int(d[5:7])
            if t == "yoy":
                base = by_month.get(f"{y - 1}-{m:02d}")
                if base:
                    out.append((d, round((v / base - 1) * 100, 4)))
            else:
                py, pm = (y, m - 1) if m > 1 else (y - 1, 12)
                base = by_month.get(f"{py}-{pm:02d}")
                if base is not None:
                    out.append((d, round(v - base, 4)))
        series = out
    return series


# ---------------- chỉ số phái sinh ----------------
def asof_join(a, b, fn, max_gap_days=7):
    out, j = [], 0
    for d, va in a:
        while j + 1 < len(b) and b[j + 1][0] <= d:
            j += 1
        if b and b[j][0] <= d and (store.parse_day(d) - store.parse_day(b[j][0])).days <= max_gap_days:
            out.append((d, fn(va, b[j][1])))
    return out


def rolling(series, n, fn):
    return [(series[i][0], fn([v for _, v in series[i - n + 1:i + 1]])) for i in range(n - 1, len(series))]


def rel_perf(a, b, days=30):
    out = []
    for d, va in a:
        back = (store.parse_day(d) - timedelta(days=days)).isoformat()
        a0, b0, b1 = store.value_at_or_before(a, back), store.value_at_or_before(b, back), store.value_at_or_before(b, d)
        if a0 and b0 and b1 and a0[1] and b0[1]:
            out.append((d, round(((va / a0[1]) - (b1[1] / b0[1])) * 100, 4)))
    return out


def derive(ind, H):
    k, p = ind["derived"], ind.get("derivedParams", {})
    if k == "breakeven10y":
        return ["us10y", "real10y"], asof_join(H["us10y"], H["real10y"], lambda x, y: round(x - y, 4), 0)
    if k == "curve_2s10s":
        return ["us10y", "us2y"], asof_join(H["us10y"], H["us2y"], lambda x, y: round(x - y, 4), 0)
    if k == "gold_world_vnd":
        return ["gold", "usdvnd_vcb_sell"], asof_join(H["gold"], H["usdvnd_vcb_sell"],
                                                       lambda g, fx: round(g * fx * LUONG_OZ / 1e6, 3), 4)
    if k == "sjc_premium":
        return ["sjc_sell", "gold_world_vnd"], asof_join(H["sjc_sell"], H["gold_world_vnd"],
                                                          lambda s, w: round(s - w, 3), 4)
    if k == "sum_last":
        return [p["of"]], rolling(H[p["of"]], p["n"], lambda xs: round(sum(xs), 4))
    if k == "avg_last":
        return [p["of"]], rolling(H[p["of"]], p["n"], lambda xs: round(sum(xs) / len(xs), 4))
    if k == "rel_perf_30d":
        return [p["a"], p["b"]], rel_perf(H[p["a"]], H[p["b"]])
    raise ValueError("không biết cách tính " + k)


# ---------------- chạy một chỉ số ----------------
def base_entry(ind):
    return {k: ind.get(k) for k in ("id", "name", "group", "unit", "freq")} | {"display": ind.get("display", True)}


def finish(ind, entry, hist_old, series, prev_latest, today, stale_days, save=True):
    """Gộp lịch sử, kiểm chất lượng, điền trạng thái và thay đổi."""
    merged = store.merge(hist_old, series, today)
    last_d, last_v = series[-1]
    before = [x for x in merged if x[0] < last_d]
    prev = before[-1][1] if before else None
    pl = prev_latest.get(ind["id"]) or {}
    confirmed = False
    if pl.get("status") == "suspect" and pl.get("value") is not None and ind.get("maxJump"):
        j = qc.jump(pl["value"], last_v, ind.get("chg", "pct"))
        confirmed = j is not None and j <= ind["maxJump"] / 3
    status, reasons = qc.check(ind, last_v, entry["asOf"], prev, today, stale_days, confirmed)
    keep = merged if status != "suspect" else store.merge(hist_old, series[:-1], today) if len(series) > 1 else hist_old
    if save:
        store.save(HIST, ind["id"], keep)
    view = keep if status != "suspect" else store.merge(keep, [(last_d, last_v)], today)
    entry.update({"value": round(last_v, 6), "status": status, "reasons": reasons,
                  "chg": qc.change(view, ind.get("chg", "pct")),
                  "spark": [[d, round(v, 6)] for d, v in view[-SPARK:]]})
    return entry, keep


def run_indicator(ind, manual, bls_ids, prev_latest, today, stale_days, now_s):
    entry = base_entry(ind)
    hist_old = store.load(HIST, ind["id"])
    specs = [ind["source"]] + ind.get("fallbacks", [])
    errors, r, used = [], None, 0
    for i, spec in enumerate(specs):
        params = spec.get("params", {})
        ctx = {"root": ROOT, "bls_ids": bls_ids, "manual_entry": manual.get(ind["id"]),
               "hist_len": 0 if params.get("transform") else len(hist_old)}
        try:
            r = FETCHERS[spec["fetcher"]](params, ctx)
            series = transform(r["series"], params, ind["freq"])
            if not series:
                raise FetchError("không đủ dữ liệu để tính " + str(params.get("transform")))
            used = i
            break
        except FetchError as e:
            errors.append(f'{spec["fetcher"]}: {e}')
            r = None
        except Exception as e:  # lỗi đọc cấu trúc trang: ghi lại, thử nguồn sau
            errors.append(f'{spec["fetcher"]}: lỗi đọc dữ liệu ({type(e).__name__}: {str(e)[:100]})')
            r = None
    entry["fetchedAt"] = now_s
    entry["errors"] = errors
    if r is None:
        only_manual = all(s["fetcher"] == "manual" for s in specs)
        status = "missing" if only_manual and not hist_old else "error"
        entry.update({"value": hist_old[-1][1] if hist_old else None, "asOf": hist_old[-1][0] if hist_old else None,
                      "status": status, "source": None, "url": None, "method": "manual" if only_manual else "auto",
                      "reasons": ["chưa có số nhập tay" if status == "missing" else "không lấy được, đang hiện số cũ"
                                  if hist_old else "không lấy được"],
                      "chg": qc.change(hist_old, ind.get("chg", "pct")),
                      "spark": [[d, v] for d, v in hist_old[-SPARK:]]})
        return entry
    as_of = series[-1][0] if ind["freq"] in ("monthly", "quarterly") or params.get("transform") else r["asOf"]
    entry.update({"asOf": as_of, "source": r["label"], "url": r["url"], "note": r.get("note", ""),
                  "method": r.get("method", "auto"), "fallbackUsed": used > 0})
    entry, _ = finish(ind, entry, hist_old, series, prev_latest, today, stale_days)
    if entry["method"] == "manual" and entry["status"] == "ok":
        entry["status"] = "manual"
    if used > 0:
        entry["reasons"].append("đang dùng nguồn dự phòng")
    return entry


def run_derived(ind, entries, prev_latest, today, stale_days, now_s):
    entry = base_entry(ind)
    H = {}
    for k, e in entries.items():
        H[k] = store.load(HIST, k)
    try:
        inputs, series = derive(ind, H)
    except KeyError as e:
        inputs, series = [str(e)], []
    entry.update({"fetchedAt": now_s, "method": "derived", "derivedFrom": inputs, "errors": [],
                  "source": "Tính từ: " + ", ".join(entries[i]["name"] for i in inputs if i in entries)
                  + (" (không chính thức)" if any("không chính thức" in (entries[i].get("source") or "")
                                                  for i in inputs if i in entries) else ""),
                  "url": None})
    if not series:
        entry.update({"value": None, "asOf": None, "status": "error", "reasons": ["thiếu số đầu vào để tính"],
                      "chg": {"type": ind.get("chg"), "d1": None, "d30": None}, "spark": []})
        return entry
    entry["asOf"] = series[-1][0]
    hist_old = store.load(HIST, ind["id"])
    entry, _ = finish(ind, entry, hist_old, series, prev_latest, today, stale_days)
    in_status = qc.worst(*[entries[i]["status"] for i in inputs if i in entries])
    if in_status in ("error", "suspect", "stale"):
        entry["status"] = qc.worst(entry["status"], "stale" if in_status == "error" else in_status)
        entry["reasons"].append("số đầu vào đang " + {"error": "lỗi", "suspect": "cần xác minh", "stale": "cũ"}[in_status])
    return entry


def apply_crosschecks(cfg_inds, entries):
    for ind in cfg_inds:
        cc = ind.get("crosscheck")
        if not cc or ind["id"] not in entries or cc["with"] not in entries:
            continue
        a, b = store.load(HIST, ind["id"]), store.load(HIST, cc["with"])
        bd = dict(b)
        common = [d for d, _ in a if d in bd]
        if not common:
            continue
        d = common[-1]
        diff, ok = qc.crosscheck(dict(a)[d], bd[d], cc["tolPct"])
        e = entries[ind["id"]]
        e["crosscheck"] = {"with": cc["with"], "date": d, "diffPct": diff, "ok": ok}
        if not ok:
            e["status"] = qc.worst(e["status"], "suspect")
            e["reasons"].append(f'lệch {diff}% so với {entries[cc["with"]]["name"]} ngày {d} (ngưỡng {cc["tolPct"]}%)')


def summarize(cfg_inds, entries):
    auto = [i for i in cfg_inds if not i.get("derived") and i["source"]["fetcher"] != "manual"]
    got = [i for i in auto if entries[i["id"]]["status"] not in ("error", "missing")]
    counts = {}
    for e in entries.values():
        counts[e["status"]] = counts.get(e["status"], 0) + 1
    failed = {i["id"]: entries[i["id"]]["errors"] for i in auto if entries[i["id"]]["status"] == "error"}
    return {"autoOk": len(got), "autoTotal": len(auto), "text": f"{len(got)}/{len(auto)} nguồn tự động OK",
            "byStatus": counts, "failed": failed}


def main(argv):
    t0 = time.time()
    cfg = json.loads(CONFIG.read_text(encoding="utf-8"))
    inds = cfg["indicators"]
    only = None
    if "--only" in argv:
        only = set(argv[argv.index("--only") + 1].split(","))
    stale_days = cfg["staleDays"]
    now = datetime.now(VN_TZ)
    today, now_s = now.date(), now.strftime("%Y-%m-%d %H:%M")
    mf = DATA / "manual.json"
    manual = json.loads(mf.read_text(encoding="utf-8")).get("entries", {}) if mf.exists() else {}
    lf = DATA / "latest.json"
    prev = json.loads(lf.read_text(encoding="utf-8")).get("indicators", {}) if lf.exists() else {}
    bls_ids = sorted({s["params"]["series"] for i in inds for s in [i.get("source", {})] + i.get("fallbacks", [])
                      if s.get("fetcher") == "bls"})

    entries = {}
    base = [i for i in inds if not i.get("derived") and (only is None or i["id"] in only)]

    def job(ind):
        try:
            return run_indicator(ind, manual, bls_ids, prev, today, stale_days, now_s)
        except Exception:
            e = base_entry(ind)
            e.update({"value": None, "status": "error", "errors": [traceback.format_exc(limit=2)[-300:]],
                      "reasons": ["lỗi chương trình"], "asOf": None, "spark": []})
            return e

    with ThreadPoolExecutor(8) as ex:
        for e in ex.map(job, base):
            entries[e["id"]] = e
    for ind in inds:  # chỉ số chưa chạy lần này (khi --only): giữ bản cũ
        if ind["id"] not in entries and ind["id"] in prev and not ind.get("derived"):
            entries[ind["id"]] = prev[ind["id"]]
    for ind in inds:
        if ind.get("derived"):
            entries[ind["id"]] = run_derived(ind, entries, prev, today, stale_days, now_s)
    apply_crosschecks(inds, entries)

    ordered = {i["id"]: entries[i["id"]] for i in inds if i["id"] in entries}
    summary = summarize([i for i in inds if i["id"] in entries], ordered)
    secs = round(time.time() - t0, 1)
    out = {"generatedAt": now_s, "timezone": "Asia/Ho_Chi_Minh", "seconds": secs, "httpCalls": net.CALLS["n"],
           "repo": os.environ.get("GITHUB_REPOSITORY", ""),
           "summary": summary, "indicators": ordered,
           "disclaimer": "Thông tin tổng hợp tự động từ nguồn công khai, chỉ để tham khảo, không phải tư vấn đầu tư."}
    DATA.mkdir(exist_ok=True)
    lf.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    rf = DATA / "runs.json"
    runs = json.loads(rf.read_text(encoding="utf-8")) if rf.exists() else []
    runs.append({"at": now_s, "seconds": secs, "text": summary["text"], "byStatus": summary["byStatus"],
                 "failed": {k: v[-1] if v else "" for k, v in summary["failed"].items()}})
    rf.write_text(json.dumps(runs[-200:], ensure_ascii=False, indent=1), encoding="utf-8")

    sys.stdout.reconfigure(encoding="utf-8")
    try:  # phân tích ngay sau khi có số; lỗi phân tích không làm mất dữ liệu vừa lấy
        import analyze
        rules = json.loads((ROOT / "config" / "rules.json").read_text(encoding="utf-8"))
        res = analyze.run(out, rules, HIST)
        (DATA / "analysis.json").write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
        print("Phân tích:", res["headline"])
    except Exception:
        print("LỖI phân tích:", traceback.format_exc(limit=3))
    if not only:  # lịch sự kiện chỉ làm ở lần chạy đầy đủ
        try:
            import events
            import fetchers as _f
            evs = events.build(fred_key=_f._fred_key({"root": ROOT}) or None)
            (DATA / "events.json").write_text(json.dumps(evs, ensure_ascii=False, indent=1), encoding="utf-8")
            print(f"Lịch sự kiện: {len(evs['events'])} mục; lỗi: {evs['errors']}")
        except Exception:
            print("LỖI lịch sự kiện:", traceback.format_exc(limit=3))
    print(f"Xong lúc {now_s} trong {secs} giây, {net.CALLS['n']} lần gọi mạng. {summary['text']}. {summary['byStatus']}")
    for e in ordered.values():
        v = e.get("value")
        vs = "—" if v is None else (f"{v:,.4f}".rstrip("0").rstrip("."))
        flag = "" if e["status"] in ("ok", "manual") else f"  [{e['status']}: {'; '.join(e.get('reasons', []))}]"
        err = f"  lỗi: {' | '.join(e.get('errors', []))}" if e["status"] in ("error",) and e.get("errors") else ""
        print(f"{e['id']:<26} {vs:>16} {e.get('unit') or '':<16} {str(e.get('asOf')):<17} {e.get('source') or ''}{flag}{err}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
