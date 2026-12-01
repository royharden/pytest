"""Verify the latest benign fixture checks and compare report bytes."""
import hashlib
import json
from pathlib import Path


base = Path(__file__).resolve().parent
scenarios = ("baseline", "report", "repeat", "no-output", "invalid-limit", "invalid-text")
results = {}
reports = {}
for scenario in scenarios:
    attempt = sorted((base / ".checks" / scenario).glob("attempt-*"))[-1]
    evidence = json.loads((attempt / "evidence.json").read_text(encoding="utf-8"))
    assert evidence["status"] == "PASS" and evidence["scenario"] == scenario
    if scenario in {"report", "repeat"}:
        reports[scenario] = (attempt / "tests/report.json").read_bytes()
    results[scenario] = evidence

ordered_ids = results["baseline"]["ordered_ids"]
for scenario in ("report", "repeat", "no-output"):
    assert results[scenario]["ordered_ids"] == ordered_ids
assert reports["report"] == reports["repeat"]
summary = {
    "status": "PASS", "scenarios": list(scenarios), "ordered_ids": ordered_ids,
    "report_sha256": hashlib.sha256(reports["report"]).hexdigest(),
}
text = json.dumps(summary, indent=2) + "\n"
(base / ".checks/summary.json").write_text(text, encoding="utf-8")
print(text, end="")
