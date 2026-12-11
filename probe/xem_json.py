"""In cấu trúc rút gọn của data/latest.json và data/analysis.json để viết giao diện."""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.stdout.reconfigure(encoding="utf-8")
L = json.loads((ROOT / "data" / "latest.json").read_text(encoding="utf-8"))
A = json.loads((ROOT / "data" / "analysis.json").read_text(encoding="utf-8"))
print("latest keys:", list(L))
print("summary:", L["summary"])
e = dict(L["indicators"]["btc"])
e["spark"] = e["spark"][:3]
print("btc:", json.dumps(e, ensure_ascii=False))
print("analysis keys:", list(A))
print("asset:", json.dumps(A["assets"]["crypto"], ensure_ascii=False)[:900])
print("pillar:", json.dumps(A["pillars"]["vn_monetary"], ensure_ascii=False))
f = A["factors"]["vn_fx"]
print("factor:", json.dumps(f, ensure_ascii=False)[:900])
print("alert:", json.dumps(A["alerts"]["active"][0], ensure_ascii=False)[:700])
print("scen:", json.dumps(A["scenarios"]["items"][0], ensure_ascii=False)[:1200])
print("signals:", json.dumps(A["scenarios"]["signals"], ensure_ascii=False)[:600])
print("alloc:", json.dumps(A["allocation"]["balanced"], ensure_ascii=False)[:900])
print("riskRules:", json.dumps(A["allocation"]["riskRules"], ensure_ascii=False)[:900])
print("check:", json.dumps(A["checklist"][0], ensure_ascii=False)[:600])
print("forecasts:", json.dumps(A["forecasts"], ensure_ascii=False)[:900])
print("statuses:", {k: v["status"] for k, v in L["indicators"].items() if v["status"] != "ok"})
