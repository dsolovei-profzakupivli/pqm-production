"""Summarize available counts without treating missing test evidence as passing."""
import json
from pathlib import Path
import re
import sys

root = Path(sys.argv[1])
root.mkdir(exist_ok=True)
groups = {}
for path in sorted(root.rglob("*.log")):
    raw = path.read_text(encoding="utf-8", errors="replace")
    unit = []
    pattern = r"^Ran (\d+) tests? in [^\n]+\n(?:[ \t]*\n)*(OK|FAILED)(?: \(([^)]*)\))?"
    for total, outcome, details in re.findall(pattern, raw, re.M):
        counters = dict((n, int(x)) for n, x in re.findall(r"(\w+)=(\d+)", details))
        for key in ("failures", "errors", "skipped", "expected failures", "unexpected successes"):
            counters.setdefault(key, 0)
        counters.update(tests=int(total), outcome=outcome,
                        passed=int(total) - sum(counters.values()))
        unit.append(counters)
    tap = re.findall(r"^# tests (\d+)\n# suites \d+\n# pass (\d+)\n# fail (\d+)(?:\n# cancelled (\d+)\n# skipped (\d+))?", raw, re.M)
    if unit or tap:
        groups[path.relative_to(root).as_posix()] = {
            "unittest": unit, "tap": [dict(zip(("tests", "pass", "fail", "cancelled", "skip"),
                                                        (int(x) if x else None for x in row))) for row in tap],
        }
scenarios = {path.relative_to(root).as_posix(): path.read_text(encoding="utf-8").splitlines()
             for path in sorted(root.rglob("stages.txt"))}
(root / "results-summary.json").write_text(json.dumps({"counted_groups": groups, "scenarios": scenarios},
                                                       ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
