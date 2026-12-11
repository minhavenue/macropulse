"""Kiểm tra chất lượng số liệu: ngưỡng hợp lý, nhảy bất thường, quá hạn, đối chiếu chéo."""
from datetime import timedelta

from store import parse_day, value_at_or_before

RANK = {"ok": 0, "manual": 1, "stale": 2, "suspect": 3, "missing": 4, "error": 5}


def worst(*statuses):
    return max(statuses, key=lambda s: RANK.get(s, 0))


def change(series, kind):
    """Thay đổi so với điểm trước và so với 30 ngày trước. kind: 'pct' hoặc 'abs'."""
    if len(series) < 2:
        return {"type": kind, "d1": None, "d30": None}
    last_d, last_v = series[-1]

    def diff(prev):
        if prev is None:
            return None
        if kind == "pct":
            return None if prev == 0 else round((last_v / prev - 1) * 100, 2)
        return round(last_v - prev, 4)

    d30 = value_at_or_before(series, (parse_day(last_d) - timedelta(days=30)).isoformat())
    return {"type": kind, "d1": diff(series[-2][1]), "d30": diff(d30[1] if d30 else None)}


def jump(prev, value, kind):
    if prev is None:
        return None
    if kind == "pct":
        return None if prev == 0 else abs(value / prev - 1) * 100
    return abs(value - prev)


def check(ind, value, as_of, prev, today, stale_days, confirmed=False):
    """Trả (trạng thái, danh sách lý do). prev = giá trị kỳ trước trong lịch sử."""
    reasons, status = [], "ok"
    lo, hi = ind.get("range", [None, None])
    if lo is not None and not (lo <= value <= hi):
        status = "suspect"
        reasons.append(f"ngoài ngưỡng hợp lý [{lo}; {hi}]")
    mj = ind.get("maxJump")
    j = jump(prev, value, ind.get("chg", "pct"))
    if mj is not None and j is not None and j > mj:
        unit = "%" if ind.get("chg", "pct") == "pct" else ""
        if confirmed:
            reasons.append(f"biến động lớn {j:.2f}{unit} so với kỳ trước, đã xác nhận qua 2 lần lấy")
        else:
            status = "suspect"
            reasons.append(f"nhảy {j:.2f}{unit} so với kỳ trước (ngưỡng {mj}{unit}), cần xác minh")
    limit = stale_days.get(ind.get("freq", "daily"), 5)
    age = (today - parse_day(as_of)).days
    if age > limit:
        status = worst(status, "stale")
        reasons.append(f"số liệu cũ {age} ngày (ngưỡng {limit} ngày)")
    return status, reasons


def crosscheck(a, b, tol_pct):
    """So 2 giá trị cùng ngày (hoặc gần nhất). Trả (lệch %, đạt?)."""
    if a is None or b is None or b == 0:
        return None, True
    d = abs(a / b - 1) * 100
    return round(d, 3), d <= tol_pct
