"""Thử nguồn lịch sự kiện (GĐ4). Ghi mẫu HTML vào _tam/ để xem cấu trúc."""
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "collector"))
import net  # noqa: E402

sys.stdout.reconfigure(encoding="utf-8")
URLS = {
    "fomc": "https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm",
    "bls_cpi": "https://www.bls.gov/schedule/news_release/cpi.htm",
    "bls_emp": "https://www.bls.gov/schedule/news_release/empsit.htm",
    "bea": "https://www.bea.gov/news/schedule",
    "boj": "https://www.boj.or.jp/en/mopo/mpmsche_minu/index.htm",
}
out = ROOT / "_tam"
out.mkdir(exist_ok=True)
for k, u in URLS.items():
    try:
        t = net.get_text(u)
        (out / f"lich_{k}.html").write_text(t, encoding="utf-8")
        years = sorted(set(re.findall(r"20(?:26|27)", t)))
        print(k, "OK", len(t), "ký tự; năm:", years)
    except Exception as e:  # noqa: BLE001
        print(k, "LỖI", str(e)[:200])
