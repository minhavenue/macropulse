"""MacroPulse – bộ phân tích theo quy tắc (không AI).

Đọc data/latest.json, data/history/*.csv, config/rules.json -> ghi data/analysis.json.
Chạy riêng: python -I collector/analyze.py [--set fed_upper=2,dxy=96 --out _tam/thu.json]
Mọi kết luận kèm 'basedOn': chỉ số, giá trị, ngày, nguồn.
"""
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import store  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
VN_TZ = timezone(timedelta(hours=7))
USABLE = ("ok", "manual", "stale")
OPS = {">": lambda a, b: a > b, "<": lambda a, b: a < b, ">=": lambda a, b: a >= b, "<=": lambda a, b: a <= b}
DISCLAIMER = ("Nhận định sinh tự động theo quy tắc cố định từ số liệu công khai, chỉ để tham khảo. "
              "Không phải tư vấn đầu tư cá nhân; tự chịu trách nhiệm với quyết định của mình.")


# ---------------- tiện ích ----------------
def interp(x, points):
    pts = sorted(points)
    if x <= pts[0][0]:
        return float(pts[0][1])
    for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
        if x <= x1:
            return y0 + (y1 - y0) * (x - x0) / (x1 - x0)
    return float(pts[-1][1])


def clamp(v, lo=0.0, hi=100.0):
    return max(lo, min(hi, v))


def fmt(v, unit=""):
    """Số kiểu Việt Nam: 26.250 ; 4,93 ; 0,0009"""
    if v is None:
        return "—"
    a = abs(v)
    d = 0 if a >= 1000 else 1 if a >= 100 else 2 if a >= 1 or a == 0 else 4
    s = f"{v:,.{d}f}"
    if "." in s:
        s = s.rstrip("0").rstrip(".")
    s = s.replace(",", "§").replace(".", ",").replace("§", ".")
    return s if not unit else f"{s} {unit}"


def signed(v, unit=""):
    return ("+" if v is not None and v > 0 else "") + fmt(v, unit)


def chg_unit(kind, unit):
    """Đơn vị của một thay đổi: % nếu tính phần trăm; 'điểm %' nếu chỉ số vốn đo bằng %."""
    if kind == "pct":
        return "%"
    return "điểm %" if unit == "%" else unit


def label_for(score, sets, name="default"):
    for lo, text in sets.get(name, sets["default"]):
        if score >= lo:
            return text
    return sets["default"][-1][1]


# ---------------- dữ liệu ----------------
class Data:
    def __init__(self, latest, hist_dir, overrides=None, today=None):
        self.ind = {k: dict(v) for k, v in latest["indicators"].items()}
        self.hist_dir = hist_dir
        self._h = {}
        self.today = today or datetime.now(VN_TZ).date()
        for k, v in (overrides or {}).items():
            e = self.ind.setdefault(k, {"id": k, "name": k, "unit": "", "chg": {"type": "pct"}})
            e.update({"value": float(v), "status": "ok", "source": "Giả lập (thử quy tắc)", "url": None,
                      "asOf": self.today.isoformat()})
            s = [p for p in self.series(k) if p[0] < self.today.isoformat()]
            self._h[k] = s + [(self.today.isoformat(), float(v))]

    def get(self, k):
        e = self.ind.get(k)
        if e and e.get("status") in USABLE and e.get("value") is not None:
            return e
        return None

    def series(self, k):
        if k not in self._h:
            self._h[k] = store.load(self.hist_dir, k)
        return self._h[k]

    def ref(self, k):
        e = self.ind.get(k, {})
        return {"id": k, "name": e.get("name", k), "value": e.get("value"), "unit": e.get("unit", ""),
                "asOf": e.get("asOf"), "source": e.get("source"), "url": e.get("url"), "status": e.get("status")}

    def kind(self, k):
        return (self.ind.get(k, {}).get("chg") or {}).get("type") or "pct"

    def change(self, k, days, kind=None):
        s = self.series(k)
        if len(s) < 2:
            return None
        last_d, last_v = s[-1]
        back = store.value_at_or_before(s, (store.parse_day(last_d) - timedelta(days=days)).isoformat())
        if not back or back[0] == last_d:
            return None
        kind = kind or self.kind(k)
        if kind == "pct":
            return None if back[1] == 0 else (last_v / back[1] - 1) * 100
        return last_v - back[1]

    def as_of(self, days):
        """Bản dữ liệu lùi về `days` ngày trước: chỉ dùng lịch sử đến ngày đó."""
        P = Data.__new__(Data)
        P.hist_dir, P.today, P._h, P.ind = self.hist_dir, self.today - timedelta(days=days), {}, {}
        cutoff = P.today.isoformat()
        for k, e in self.ind.items():
            s = [p for p in self.series(k) if p[0] <= cutoff]
            P._h[k] = s
            e2 = dict(e)
            if s and e.get("status") in USABLE:
                e2.update(value=s[-1][1], asOf=s[-1][0])
            else:
                e2["value"] = None
            P.ind[k] = e2
        return P

    def ma_gap(self, k, n):
        s = self.series(k)
        if len(s) < n:
            return None
        ma = sum(v for _, v in s[-n:]) / n
        return (s[-1][1] / ma - 1) * 100 if ma else None


