"""Run the hand-written complaints through a running app and compare with the expected results.

Usage: python scripts/eval_gold.py http://localhost:8000
"""

import json
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

base = sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8000"
root = Path(__file__).resolve().parents[1]
rows, times = [], []
for g in json.loads((root / "tests/gold_complaints.json").read_text(encoding="utf-8")):
    req = urllib.request.Request(f"{base}/api/analyze", json.dumps({"text": g["text"]}).encode(), {"Content-Type": "application/json"})
    for _ in range(5):
        try:
            t = time.perf_counter()
            r = json.load(urllib.request.urlopen(req))
            break
        except urllib.error.HTTPError as e:
            if e.code != 429:
                raise
            time.sleep(15)
    times.append(time.perf_counter() - t)
    c, p = r["classification"], r["priority"]
    rows.append({"id": g["id"], "expected_issue": g["issue"], "issue": c["issue"], "issue_ok": c["issue"] == g["issue"],
                 "sentiment_ok": r["sentiment"]["sentiment"] == g["sentiment"], "expected_priority": g["priorities"], "priority": p["priority"],
                 "priority_ok": p["priority"] in g["priorities"], "human_review": bool(r["human_review"]["required"])})
n = len(rows)
out = {"complaints": n, **{k: round(sum(r[k + "_ok"] for r in rows) / n, 4) for k in ("issue", "sentiment", "priority")},
       "sent_to_review": sum(r["human_review"] for r in rows), "wrong_issue_not_reviewed": [r["id"] for r in rows if not r["issue_ok"] and not r["human_review"]],
       "median_seconds": round(sorted(times)[n // 2], 3), "rows": rows}
(root / "artifacts/gold_end_to_end.json").write_text(json.dumps(out, indent=1))
print({k: v for k, v in out.items() if k != "rows"})
for r in rows:
    if not (r["issue_ok"] and r["priority_ok"]):
        print(r)
