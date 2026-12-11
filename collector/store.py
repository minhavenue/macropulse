"""Lưu lịch sử mỗi chỉ số ở data/history/<id>.csv (ngày,giá trị), giữ 3 năm."""
from datetime import date, timedelta

KEEP_DAYS = 3 * 366


def load(hist_dir, ind_id):
    f = hist_dir / f"{ind_id}.csv"
    if not f.exists():
        return []
    out = []
    for line in f.read_text(encoding="utf-8").splitlines()[1:]:
        parts = line.split(",")
        if len(parts) == 2:
            try:
                out.append((parts[0], float(parts[1])))
            except ValueError:
                pass
    return out


def merge(old, new, today):
    """Gộp, điểm mới ghi đè điểm cũ cùng ngày, bỏ điểm quá 3 năm."""
    cut = (today - timedelta(days=KEEP_DAYS)).isoformat()
    d = dict(old)
    d.update(new)
    return [(k, v) for k, v in sorted(d.items()) if k >= cut]


def save(hist_dir, ind_id, series, decimals=6):
    hist_dir.mkdir(parents=True, exist_ok=True)
    lines = ["date,value"] + [f"{d},{round(v, decimals)}" for d, v in series]
    (hist_dir / f"{ind_id}.csv").write_text("\n".join(lines) + "\n", encoding="utf-8")


def value_at_or_before(series, day_iso):
    best = None
    for d, v in series:
        if d <= day_iso:
            best = (d, v)
        else:
            break
    return best


def parse_day(s):
    return date.fromisoformat(s[:10])