# ---------------- yếu tố ----------------
def eval_factor(fid, f, D):
    inputs = f["input"] if isinstance(f["input"], list) else [f["input"]]
    out = {"id": fid, "name": f["name"], "available": False, "basedOn": [], "missing": []}
    m = f["method"]
    if m in ("level", "change", "ma_gap"):
        k = next((i for i in inputs if D.get(i)), None)
        if not k:
            out["missing"] = inputs
            return out
        e = D.get(k)
        if m == "level":
            x, detail = e["value"], f'{e["name"]} {fmt(e["value"], e.get("unit", ""))}'
        elif m == "change":
            x = D.change(k, f["lookback"], f.get("type"))
            unit = chg_unit(f.get("type") or D.kind(k), e.get("unit", ""))
            detail = f'{e["name"]} thay đổi {f["lookback"]} ngày: {signed(x, unit)}'
        else:
            x = D.ma_gap(k, f["n"])
            detail = f'{e["name"]} {fmt(e["value"], e.get("unit", ""))}, cách TB {f["n"]} phiên {signed(x, "%")}'
        if x is None:
            out["missing"] = [k + " (chưa đủ lịch sử)"]
            return out
        out["basedOn"] = [D.ref(k)]
    elif m == "ratio":
        a, b = D.get(inputs[0]), D.get(inputs[1])
        if not a or not b:
            out["missing"] = [i for i in inputs if not D.get(i)]
            return out
        x = (a["value"] / b["value"] - 1) * 100
        detail = f'{a["name"]} {fmt(a["value"])} cao hơn {b["name"]} {fmt(b["value"])}: {signed(x, "%")}'
        out["basedOn"] = [D.ref(inputs[0]), D.ref(inputs[1])]
    elif m == "breadth":
        n, above, total = f["n"], 0, 0
        for k in inputs:
            g = D.ma_gap(k, n) if D.get(k) else None
            if g is not None:
                total += 1
                above += g > 0
                out["basedOn"].append(D.ref(k))
        if total < max(2, len(inputs) // 2):
            out["missing"] = ["rổ cổ phiếu (thiếu số)"]
            return out
        x = above / total * 100
        detail = f"{above}/{total} mã trên TB {n} phiên ({fmt(x, '%')})"
    else:
        raise ValueError("phương pháp chấm không hợp lệ: " + m)
    score = interp(x, f["points"])
    tr = f.get("trend")
    if tr:
        k = out["basedOn"][0]["id"]
        c = D.change(k, tr["lookback"], tr.get("type"))
        if c is not None:
            adj = interp(c, tr["points"])
            score += adj
            u = chg_unit(tr.get("type", "pct"), D.ind[k].get("unit", ""))
            detail += f"; {tr['lookback']} ngày {signed(c, u)}"
            out["trendAdj"] = round(adj, 1)
    stale = [r["id"] for r in out["basedOn"] if r["status"] == "stale"]
    out.update({"available": True, "x": round(x, 4), "score": round(clamp(score), 1), "detail": detail,
                "staleInputs": stale})
    return out


# ---------------- điều kiện (cảnh báo, kịch bản, checklist) ----------------
def thr(v, T):
    return T[v[1:]]["value"] if isinstance(v, str) and v.startswith("@") else v


def eval_cond(c, D, T):
    """Trả (True/False/None, [quan sát]). None = thiếu số để đánh giá."""
    if "all" in c or "any" in c:
        parts = [eval_cond(x, D, T) for x in c.get("all", c.get("any", []))]
        res = [p[0] for p in parts]
        obs = [o for p in parts for o in p[1]]
        if "all" in c:
            r = False if False in res else None if None in res else True
        else:
            r = True if True in res else None if None in res else False
        return r, obs
    th = thr(c["value"], T)
    refs = []
    if "ratio" in c:
        a, b = c["ratio"]
        ea, eb = D.get(a), D.get(b)
        x = (ea["value"] / eb["value"] - 1) * 100 if ea and eb else None
        lab, unit, refs = f'{D.ref(a)["name"]} so với {D.ref(b)["name"]}', "%", [D.ref(a), D.ref(b)]
    elif "ma_gap" in c:
        k = c["ma_gap"]
        x = D.ma_gap(k, c["n"]) if D.get(k) else None
        lab, unit, refs = f'{D.ref(k)["name"]} so với TB {c["n"]} phiên', "%", [D.ref(k)]
    else:
        k = c["ind"]
        r = D.ref(k)
        refs = [r]
        if "lookback" in c:
            x = D.change(k, c["lookback"]) if D.get(k) else None
            lab = f'{r["name"]} thay đổi {c["lookback"]} ngày'
            unit = chg_unit(D.kind(k), r["unit"])
        else:
            x = r["value"] if D.get(k) else None
            lab, unit = r["name"], r["unit"]
    if x is None:
        return None, [{"text": f"{lab}: thiếu số", "result": None, "refs": refs}]
    ok = OPS[c["op"]](x, th)
    return ok, [{"text": f"{lab} {fmt(x, unit)} {c['op']} {fmt(th, unit)}", "result": ok, "refs": refs}]


# ---------------- tổng hợp ----------------
def weighted(weights, F):
    tot = sum(weights.values())
    avail = {k: w for k, w in weights.items() if F.get(k, {}).get("available")}
    if not avail:
        return None, 0.0, []
    s = sum(F[k]["score"] * w for k, w in avail.items()) / sum(avail.values())
    contrib = sorted(((F[k]["score"] - 50) * w / tot, k) for k, w in avail.items())
    return round(s, 1), round(sum(avail.values()) / tot, 2), contrib


def band(score, B):
    return "good" if score >= B["good"] else "bad" if score < B["bad"] else "neutral"


def describe(F, ids):
    return [f'{F[k]["name"]} ({fmt(F[k]["score"])} điểm: {F[k]["detail"]})' for k in ids]


def run(latest, rules, hist_dir, overrides=None, today=None):
    D = Data(latest, hist_dir, overrides, today)
    T, LS, B = rules["thresholds"], rules["labelSets"], rules["bands"]
    F = {fid: eval_factor(fid, f, D) for fid, f in rules["factors"].items()}
    for f in F.values():
        if f["available"]:
            f["label"] = label_for(f["score"], LS)

    pillars = {}
    for pid, p in rules["pillars"].items():
        av = [F[k] for k in p["factors"] if F[k]["available"]]
        score = round(sum(f["score"] for f in av) / len(av), 1) if av else None
        pillars[pid] = {"id": pid, "title": p["title"], "layer": p["layer"], "score": score,
                        "label": label_for(score, LS, p.get("labelSet", "default")) if score is not None else "Thiếu dữ liệu",
                        "factors": p["factors"], "coverage": round(len(av) / len(p["factors"]), 2),
                        "missing": [F[k]["name"] for k in p["factors"] if not F[k]["available"]]}

    # Xu hướng trụ cột: so điểm hôm nay với điểm tính lại từ số liệu `lookback` ngày trước,
    # chỉ trên các yếu tố có số ở cả hai thời điểm.
    PT = rules.get("pillarTrend", {"lookback": 7, "flat": 2})
    Dp = D.as_of(PT["lookback"])
    Fp = {}
    for fid, f in rules["factors"].items():
        try:
            Fp[fid] = eval_factor(fid, f, Dp)
        except Exception:
            Fp[fid] = {"available": False}
    for pid, p in rules["pillars"].items():
        both = [k for k in p["factors"] if F[k]["available"] and Fp[k].get("available")]
        if not both:
            pillars[pid]["trend"] = None
            continue
        delta = round(sum(F[k]["score"] - Fp[k]["score"] for k in both) / len(both), 1)
        pillars[pid]["trend"] = {"delta": delta, "days": PT["lookback"], "factors": len(both),
                                 "dir": "flat" if abs(delta) < PT["flat"] else "up" if delta > 0 else "down"}

    assets = {}
    for aid, a in rules["assets"].items():
        ms, mc, mcon = weighted(a["macro"], F)
        ks, kc, kcon = weighted(a["market"], F)
        ok_m, ok_k = mc >= rules["minCoverage"], kc >= rules["minCoverage"]
        bl = rules["assetBlend"]
        parts = [(ms, bl["macro"]) for _ in [0] if ms is not None] + [(ks, bl["market"]) for _ in [0] if ks is not None]
        comp = round(sum(s * w for s, w in parts) / sum(w for _, w in parts), 1) if parts else None
        key = f"{band(ms, B)}_{band(ks, B)}" if ok_m and ok_k else "insufficient"
        contrib = sorted(mcon + kcon)
        neg = [k for c, k in contrib if c < 0][:2]
        pos = [k for c, k in reversed(contrib) if c > 0][:2]
        missing = [F[k]["name"] for k in list(a["macro"]) + list(a["market"]) if not F[k]["available"]]
        text = (f'{a["title"]}: vĩ mô {label_for(ms, LS).lower() if ms is not None else "thiếu dữ liệu"} '
                f'({fmt(ms)} điểm), thị trường {label_for(ks, LS, "market").lower() if ks is not None else "thiếu dữ liệu"} '
                f'({fmt(ks)} điểm). {rules["stances"][key]}')
        assets[aid] = {"id": aid, "title": a["title"], "macro": ms, "macroCoverage": mc, "market": ks,
                       "marketCoverage": kc, "composite": comp, "stanceKey": key, "stance": rules["stances"][key],
                       "macroLabel": label_for(ms, LS) if ms is not None else "Thiếu dữ liệu",
                       "marketLabel": label_for(ks, LS, "market") if ks is not None else "Thiếu dữ liệu",
                       "supports": describe(F, pos), "headwinds": describe(F, neg), "missing": missing,
                       "text": text, "basedOn": sorted({r["id"] for k in pos + neg for r in F[k]["basedOn"]})}

    layer_a = [p["score"] for p in pillars.values() if p["layer"] == "A" and p["score"] is not None]
    overall = round(sum(layer_a) / len(layer_a), 1) if layer_a else None

    alerts = {"active": [], "inactive": [], "unevaluated": []}
    for al in rules["alerts"]:
        r, obs = eval_cond(al["when"], D, T)
        item = {"id": al["id"], "level": al["level"], "title": al["title"], "action": al["action"], "conditions": obs}
        alerts["active" if r else "inactive" if r is False else "unevaluated"].append(item)
    order = {"danger": 0, "warn": 1, "info": 2}
    alerts["active"].sort(key=lambda x: order[x["level"]])

    probs = {k: float(s["prior"]) for k, s in rules["scenarios"].items()}
    fired = []
    for sig in rules["scenarioSignals"]:
        r, obs = eval_cond(sig["when"], D, T)
        if r:
            fired.append({"text": sig["text"], "shift": sig["shift"], "conditions": obs})
            for k, v in sig["shift"].items():
                probs[k] += v
    probs = {k: max(rules["scenarioMin"], v) for k, v in probs.items()}
    tot = sum(probs.values())
    pct = {k: round(v / tot * 100) for k, v in probs.items()}
    top = max(pct, key=pct.get)
    pct[top] += 100 - sum(pct.values())
    scenarios = []
    for k, s in rules["scenarios"].items():
        def items(lst):
            out = []
            for it in lst:
                r, obs = eval_cond(it["when"], D, T)
                out.append({"text": it["text"], "result": r, "conditions": obs})
            return out
        scenarios.append({"id": k, "name": s["name"], "desc": s["desc"], "prior": s["prior"], "probability": pct[k],
                          "implications": s["implications"], "confirm": items(s["confirm"]), "refute": items(s["refute"])})

    allocation = allocate(rules["allocation"], assets)

    checklist = []
    for c in rules["checklist"]:
        res = [eval_cond(it, D, T) for it in c["items"]]
        rs = [r for r, _ in res]
        st = "vượt ngưỡng" if True in rs else "thiếu số" if all(r is None for r in rs) else "trong ngưỡng"
        checklist.append({"id": c["id"], "text": c["text"], "status": st, "conditions": [o for _, ob in res for o in ob]})

    forecasts = [dict(D.ref(k), note=D.ind.get(k, {}).get("note", "")) for k in rules["forecasts"] if D.get(k)]

    n_d = sum(a["level"] == "danger" for a in alerts["active"])
    n_w = sum(a["level"] == "warn" for a in alerts["active"])
    headline = (f"Chỉ số vĩ mô tổng hợp {fmt(overall)}/100 – {label_for(overall, LS) if overall is not None else 'thiếu dữ liệu'}. "
                f"{n_d} cảnh báo nguy hiểm, {n_w} cảnh báo chú ý. Kịch bản có xác suất cao nhất: "
                f"{rules['scenarios'][top]['name']} ({pct[top]}%).")
    return {"generatedAt": datetime.now(VN_TZ).strftime("%Y-%m-%d %H:%M"), "dataGeneratedAt": latest.get("generatedAt"),
            "overrides": overrides or {}, "headline": headline,
            "overall": {"score": overall, "label": label_for(overall, LS) if overall is not None else "Thiếu dữ liệu"},
            "assets": assets, "pillars": pillars, "factors": F, "alerts": alerts,
            "scenarios": {"items": scenarios, "signals": fired, "top": top}, "allocation": allocation,
            "checklist": checklist, "forecasts": forecasts, "thresholds": T, "disclaimer": DISCLAIMER}


def allocate(cfg, assets):
    lo_s, hi_s = cfg["scoreToBand"]

    def f(score):
        return 0.5 if score is None else clamp((score - lo_s) / (hi_s - lo_s), 0, 1)

    out = {}
    for pid, p in cfg["profiles"].items():
        raw, why = {}, {}
        for c in cfg["classes"]:
            if c["id"] == "cash":
                continue
            lo, hi = p["bands"][c["id"]]
            if "asset" in c and assets[c["asset"]]["stanceKey"] == "insufficient":
                t = 0.0
                why[c["id"]] = "thiếu dữ liệu nên dùng cận dưới"
            elif "asset" in c:
                sc = assets[c["asset"]]["composite"]
                t = f(sc)
                why[c["id"]] = f"điểm {fmt(sc)}"
            else:
                sc = assets[c["inverse"]]["composite"]
                t = 1 - f(sc)
                why[c["id"]] = f"ngược chiều điểm {assets[c['inverse']]['title']} {fmt(sc)}"
            raw[c["id"]] = lo + (hi - lo) * t
        risk = sum(raw.values())
        if 100 - risk < p["cashMin"]:
            k = (100 - p["cashMin"]) / risk
            raw = {key: v * k for key, v in raw.items()}
        pct = {key: int(round(v)) for key, v in raw.items()}
        pct["cash"] = 100 - sum(pct.values())
        out[pid] = {"label": p["label"], "classes": [
            {"id": c["id"], "name": c["name"], "pct": pct[c["id"]], "band": p["bands"].get(c["id"]),
             "reason": why.get(c["id"], "phần còn lại")} for c in cfg["classes"]]}
    out["riskRules"] = cfg["riskRules"]
    return out


def main(argv):
    rules = json.loads((ROOT / "config" / "rules.json").read_text(encoding="utf-8"))
    latest = json.loads((ROOT / "data" / "latest.json").read_text(encoding="utf-8"))
    overrides = {}
    if "--set" in argv:
        for kv in argv[argv.index("--set") + 1].split(","):
            k, v = kv.split("=")
            overrides[k.strip()] = float(v)
    out_path = Path(argv[argv.index("--out") + 1]) if "--out" in argv else ROOT / "data" / "analysis.json"
    if not out_path.is_absolute():
        out_path = ROOT / out_path
    res = run(latest, rules, ROOT / "data" / "history", overrides)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    sys.stdout.reconfigure(encoding="utf-8")
    print(res["headline"])
    for a in res["assets"].values():
        print("-", a["text"])
        if a["supports"]:
            print("    Hỗ trợ:", " | ".join(a["supports"]))
        if a["headwinds"]:
            print("    Cản trở:", " | ".join(a["headwinds"]))
        if a["missing"]:
            print("    Thiếu số:", ", ".join(a["missing"]))
    print("Trụ cột:", "; ".join(f'{p["title"]} {fmt(p["score"])} ({p["label"]})' for p in res["pillars"].values()))
    print("Xu hướng trụ cột:", "; ".join(
        f'{p["title"]} {p["trend"]["dir"]} {signed(p["trend"]["delta"], "")}' if p.get("trend") else f'{p["title"]} —'
        for p in res["pillars"].values()))
    for al in res["alerts"]["active"]:
        print(f'[{al["level"]}] {al["title"]}: {" và ".join(c["text"] for c in al["conditions"])} → {al["action"]}')
    print("Chưa đánh giá được:", ", ".join(a["title"] for a in res["alerts"]["unevaluated"]))
    print("Kịch bản:", "; ".join(f'{s["name"]} {s["probability"]}%' for s in res["scenarios"]["items"]))
    for pid in ("conservative", "balanced", "aggressive"):
        al = res["allocation"][pid]
        print(f'Phân bổ {pid}:', ", ".join(f'{c["name"]} {c["pct"]}%' for c in al["classes"]))
    print("Ghi:", out_path)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
