import json
from pathlib import Path
import sys

evidence = Path(sys.argv[1])

def records(name, prefix):
    return [
        json.loads(line[len(prefix):])
        for line in (evidence / name).read_text(encoding="utf-8").splitlines()
        if line.startswith(prefix)
    ]

faults = records("reliability.log", "CHECK ")
assert {item["number"] for item in faults} == set(range(1, 12))
for component in ("operations", "stats", "progress"):
    assert {x["lateStatus"] for x in faults if x.get("number") == 9 and x.get("component") == component} == {200, 503}
    assert any(x.get("number") == 10 and x.get("component") == component and x["issued"] == 1 for x in faults)
history = records("history-get.log", "HISTORY_GET ")
assert len(history) == 10 and all(x["status"] == 200 for x in history)
reloads = records("both-themes-reload.log", "RELOAD_PASS ")
assert {(x["theme"], x["kind"]) for x in reloads} >= {
    (theme, kind) for theme in ("light", "dark") for kind in ("reload", "hard-reload")
}
assert all(x["featureStatus"] == 200 and x["schedulerPresent"] and x["schedulerJobCount"] > 0 for x in reloads)
print("V328_GATE_TARGETED=PASS faults=11 history_get=10 reload_modes=4 runtime_features=200")
