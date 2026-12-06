"""Require complete, case-level evidence before giving the supplemental job a PASS."""
from collections import Counter
import json
from pathlib import Path
import re
import sys

root = Path(sys.argv[1])

def read(name):
    return (root / name).read_text(encoding="utf-8")

def sections(text, prefix):
    return [json.loads(line[len(prefix):]) for line in text.splitlines() if line.startswith(prefix)]

def row(text, prefix):
    rows = sections(text, prefix)
    assert len(rows) == 1, prefix
    return rows[0]

def check_transport(label, log):
    client = sections(log, "TCP ")
    assert client, label
    server = set()
    for line in read(f"{label}-server.log").splitlines():
        if line.startswith('{"request":'):
            event = json.loads(line)
            server.add((event["method"], event["request"], int(event["status"])))
    positive = Counter()
    for group in client:
        for event in group:
            if 200 <= event["status"] < 300:
                assert event["addr"]["ipAddress"] == "127.0.0.1"
                assert (event["method"], event["path"], event["status"]) in server, event
                positive[event["path"]] += 1
    assert positive["/"] and positive["/api/auth/me"], label
    return positive

contract = json.loads((Path(__file__).parent / "contract.json").read_bytes())
assert read("tested-tree.txt").strip() == contract["candidate_tree"]
for name in ("tested-sha", "ci-harness-sha", "ci-harness-tree"):
    assert re.fullmatch("[a-f0-9]{40}", read(name + ".txt").strip())
for name in ("assets-archive.log", "assets-image.log"):
    assert f"PUBLIC_ASSETS_PASS={contract['public_assets']}" in read(name)

core = read("core.log")
assert row(core, "PROTOCOL_DRILLDOWN ") == {"groups": 7, "links": 14}
assert len(row(core, "PROTOCOL_REASSIGNMENT ")["cases"]) == 3
assert row(core, "EDR_TYPES ") == {"groups": 4, "draftRestore": True, "listKpiCsvAndGet": True}
assert set(row(core, "HISTORY ")["returns"]) == {"app", "browser"}
assert row(core, "LEGACY_HISTORY_COLUMNS ")["restoredAfterReload"]
assert row(core, "SUPPLIERS_HOME_END ")["exactSearch"]
assert all(row(core, "STATIC ").values())
roles = sections(core, "ROLE ")
assert len(roles) == 3 and {role["role"] for role in roles} == {"admin", "officer", "viewer"}
assert all(role["themes"] == ["light", "dark"] for role in roles)
core_tcp = check_transport("core", core)
assert all(core_tcp[path] > 0 for path in ("/api/applications", "/api/application-history", "/api/uo-work-queue", "/api/suppliers-registry"))

queue = read("queue-faults.log")
checks = sections(queue, "CHECK ")
assert {case["number"] for case in checks} == set(range(1, 12))
assert all(case["issued"] == 1 for case in checks if case["number"] == 10)
assert {case["component"] for case in checks if case["number"] == 10} == {"operations", "stats", "progress"}
assert {(case["component"], case["lateStatus"]) for case in checks if case["number"] == 9} == {
    (part, status) for part in ("operations", "stats", "progress") for status in (200, 503)
}
assert "QUEUE_RESILIENCE=PASS faults" in queue
assert check_transport("queue-faults", queue)["/api/uo-work-queue"]
assert "QUEUE_RESILIENCE=PASS geometry" in read("queue-geometry.log")
assert check_transport("queue-geometry", read("queue-geometry.log"))["/api/uo-work-queue"]
assert len(json.loads(read("geometry.json"))) == 4
assert re.search(r"Ran 6 tests?\b", read("officer.log")) and re.search(r"^OK\r?$", read("officer.log"), re.M)

browser = json.loads(read("browser-contract.json"))
fixed = ("protected-cache-and-guards", "manual-classification-sandbox", "real-browser-cache",
         "reload-runtime-winter", "halloween-cache", "missing-static")
keys = set(fixed) | {f"keyboard-{i}-{r}" for i in (1, 2, 3) for r in ("admin", "officer", "viewer")}
assert set(browser) == keys and all(case["status"] == "PASS" for case in browser.values())
presses = [case for key in keys if key.startswith("keyboard-") for case in browser[key]["observation"]]
assert len(presses) == 18
assert all(case["events"] == [["End", True, True], ["Home", True, True]] and
           case["bottom"]["visible"] and case["focus"]["visible"] for case in presses)
assert all(browser[key]["pages"] == [100,75] and browser[key]["restore"] for key in keys if key.startswith("keyboard-"))
reloads = browser["reload-runtime-winter"]["cases"]
assert len(reloads) == 4 and {(case["theme"],case["hard"]) for case in reloads} == {
    (theme, hard) for theme in ("light", "dark") for hard in (False, True)
}
assert all(case["status"] == 200 and case["jobs"] for case in reloads)
assert check_transport("browser", read("browser.log"))["/api/runtime-features"]

payload = json.loads(read("backlog/measurements.json"))
identity = payload["identity"]
assert identity["candidate"] == read("tested-sha.txt").strip()
assert identity["tree"] == read("tested-tree.txt").strip()
assert identity["image"] == read("image-id.txt").strip()
[outcome] = payload["outcomes"]
assert outcome["PQM_TCP_BACKLOG"] == outcome["service"]["request_queue_size"] == 64
assert outcome["service"]["somaxconn"] >= 64 and outcome["test_execution"] == "PASS"
assert outcome["host_config"]["Memory"] == outcome["host_config"]["MemorySwap"] == 2**31
assert outcome["host_config"]["NanoCpus"] == 10**9
quota, period = map(int, outcome["cgroup_limits"]["cpu_max"].split())
assert quota == period and outcome["cgroup_limits"]["memory_max"] == 2**31
assert outcome["cgroup_limits"]["memory_swap_max"] == 0
waves = outcome["waves"]
assert Counter((w["clients"], w["repeat"]) for w in waves) == Counter(
    (n, r) for n in (6,24,48,96) for r in (1,2,3)
)
assert all(len(w["requests"]) == w["clients"] and w["oom_events_delta"] == w["oom_kills_delta"] == 0 for w in waves)
results = [r for w in waves for r in w["requests"]]
assert len(results) == 522 and all(r["status"] == 200 and 0 < r["bytes"] and r["total_ms"] <= 1500 for r in results)
assert "522/522" in read("backlog.log")
print("SANDBOX_V328_SUPPLEMENTAL=PASS protocol=14 queue=11 runtime=4 keyboard=18 backlog=522")

